"""Test integrasi FE↔BE dan pipeline RAG: kode alergi/preferensi, filter label, retry Gemini, token & kepemilikan plan."""

from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.core.security import create_access_token, decode_access_token
from app.db.database import _add_missing_columns
from app.models.recipe import LABEL_COLUMNS, Recipe
from app.schemas.mealplan import RecipeDetail
from app.services.mealplan_service import (
    MAIN_PORTIONS,
    STAPLE_PORTIONS,
    _build_recipe_detail,
    _split_ingredients,
    _split_instructions,
    assign_servings,
)
from app.rag import MEAL_SLOTS, AIServiceError, retriever
from app.rag.build_index import build_index
from app.rag.vector_store import RECIPE_COLLECTION, open_collection
from app.services.validation_service import (
    RecipeData,
    check_draft,
    check_meal_distribution,
    find_matching_allergens,
)
from tests.conftest import fake_draft

PROFILE = {
    "age": 25,
    "gender": "male",
    "weight_kg": 70.0,
    "height_cm": 175.0,
    "activity_level": "moderate",
    "pal": 1.55,
}


def _payload(**prefs):
    base = {"goal": "maintenance", "duration_days": 2, "allergies": [], "food_preferences": []}
    base.update(prefs)
    return {"profile": PROFILE, "preferences": base}


def _recipe_ids(plan: dict) -> list[str]:
    return [meal["recipe"]["id"] for day in plan["days"] for meal in day["meals"]]


def _register(client: TestClient, email: str) -> str:
    res = client.post(
        "/api/v1/auth/register",
        json={"name": "Tester", "email": email, "password": "rahasia123"},
    )
    assert res.status_code == 201
    return res.json()["access_token"]


# ---------- Alergi & preferensi dari kode frontend ----------

def test_frontend_allergy_codes_are_matched():
    recipe = RecipeData("X", "Sate Udang", 100, 1, 1, 1, "- udang - kacang tanah - susu - tepung terigu")
    matched = find_matching_allergens(
        recipe, ["nut_free", "shellfish_free", "dairy_free", "gluten_free"]
    )
    assert matched == ["kacang", "kerang/udang", "susu", "gluten"]


def test_shellfish_code_does_not_block_plain_fish():
    recipe = RecipeData("X", "Ikan Bakar", 100, 1, 1, 1, "- 200 gram ikan nila")
    assert find_matching_allergens(recipe, ["shellfish_free"]) == []


def test_generate_excludes_shellfish_with_frontend_code(auth_client: TestClient):
    res = auth_client.post("/api/v1/meal-plans/generate", json=_payload(allergies=["shellfish_free"]))
    assert res.status_code == 201
    assert "RCP_0003" not in _recipe_ids(res.json())


def test_generate_vegetarian_excludes_meat(auth_client: TestClient):
    res = auth_client.post("/api/v1/meal-plans/generate", json=_payload(food_preferences=["vegetarian"]))
    assert res.status_code == 201
    # Hanya Tumis Labu Siam (RCP_0002) + Nasi Putih (PKK_001) yang berlabel vegetarian
    assert set(_recipe_ids(res.json())) == {"RCP_0002", "PKK_001"}


def test_too_strict_filters_are_rejected(auth_client: TestClient):
    # 7 hari butuh >= 4 resep vegetarian per waktu makan (batas ulang 2x), data uji hanya punya 1.
    res = auth_client.post(
        "/api/v1/meal-plans/generate",
        json=_payload(food_preferences=["vegetarian"], duration_days=7),
    )
    assert res.status_code == 422
    assert "terlalu ketat" in res.json()["detail"]


def test_unknown_allergy_code_is_rejected(auth_client: TestClient):
    res = auth_client.post("/api/v1/meal-plans/generate", json=_payload(allergies=["udang"]))
    assert res.status_code == 422
    with pytest.raises(ValueError, match="Alergi tidak dikenal"):
        retriever.label_filters(["udang"], [])


