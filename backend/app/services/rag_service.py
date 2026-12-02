from dataclasses import dataclass
from functools import lru_cache
import json
import logging
from pathlib import Path
from threading import Lock
from typing import Any, Mapping, Sequence

from app.core.config import settings

logger = logging.getLogger(__name__)

MEAL_SLOTS = ("breakfast", "lunch", "dinner")
RECIPE_COLLECTION = "dietmate_recipes"
_INDEX_LOCK = Lock()


class RagServiceError(RuntimeError):
    """Raised when retrieval or local LLM generation cannot complete safely."""


@dataclass(frozen=True)
class RagResult:
    ranked_recipe_ids: dict[str, list[str]]
    retrieved_recipes: list[dict[str, Any]]
    prompt: str
    raw_output: str
    model: str


@dataclass
class _RagRuntime:
    collection: Any
    embedding_model: Any
    ollama_client: Any


def _value(recipe: Any, key: str, default: Any = "") -> Any:
    if isinstance(recipe, Mapping):
        return recipe.get(key, default)
    return getattr(recipe, key, default)


def _recipe_document(recipe: Any) -> tuple[str, dict[str, Any]]:
    recipe_id = str(_value(recipe, "recipe_id")).strip()
    if not recipe_id:
        raise ValueError("Setiap resep harus memiliki recipe_id.")

    name = str(_value(recipe, "nama_masakan")).strip()
    if not name:
        raise ValueError(f"Resep {recipe_id} tidak memiliki nama_masakan.")

    category = str(_value(recipe, "kategori") or "")
    ingredients = str(_value(recipe, "bahan_bahan") or "")
    instructions = str(_value(recipe, "cara_memasak") or "")
    calories = float(_value(recipe, "kalori_kkal", 0) or 0)
    protein = float(_value(recipe, "protein_g", 0) or 0)
    carbs = float(_value(recipe, "karbohidrat_g", 0) or 0)
    fat = float(_value(recipe, "lemak_g", 0) or 0)
    servings = int(_value(recipe, "jumlah_porsi", 1) or 1)
    basis = str(_value(recipe, "basis_porsi") or "1 porsi")
    url = str(_value(recipe, "url") or "")

    document = (
        f"Recipe ID: {recipe_id}\n"
        f"Nama masakan: {name}\n"
        f"Kategori: {category}\n"
        f"Jumlah porsi: {servings} ({basis})\n"
        f"Nutrisi: {calories:g} kkal, protein {protein:g} g, "
        f"karbohidrat {carbs:g} g, lemak {fat:g} g\n"
        f"Bahan-bahan: {ingredients}\n"
        f"Cara memasak: {instructions}"
    )
    metadata = {
        "recipe_id": recipe_id,
        "nama_masakan": name,
        "kategori": category,
        "kalori_kkal": calories,
        "protein_g": protein,
        "karbohidrat_g": carbs,
        "lemak_g": fat,
        "jumlah_porsi": servings,
        "basis_porsi": basis,
        "url": url,
    }
    return document, metadata


def _chroma_path() -> Path:
    path = Path(settings.RAG_CHROMA_PATH).expanduser()
    if not path.is_absolute():
        path = Path(__file__).resolve().parents[3] / path
    return path


@lru_cache(maxsize=1)
def _get_runtime() -> _RagRuntime:
    try:
        import chromadb
        import ollama
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RagServiceError(
            "Dependency RAG belum terpasang. Install backend/requirements-rag.txt."
        ) from exc

    device = "cuda" if _cuda_available() else "cpu"
    embedding_model = SentenceTransformer(settings.RAG_EMBEDDING_MODEL, device=device)
    client = chromadb.PersistentClient(path=str(_chroma_path()))
    collection = client.get_or_create_collection(
        name=RECIPE_COLLECTION,
        metadata={
            "hnsw:space": "cosine",
            "embedding_model": settings.RAG_EMBEDDING_MODEL,
        },
    )
    if collection.metadata.get("embedding_model") != settings.RAG_EMBEDDING_MODEL:
        client.delete_collection(RECIPE_COLLECTION)
        collection = client.create_collection(
            name=RECIPE_COLLECTION,
            metadata={
                "hnsw:space": "cosine",
                "embedding_model": settings.RAG_EMBEDDING_MODEL,
            },
        )
    ollama_client = ollama.Client(
        host=settings.RAG_OLLAMA_HOST,
        timeout=settings.RAG_TIMEOUT_SECONDS,
    )
    return _RagRuntime(collection, embedding_model, ollama_client)


