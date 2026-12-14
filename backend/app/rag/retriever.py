import logging
import re

from langchain_core.documents import Document
from app.core.config import settings
from app.rag import AIServiceError
from app.rag.vector_store import GUIDELINE_COLLECTION, RECIPE_COLLECTION, open_index
from app.schemas.user import UserProfile

logger = logging.getLogger(__name__)

SLOT_FILTERS = {"breakfast": "cocok_sarapan", "lunch": "cocok_siang", "dinner": "cocok_malam"}
SLOT_WORDS = {"breakfast": "sarapan", "lunch": "makan siang", "dinner": "makan malam"}
GOAL_QUERY_WORDS = {
    "lose_weight": "mengenyangkan, cocok untuk menurunkan berat badan",
    "maintain": "seimbang dan bergizi",
    "gain_muscle": "tinggi energi, cocok untuk menambah massa otot",
}
GOAL_WORDS = {
    "lose_weight": "menurunkan berat badan",
    "maintain": "menjaga berat badan",
    "gain_muscle": "menambah massa otot",
}
PREFERENCE_QUERY_WORDS = {"high_protein": "tinggi protein", "simple_meals": "praktis dan cepat dibuat"}
GENDER_WORDS = {"male": "laki-laki", "female": "perempuan"}
ACTIVITY_WORDS = {
    "sedentary": "sangat ringan",
    "light": "ringan",
    "moderate": "sedang",
    "active": "berat",
    "very_active": "sangat berat",
}
# Kode alergi frontend
ALLERGY_FILTERS = {
    "nut_free": "alergen_kacang",
    "shellfish_free": "alergen_kerang_udang",
    "dairy_free": "alergen_susu",
    "gluten_free": "alergen_gluten",
    "egg_free": "alergen_telur",
}

def label_filters(allergies: list[str], preferences: list[str]) -> dict[str, bool]:
    # Filter preferensi dan alergi ke label
    unknown = [allergy for allergy in allergies if allergy not in ALLERGY_FILTERS]
    if unknown:
        # Alergi yang tidak punya kolom label tidak bisa dijamin aman, jadi ditolak, bukan diabaikan.
        raise ValueError(
            f"Alergi tidak dikenal: {', '.join(unknown)}. Pilihan: {', '.join(ALLERGY_FILTERS)}."
        )
    labels = {ALLERGY_FILTERS[allergy]: False for allergy in allergies}
    if "vegetarian" in preferences:
        labels["vegetarian"] = True
    if "low_spicy" in preferences:
        labels["pedas"] = False
    return labels

def recipe_query(slot: str, goal: str, preferences: list[str]) -> str:
    # Prompt retrival resep
    words = [PREFERENCE_QUERY_WORDS[p] for p in preferences if p in PREFERENCE_QUERY_WORDS]
    preference_part = f" {', '.join(words)}," if words else ""
    return f"{SLOT_WORDS[slot]}{preference_part} {GOAL_QUERY_WORDS[goal]}"

def guideline_query(profile: UserProfile) -> str:
    return (
        f"anjuran gizi {GENDER_WORDS[profile.gender]} dewasa {profile.age} tahun untuk "
        f"{GOAL_WORDS[profile.diet_goal]}, aktivitas {ACTIVITY_WORDS[profile.activity_level]}"
    )

def retrieve_recipe_ids(
    slot: str,
    query: str,
    labels: dict[str, bool],
    exclude_ids: set[str],
    k: int,
) -> list[str]:
    conditions: list[dict] = [{SLOT_FILTERS[slot]: True}]
    conditions += [{column: value} for column, value in labels.items()]
    if exclude_ids:
        conditions.append({"recipe_id": {"$nin": sorted(exclude_ids)}})
    where = conditions[0] if len(conditions) == 1 else {"$and": conditions}
    return [doc.metadata["recipe_id"] for doc in _search(RECIPE_COLLECTION, query, k, where)]

def retrieve_guidelines(query: str, k: int = 3) -> list[str]:
    return [doc.page_content for doc in _search(GUIDELINE_COLLECTION, query, k, None)]

def _keyword_search(store, query: str, k: int, where: dict | None) -> list[Document]:
    """Fallback pencarian lokal pada ChromaDB saat endpoint embedding tidak tersedia."""
    raw = store._collection.get(where=where, include=["documents", "metadatas"])
    docs = raw.get("documents") or []
    metas = raw.get("metadatas") or []
    tokens = {tok for tok in re.findall(r"\w+", query.lower()) if len(tok) > 2}
    scored: list[tuple[int, Document]] = []
    for text, meta in zip(docs, metas):
        content = text or ""
        content_lower = content.lower()
        score = sum(1 for tok in tokens if tok in content_lower)
        scored.append((score, Document(page_content=content, metadata=meta or {})))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [doc for _, doc in scored[:k]]


def _search(collection: str, query: str, k: int, where: dict | None) -> list[Document]:
    store = open_index(collection)
    if settings.LLM_BASE_URL:
        return _keyword_search(store, query, k, where)
    try:
        return store.similarity_search(query, k=k, filter=where)
    except Exception as exc:  # error embedding Gemini (kuota/jaringan) atau ChromaDB
        raise AIServiceError(f"Pencarian di koleksi '{collection}' gagal: {exc}") from exc
