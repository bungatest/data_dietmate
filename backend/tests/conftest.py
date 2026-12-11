from collections.abc import Generator
from fastapi.testclient import TestClient
from langchain_core.embeddings import DeterministicFakeEmbedding
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from app.api.dependencies import get_db
from app.core.config import settings
from app.db.database import Base
from app.main import app
from app.models.recipe import LABEL_COLUMNS, Recipe
from app.rag import MEAL_SLOTS
from app.rag.build_index import build_index

def _labels(*true_columns: str, jenis: str = "utama") -> dict:
    # Label resep untuk uji
    return {"jenis": jenis, **{column: column in true_columns for column in LABEL_COLUMNS}}


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    # Menyediakan session database SQLite pengujian
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()
    sample_recipes = [
        Recipe(
            recipe_id="RCP_0001",
            nama_masakan="Toge Telur",
            kategori="Makanan Pembuka",
            jumlah_porsi=1,
            basis_porsi="1 porsi",
            kalori_kkal=252.0,
            protein_g=21.9,
            karbohidrat_g=26.73,
            lemak_g=6.84,
            bahan_bahan="- 1 besar egg - 150 gram sprouts - 50 g bakso daging sapi",
            **_labels("cocok_sarapan", "cocok_siang", "alergen_telur"),
        ),
        Recipe(
            recipe_id="RCP_0002",
            nama_masakan="Tumis Labu Siam",
            kategori="Makanan Pembuka",
            jumlah_porsi=5,
            basis_porsi="1 porsi",
            kalori_kkal=600.0,
            protein_g=25.0,
            karbohidrat_g=80.0,
            lemak_g=20.0,
            bahan_bahan="- 329 gram labu siam - 27 gram bawang merah - 5 gram bawang putih",
            **_labels("cocok_sarapan", "cocok_siang", "cocok_malam", "vegetarian"),
        ),
        Recipe(
            recipe_id="RCP_0003",
            nama_masakan="Dimsum Ayam Udang",
            kategori="Makanan Pembuka",
            jumlah_porsi=27,
            basis_porsi="1 porsi",
            kalori_kkal=500.0,
            protein_g=35.0,
            karbohidrat_g=50.0,
            lemak_g=16.0,
            bahan_bahan="- 100 gram udang - 200 gram paha ayam - 68 gram telur",
            **_labels("cocok_sarapan", "alergen_kerang_udang", "alergen_telur", "alergen_gluten"),
        ),
        Recipe(
            recipe_id="RCP_0073",
            nama_masakan="Ayam Teriyaki",
            kategori="Hidangan Utama",
            jumlah_porsi=2,
            basis_porsi="1 porsi",
            kalori_kkal=700.0,
            protein_g=40.0,
            karbohidrat_g=85.0,
            lemak_g=22.0,
            bahan_bahan="- 250 gram dada ayam - 2 sdm saus teriyaki - 1 siung bawang putih",
            **_labels("cocok_siang", "cocok_malam", "alergen_gluten"),
        ),
        Recipe(
            recipe_id="RCP_0100",
            nama_masakan="Nasi Ayam Panggang Sayur",
            kategori="Hidangan Utama",
            jumlah_porsi=1,
            basis_porsi="1 porsi",
            kalori_kkal=700.0,
            protein_g=35.0,
            karbohidrat_g=85.0,
            lemak_g=24.0,
            bahan_bahan="- 150 gram nasi putih - 150 gram dada ayam - 100 gram brokoli",
            **_labels("cocok_sarapan", "cocok_siang", "cocok_malam"),
        ),
        Recipe(
            recipe_id="PKK_001",
            nama_masakan="Nasi Putih",
            kategori="Makanan Pokok",
            jumlah_porsi=1,
            basis_porsi="1 porsi (100 g)",
            kalori_kkal=180.0,
            protein_g=3.0,
            karbohidrat_g=39.8,
            lemak_g=0.3,
            bahan_bahan="- 100 gram nasi putih",
            **_labels("cocok_sarapan", "cocok_siang", "cocok_malam", "vegetarian", jenis="pokok"),
        ),
    ]
    session.add_all(sample_recipes)
    session.commit()

    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()

def fake_draft(
    candidate_ids: dict[str, list[str]], staple_ids: dict[str, list[str]], duration_days: int
) -> dict:
    """Jawaban Gemini palsu (ID saja, porsi dihitung backend): resep utama bergilir, makanan pokok siang."""
    days = []
    for day in range(duration_days):
        menu = {slot: [candidate_ids[slot][day % len(candidate_ids[slot])]] for slot in MEAL_SLOTS}
        if staple_ids["lunch"]:
            menu["lunch"].append(staple_ids["lunch"][0])
        days.append(menu)
    return {"days": days, "note": "Menu uji."}

@pytest.fixture
def fake_rag(db_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """ChromaDB sungguhan di folder sementara + embedding & Gemini palsu, jadi test tidak butuh API key.

    Mengembalikan daftar argumen setiap panggilan generate_draft (untuk diperiksa test).
    """
    monkeypatch.setattr(settings, "CHROMA_PATH", str(tmp_path / "chroma_db"))
    monkeypatch.setattr("app.rag.vector_store.get_embeddings", lambda: DeterministicFakeEmbedding(size=32))
    monkeypatch.setattr("app.rag.build_index.EMBED_PAUSE_SECONDS", 0)
    build_index(db_session)

    calls: list[dict] = []

    def _generate_draft(messages, candidate_ids, staple_ids, duration_days):
        calls.append({"messages": messages, "candidate_ids": candidate_ids, "staple_ids": staple_ids})
        return fake_draft(candidate_ids, staple_ids, duration_days)

    monkeypatch.setattr("app.rag.generator.generate_draft", _generate_draft)
    return calls


@pytest.fixture
def client(
    db_session: Session, fake_rag: list[dict], monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    """Menyediakan FastAPI TestClient yang memakai session database SQLite pengujian."""
    monkeypatch.setattr("app.main.init_db", lambda: None)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()



@pytest.fixture
def auth_client(client: TestClient) -> TestClient:
    """TestClient yang sudah login (generate meal plan wajib login)."""
    res = client.post(
        "/api/v1/auth/register",
        json={"name": "Penguji", "email": "penguji@example.com", "password": "rahasia123"},
    )
    assert res.status_code == 201, res.text
    client.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
    return client