def test_queries_and_filters_follow_template():
    assert retriever.label_filters(["egg_free", "nut_free"], ["vegetarian", "low_spicy"]) == {
        "alergen_telur": False,
        "alergen_kacang": False,
        "vegetarian": True,
        "pedas": False,
    }
    assert (
        retriever.recipe_query("dinner", "lose_weight", ["high_protein", "vegetarian"])
        == "makan malam tinggi protein, mengenyangkan, cocok untuk menurunkan berat badan"
    )


def test_index_contains_only_labeled_main_recipes(fake_rag, db_session: Session):
    db_session.add(
        Recipe(recipe_id="RCP_9001", nama_masakan="Jus Jeruk", kategori="Minuman", kalori_kkal=90.0,
               jenis="pelengkap", **{column: False for column in LABEL_COLUMNS})
    )
    db_session.commit()
    build_index(db_session)
    ids = set(open_collection(RECIPE_COLLECTION).get()["ids"])
    assert ids == {"RCP_0001", "RCP_0002", "RCP_0003", "RCP_0073", "RCP_0100"}

    db_session.add(Recipe(recipe_id="RCP_9002", nama_masakan="Belum Berlabel", jenis="utama"))
    db_session.commit()
    with pytest.raises(ValueError, match="belum berlabel"):
        build_index(db_session)


def test_gemini_only_gets_filtered_candidates(auth_client: TestClient, db_session: Session, fake_rag):
    db_session.add(
        Recipe(recipe_id="PKK_002", nama_masakan="Oatmeal", kalori_kkal=156.0, jenis="pokok",
               **{column: column in {"cocok_sarapan", "vegetarian"} for column in LABEL_COLUMNS})
    )
    db_session.commit()
    res = auth_client.post("/api/v1/meal-plans/generate", json=_payload(allergies=["shellfish_free"]))
    assert res.status_code == 201
    candidate_ids = fake_rag[0]["candidate_ids"]
    assert "RCP_0003" not in {rid for ids in candidate_ids.values() for rid in ids}
    assert set(candidate_ids["dinner"]) == {"RCP_0002", "RCP_0073", "RCP_0100"}
    # Makanan pokok dipisah per waktu makan: oatmeal (cocok_sarapan saja) tidak ditawarkan untuk siang/malam.
    staple_ids = {slot: sorted(ids) for slot, ids in fake_rag[0]["staple_ids"].items()}
    assert staple_ids == {"breakfast": ["PKK_001", "PKK_002"], "lunch": ["PKK_001"], "dinner": ["PKK_001"]}


def test_assign_servings_hits_daily_target(db_session: Session):
    recipes = {r.recipe_id: r for r in db_session.query(Recipe).all()}
    target = SimpleNamespace(
        target_calories=2400.0, macros=SimpleNamespace(protein_g=120.0, carbs_g=300.0, fat_g=80.0)
    )
    day = {"breakfast": ["RCP_0001"], "lunch": ["RCP_0100", "PKK_001"], "dinner": ["RCP_0073"]}
    staples = {"breakfast": set(), "lunch": {"PKK_001"}, "dinner": set()}

    result = assign_servings(day, recipes, staples, target)

    assert [item["recipe_id"] for slot in MEAL_SLOTS for item in result[slot]] == [
        "RCP_0001", "RCP_0100", "PKK_001", "RCP_0073"
    ]
    servings = {item["recipe_id"]: item["servings"] for slot in MEAL_SLOTS for item in result[slot]}
    assert all(s in MAIN_PORTIONS for rid, s in servings.items() if rid != "PKK_001")
    assert servings["PKK_001"] in STAPLE_PORTIONS
    # Semua 1 porsi hanya 1832 kkal (-24%); porsi pilihan backend harus masuk ±10% dari 2400 kkal.
    calories = sum(recipes[rid].kalori_kkal * s for rid, s in servings.items())
    assert abs(calories - 2400) / 2400 <= 0.10
    # Dan kalori tiap waktu makan masuk rentangnya: sarapan & malam 20–30%, siang 40–50%.
    assert check_meal_distribution({"days": [result]}, recipes, 2400.0) == []