def _cuda_available() -> bool:
    try:
        import torch
    except ImportError:
        return False
    return torch.cuda.is_available()


def _sync_recipe_index(runtime: _RagRuntime, recipes: Sequence[Any]) -> None:
    with _INDEX_LOCK:
        _sync_recipe_index_locked(runtime, recipes)


def _sync_recipe_index_locked(runtime: _RagRuntime, recipes: Sequence[Any]) -> None:
    documents_by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    for recipe in recipes:
        document, metadata = _recipe_document(recipe)
        documents_by_id[metadata["recipe_id"]] = (document, metadata)

    if not documents_by_id:
        raise RagServiceError("Dataset resep kosong; indeks RAG tidak dapat dibuat.")

    existing = runtime.collection.get(include=["documents"])
    existing_documents = dict(zip(existing["ids"], existing["documents"] or []))
    expected_documents = {
        recipe_id: document
        for recipe_id, (document, _metadata) in documents_by_id.items()
    }
    if existing_documents == expected_documents:
        return

    if existing["ids"]:
        runtime.collection.delete(ids=existing["ids"])

    recipe_ids = list(documents_by_id)
    batch_size = 32
    for start in range(0, len(recipe_ids), batch_size):
        batch_ids = recipe_ids[start : start + batch_size]
        batch_documents = [documents_by_id[recipe_id][0] for recipe_id in batch_ids]
        batch_metadata = [documents_by_id[recipe_id][1] for recipe_id in batch_ids]
        embeddings = runtime.embedding_model.encode(
            batch_documents,
            normalize_embeddings=True,
            show_progress_bar=False,
        ).tolist()
        runtime.collection.add(
            ids=batch_ids,
            documents=batch_documents,
            metadatas=batch_metadata,
            embeddings=embeddings,
        )
    logger.info("Indexed %s dataset recipes into ChromaDB.", len(recipe_ids))


def _retrieve_slot(
    runtime: _RagRuntime,
    query: str,
    candidate_ids: Sequence[str],
) -> list[dict[str, Any]]:
    if not candidate_ids:
        raise RagServiceError("Tidak ada resep yang lolos filter keamanan untuk waktu makan.")

    query_embedding = runtime.embedding_model.encode(
        query,
        normalize_embeddings=True,
        show_progress_bar=False,
    ).tolist()
    result = runtime.collection.query(
        query_embeddings=[query_embedding],
        n_results=min(settings.RAG_RETRIEVAL_K, len(candidate_ids)),
        where={"recipe_id": {"$in": list(candidate_ids)}},
        include=["documents", "metadatas", "distances"],
    )
    ids = result["ids"][0]
    documents = result["documents"][0]
    metadatas = result["metadatas"][0]
    distances = result["distances"][0]
    return [
        {
            "recipe_id": str(metadata["recipe_id"]),
            "document": document,
            "distance": float(distance),
            "metadata": metadata,
        }
        for document, metadata, distance in zip(documents, metadatas, distances)
    ]


