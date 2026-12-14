import time
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.rag import AIServiceError, retriever
from app.rag.vector_store import open_index


def test_keyword_fallback_allergy_filters_and_edge_cases(monkeypatch):
    """Verifies _keyword_search respects metadata allergy filters and handles edge-case queries."""
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://api.relayrouter.app")
    for allergy, col in retriever.ALLERGY_FILTERS.items():
        labels = retriever.label_filters([allergy], [])
        ids = retriever.retrieve_recipe_ids("lunch", "makan siang sehat", labels, set(), 10)
        assert ids, f"Expected candidates for {allergy}"
        raw = open_index("resep")._collection.get(ids=ids, include=["metadatas"])
        for meta in raw["metadatas"]:
            assert meta[col] is False, f"Allergy filter {allergy} leaked {meta}"

    # Edge cases: empty query, nonexistent keyword, 0-result filter
    assert len(retriever.retrieve_recipe_ids("breakfast", "", {}, set(), 5)) == 5
    assert len(retriever.retrieve_recipe_ids("lunch", "zzzznotfound123", {}, set(), 5)) == 5
    zero = retriever.retrieve_recipe_ids(
        "breakfast",
        "sarapan",
        {**{c: False for c in retriever.ALLERGY_FILTERS.values()}, "vegetarian": True, "pedas": False},
        {"RCP_0067", "RCP_0328", "RCP_0337"},
        5,
    )
    assert zero == []


def test_llm_bad_base_url_returns_503_cleanly(auth_client: TestClient, monkeypatch):
    """Verifies unreachable LLM endpoint returns HTTP 503 instead of hanging or 500."""
    def fail_llm(*_args, **_kwargs):
        raise AIServiceError("Gagal meminta meal plan ke Gemini: connection refused")

    monkeypatch.setattr("app.rag.generator.generate_draft", fail_llm)
    res = auth_client.post(
        "/api/v1/meal-plans/generate",
        json={
            "profile": {
                "age": 25,
                "gender": "male",
                "height_cm": 175,
                "weight_kg": 70,
                "activity_level": "moderate",
            },
            "preferences": {"goal": "maintain", "duration_days": 1, "allergies": [], "food_preferences": []},
        },
    )
    assert res.status_code == 503
    assert "Gemini" in res.json()["detail"]


def test_calorie_mifflin_st_jeor_accuracy():
    """Verifies /api/v1/nutrition/calculate matches Mifflin-St Jeor + PAL formula."""
    client = TestClient(app)
    cases = [
        (22, "female", 66.0, 167.0, "light", 1.375, "lose_weight", -500.0),
        (28, "male", 62.0, 175.0, "active", 1.725, "gain_muscle", 300.0),
        (32, "male", 72.0, 178.0, "very_active", 1.9, "maintain", 0.0),
    ]
    for age, gender, w, h, act, pal, goal, adj in cases:
        res = client.post(
            "/api/v1/nutrition/calculate",
            json={
                "age": age,
                "gender": gender,
                "weight_kg": w,
                "height_cm": h,
                "activity_level": act,
                "diet_goal": goal,
            },
        )
        assert res.status_code == 200
        data = res.json()
        expected_bmr = round(10 * w + 6.25 * h - 5 * age + (5 if gender == "male" else -161), 2)
        expected_tdee = round(expected_bmr * pal, 2)
        expected_tgt = round(expected_tdee + adj, 2)
        assert data["bmr"] == pytest.approx(expected_bmr, abs=0.05)
        assert data["tdee"] == pytest.approx(expected_tdee, abs=0.05)
        assert data["target_calories"] == pytest.approx(expected_tgt, abs=0.05)


@pytest.mark.live
def test_live_backend_generate_and_frontend_playwright():
    """Live E2E check against running backend (:8000) and frontend (:3000)."""
    playwright_sync = pytest.importorskip("playwright.sync_api")

    health = requests.get("http://127.0.0.1:8000/health", timeout=5)
    assert health.status_code == 200

    email = f"live_pytest_{int(time.time())}@example.com"
    pw = "Password123!"
    reg = requests.post(
        "http://127.0.0.1:8000/api/v1/auth/register",
        json={"name": "Live Pytest", "email": email, "password": pw},
        timeout=10,
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]

    gen = requests.post(
        "http://127.0.0.1:8000/api/v1/meal-plans/generate",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "profile": {
                "age": 25,
                "gender": "female",
                "height_cm": 163,
                "weight_kg": 60,
                "activity_level": "moderate",
            },
            "preferences": {
                "goal": "lose_weight",
                "duration_days": 3,
                "allergies": ["nut_free"],
                "food_preferences": [],
            },
        },
        timeout=120,
    )
    assert gen.status_code == 201
    assert gen.json()["source"] == "rag"
    assert len(gen.json()["days"]) == 3

    exe = Path(r"C:\Users\Bunga Alyssa\AppData\Local\ms-playwright\chromium-1223\chrome-win64\chrome.exe")
    with playwright_sync.sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=str(exe) if exe.exists() else None)
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.goto("http://localhost:3000/login", wait_until="networkidle")
        page.fill("input[type='email']", email)
        page.fill("input[type='password']", pw)
        page.locator("button[type='submit']").click()
        for _ in range(15):
            if "/dashboard" in page.url or "/plan" in page.url:
                break
            page.wait_for_timeout(500)
        assert "/dashboard" in page.url or "/plan" in page.url
        browser.close()