def test_meal_distribution_flags_oversized_breakfast(db_session: Session):
    recipes = {r.recipe_id: r for r in db_session.query(Recipe).all()}
    day = {
        "breakfast": [{"recipe_id": "RCP_0100", "servings": 2.0}],  # 1400 kkal = 58% dari 2400
        "lunch": [{"recipe_id": "RCP_0073", "servings": 1.5}],  # 1050 kkal = 44%
        "dinner": [{"recipe_id": "RCP_0002", "servings": 1.0}],  # 600 kkal = 25%
    }
    assert check_meal_distribution({"days": [day]}, recipes, 2400.0) == [
        "Hari 1: sarapan 1400 kkal (58% kalori harian), di luar anjuran 20%–30% (480–720 kkal)."
    ]


def test_invalid_draft_is_retried_with_feedback(auth_client: TestClient, db_session: Session, fake_rag, monkeypatch):
    calls = []

    def first_bad_then_good(messages, candidate_ids, staple_ids, duration_days):
        calls.append(messages)
        draft = fake_draft(candidate_ids, staple_ids, duration_days)
        if len(calls) == 1:
            draft["days"][0]["dinner"].append(candidate_ids["dinner"][1])  # 2 resep utama
        return draft

    monkeypatch.setattr("app.rag.generator.generate_draft", first_bad_then_good)
    res = auth_client.post("/api/v1/meal-plans/generate", json=_payload())
    assert res.status_code == 201
    assert "tepat 1 resep utama" in calls[1][-1][1]  # pesan perbaikan berisi masalahnya
    assert "servings" not in calls[1][-2][1]  # yang dikutip kembali adalah jawaban Gemini (ID saja)
    # Draft yang melanggar aturan wajib tidak dipilih sebagai hasil akhir.
    first_day = res.json()["days"][0]["meals"]
    assert [m["meal_type"] for m in first_day if not m["recipe"]["id"].startswith("PKK")].count("dinner") == 1

    from app.models.generation_log import GenerationLog

    assert db_session.query(GenerationLog).one().attempts == len(calls) > 1


def test_still_unsafe_after_all_attempts_returns_502(auth_client: TestClient, monkeypatch):
    def always_two_mains(messages, candidate_ids, staple_ids, duration_days):
        draft = fake_draft(candidate_ids, staple_ids, duration_days)
        draft["days"][0]["dinner"].append(candidate_ids["dinner"][0])
        return draft

    monkeypatch.setattr("app.rag.generator.generate_draft", always_two_mains)
    res = auth_client.post("/api/v1/meal-plans/generate", json=_payload())
    assert res.status_code == 502
    assert "tepat 1 resep utama" in res.json()["detail"]


def test_ai_service_failure_is_returned_as_service_unavailable(auth_client: TestClient, monkeypatch):
    def fail(*_args):
        raise AIServiceError("Indeks ChromaDB 'resep' kosong.")

    monkeypatch.setattr("app.rag.retriever.retrieve_guidelines", fail)
    res = auth_client.post("/api/v1/meal-plans/generate", json=_payload())
    assert res.status_code == 503
    assert res.json()["detail"] == "Indeks ChromaDB 'resep' kosong."


def test_recent_plans_are_excluded_from_candidates(auth_client: TestClient, monkeypatch):
    excluded = []
    real_retrieve = retriever.retrieve_recipe_ids

    def recording_retrieve(slot, query, labels, exclude_ids, k):
        excluded.append(set(exclude_ids))
        return real_retrieve(slot, query, labels, exclude_ids, k)

    monkeypatch.setattr("app.rag.retriever.retrieve_recipe_ids", recording_retrieve)
    first = auth_client.post("/api/v1/meal-plans/generate", json=_payload(duration_days=1)).json()
    assert excluded[0] == set()
    excluded.clear()
    auth_client.post("/api/v1/meal-plans/generate", json=_payload(duration_days=1))
    assert excluded[0] == set(_recipe_ids(first))