def rank_recipes_for_slots(
    *,
    all_recipes: Sequence[Any],
    candidates_by_slot: Mapping[str, Sequence[Any]],
    queries_by_slot: Mapping[str, str],
) -> RagResult:
    """Retrieve safe database recipes and ask Qwen to rank only those recipe IDs."""
    runtime = _get_runtime()
    _sync_recipe_index(runtime, all_recipes)

    retrieved_by_slot: dict[str, list[dict[str, Any]]] = {}
    for slot in MEAL_SLOTS:
        candidates = candidates_by_slot.get(slot, [])
        query = queries_by_slot.get(slot, "").strip()
        if not query:
            raise ValueError(f"Query RAG untuk '{slot}' tidak boleh kosong.")
        retrieved = _retrieve_slot(
            runtime,
            query,
            [str(_value(recipe, "recipe_id")) for recipe in candidates],
        )
        if not retrieved:
            raise RagServiceError(f"ChromaDB tidak menemukan kandidat resep untuk '{slot}'.")
        retrieved_by_slot[slot] = retrieved

    schema = {
        "type": "object",
        "properties": {
            slot: {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": [item["recipe_id"] for item in retrieved_by_slot[slot]],
                },
                "minItems": len(retrieved_by_slot[slot]),
                "maxItems": len(retrieved_by_slot[slot]),
                "uniqueItems": True,
            }
            for slot in MEAL_SLOTS
        },
        "required": list(MEAL_SLOTS),
        "additionalProperties": False,
    }
    context = "\n\n".join(
        f"## {slot}\nPermintaan: {queries_by_slot[slot]}\n"
        + "\n\n".join(item["document"] for item in retrieved_by_slot[slot])
        for slot in MEAL_SLOTS
    )
    prompt = (
        "Urutkan recipe_id pada setiap waktu makan dari yang paling sesuai. "
        "Pertahankan semua ID yang tersedia tepat satu kali pada daftar waktu makan "
        "yang sama. Jangan membuat ID baru, mengubah nutrisi, atau menambahkan resep.\n\n"
        f"Konteks kandidat:\n{context}"
    )

    try:
        import httpx
        import ollama

        response = runtime.ollama_client.chat(
            model=settings.RAG_LLM_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Anda adalah pemeringkat resep DietMate. Pilih dan urutkan hanya "
                        "recipe_id yang tersedia di konteks. Jangan memberi nasihat medis."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            format=schema,
            options={"temperature": 0},
        )
    except ImportError as exc:
        raise RagServiceError(
            "Dependency Ollama belum terpasang. Install backend/requirements-rag.txt."
        ) from exc
    except (ollama.ResponseError, httpx.HTTPError) as exc:
        raise RagServiceError(
            f"Gagal meminta peringkat resep ke Ollama ({settings.RAG_LLM_MODEL}): {exc}"
        ) from exc

    raw_output = response.message.content
    try:
        parsed = json.loads(raw_output)
    except json.JSONDecodeError as exc:
        raise RagServiceError("Qwen mengembalikan hasil yang bukan JSON valid.") from exc
    if not isinstance(parsed, dict) or set(parsed) != set(MEAL_SLOTS):
        raise RagServiceError("Qwen mengembalikan struktur JSON yang tidak valid.")

    ranked_recipe_ids: dict[str, list[str]] = {}
    retrieved_records: list[dict[str, Any]] = []
    for slot in MEAL_SLOTS:
        allowed_ids = {item["recipe_id"] for item in retrieved_by_slot[slot]}
        ranked_ids = parsed.get(slot)
        if (
            not isinstance(ranked_ids, list)
            or not all(isinstance(recipe_id, str) for recipe_id in ranked_ids)
            or len(ranked_ids) != len(allowed_ids)
            or set(ranked_ids) != allowed_ids
        ):
            raise RagServiceError(
                f"Qwen mengembalikan kandidat recipe_id yang tidak lengkap atau tidak valid untuk '{slot}'."
            )
        ranked_recipe_ids[slot] = ranked_ids
        retrieved_records.append(
            {
                "meal_type": slot,
                "recipe_ids": [item["recipe_id"] for item in retrieved_by_slot[slot]],
            }
        )

    return RagResult(
        ranked_recipe_ids=ranked_recipe_ids,
        retrieved_recipes=retrieved_records,
        prompt=prompt,
        raw_output=raw_output,
        model=settings.RAG_LLM_MODEL,
    )