def test_check_draft_rules(db_session: Session):
    recipes = {r.recipe_id: r for r in db_session.query(Recipe).all()}
    candidates = {"breakfast": {"RCP_0001"}, "lunch": {"RCP_0100"}, "dinner": {"RCP_0100"}}
    day = {
        "breakfast": [{"recipe_id": "RCP_0001", "servings": 3.5}],
        "lunch": [{"recipe_id": "RCP_0100", "servings": 1.0}, {"recipe_id": "PKK_001", "servings": 1.5}],
        "dinner": [{"recipe_id": "RCP_0100", "servings": 1.0}, {"recipe_id": "PKK_001", "servings": 1.0}],
    }
    hard, soft = check_draft(
        {"days": [day, day]},
        duration_days=2,
        candidate_ids=candidates,
        staple_ids={"breakfast": set(), "lunch": {"PKK_001"}, "dinner": set()},
        recipes=recipes,
        labels={"alergen_telur": False},
    )
    assert any("porsi 3.5" in v for v in hard)  # resep utama maksimal 3 porsi
    assert any("RCP_0001 melanggar alergen_telur" in v for v in hard)
    # Makanan pokok yang tidak cocok untuk waktu makan itu (di sini: malam) ditolak.
    assert any(v.startswith("Hari 1 dinner: harus tepat 1 resep utama") for v in hard)
    assert not any("lunch: harus tepat" in v for v in hard)
    # Resep utama yang sama di hari berurutan hanya peringatan (soft), bukan penolakan.
    assert len(soft) == 2 and all(v.startswith("Hari 2:") for v in soft)


def test_recipe_detail_preserves_dataset_source_url():
    recipe = Recipe(
        recipe_id="RCP_0042",
        nama_masakan="Tumis Tempe",
        kategori="Hidangan Utama",
        jumlah_porsi=2,
        bahan_bahan="- 100 g tempe",
        cara_memasak="1. Tumis hingga matang.",
        url="https://example.test/tumis-tempe",
    )

    detail = _build_recipe_detail(recipe)

    assert isinstance(detail, RecipeDetail)
    assert detail.url == "https://example.test/tumis-tempe"


# ---------- Parsing bahan & langkah format dataset ----------

def test_split_dataset_ingredients_and_steps():
    assert _split_ingredients("- 1 sdm low-fat milk - 2 butir telur - 50 g bakso") == [
        "1 sdm low-fat milk",
        "2 butir telur",
        "50 g bakso",
    ]
    assert _split_instructions("1. Rebus air. 2. Masukkan 1.5 sdm gula. 3. Sajikan.") == [
        "Rebus air.",
        "Masukkan 1.5 sdm gula.",
        "Sajikan.",
    ]


# ---------- Token & kepemilikan plan ----------

def test_token_roundtrip_and_tamper_detection():
    token = create_access_token("USR_abc")
    assert decode_access_token(token) == "USR_abc"

    header, payload, signature = token.split(".")
    tampered = f"{header}.{payload}.{'A' * len(signature)}"
    try:
        decode_access_token(tampered)
    except ValueError:
        pass
    else:
        raise AssertionError("Token dengan tanda tangan salah harus ditolak")

    expired = create_access_token("USR_abc", expires_minutes=-1)
    try:
        decode_access_token(expired)
    except ValueError:
        pass
    else:
        raise AssertionError("Token kedaluwarsa harus ditolak")


def test_progress_and_plan_ownership_are_per_user(client: TestClient):
    token_a = _register(client, "a@example.com")
    _register(client, "b@example.com")

    res = client.post(
        "/api/v1/meal-plans/generate",
        json=_payload(),
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert res.status_code == 201
    plan_id = res.json()["plan_id"]

    login_a = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "rahasia123"})
    login_b = client.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "rahasia123"})
    assert login_a.json()["progress"]["has_meal_plan"] is True
    assert login_b.json()["progress"]["has_meal_plan"] is False

    token_b = login_b.json()["access_token"]
    own = client.get(f"/api/v1/meal-plans/{plan_id}", headers={"Authorization": f"Bearer {token_a}"})
    other = client.get(f"/api/v1/meal-plans/{plan_id}", headers={"Authorization": f"Bearer {token_b}"})
    anonymous = client.get(f"/api/v1/meal-plans/{plan_id}")
    assert own.status_code == 200
    assert own.json()["source"] == "rag"
    assert other.status_code == 404
    assert anonymous.status_code == 401  # wajib login

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_a}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "a@example.com"


def test_invalid_token_is_rejected(client: TestClient):
    res = client.post(
        "/api/v1/meal-plans/generate",
        json=_payload(),
        headers={"Authorization": "Bearer bukan.token.valid"},
    )
    assert res.status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401


# ---------- Migrasi kolom ringan ----------

def test_add_missing_columns_upgrades_old_meal_plans_table():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE meal_plans (plan_id VARCHAR(50) PRIMARY KEY)"))
        conn.execute(text("INSERT INTO meal_plans (plan_id) VALUES ('MP_old')"))

    _add_missing_columns(engine)
    _add_missing_columns(engine)  # idempotent

    columns = {c["name"] for c in inspect(engine).get_columns("meal_plans")}
    assert {"user_id", "source"} <= columns
    with engine.connect() as conn:
        assert conn.execute(text("SELECT source FROM meal_plans")).scalar_one() == "stub"


# ---------- Hanya 3 waktu makan (tanpa snack) ----------

def test_meal_plan_has_exactly_three_meals_per_day(auth_client: TestClient):
    payload = _payload(duration_days=3)
    payload["meals_per_day"] = 5  # field lama diabaikan
    res = auth_client.post("/api/v1/meal-plans/generate", json=payload)
    assert res.status_code == 201
    for day in res.json()["days"]:
        # Satu waktu makan bisa berisi resep utama + makanan pokok, jadi meal_type boleh berulang berurutan.
        assert list(dict.fromkeys(m["meal_type"] for m in day["meals"])) == ["breakfast", "lunch", "dinner"]


def test_snack_meal_type_is_rejected_by_validation_endpoint(client: TestClient):
    res = client.post(
        "/api/v1/nutrition/validate",
        json={
            "days": [{"day": 1, "meals": [
                {"recipe_id": "RCP_0001", "recipe_name": "Toge Telur", "servings": 1, "meal_type": "snack"}
            ]}],
            "target_nutrition": {"target_calories": 2000, "carbs_g": 250, "protein_g": 100, "fat_g": 67},
        },
    )
    assert res.status_code == 422


# ---------- Generate wajib login ----------

def test_generate_and_plan_detail_require_login(client: TestClient, db_session: Session):
    from app.models.generation_log import GenerationLog

    res = client.post("/api/v1/meal-plans/generate", json=_payload())
    assert res.status_code == 401
    assert res.json()["detail"] == "Silakan login terlebih dahulu."
    assert db_session.query(GenerationLog).count() == 0  # ditolak sebelum generate berjalan

    assert client.get("/api/v1/meal-plans/MP_apa_saja").status_code == 401


def test_legacy_plan_without_owner_is_not_readable(client: TestClient, db_session: Session):
    from app.models.meal_plan import MealPlan

    token = _register(client, "lama@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    plan_id = client.post("/api/v1/meal-plans/generate", json=_payload(), headers=headers).json()["plan_id"]

    # Simulasikan plan lama yang dibuat anonim sebelum generate wajib login
    db_session.query(MealPlan).filter(MealPlan.plan_id == plan_id).update({"user_id": None})
    db_session.commit()

    assert client.get(f"/api/v1/meal-plans/{plan_id}", headers=headers).status_code == 404
