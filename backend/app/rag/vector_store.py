from pathlib import Path
from langchain_chroma import Chroma
from app.core.config import settings
from app.rag import AIServiceError
from app.rag.embeddings import get_embeddings

RECIPE_COLLECTION = "resep"
GUIDELINE_COLLECTION = "pedoman_gizi"
REPO_ROOT = Path(__file__).resolve().parents[3]

def chroma_path() -> Path:
    path = Path(settings.CHROMA_PATH).expanduser()
    return path if path.is_absolute() else REPO_ROOT / path

def open_collection(name: str) -> Chroma:
    # Membuka koleksi ChromaDB, membuat baru bila belum ada
    return Chroma(
        collection_name=name,
        embedding_function=get_embeddings(),
        persist_directory=str(chroma_path()),
        collection_metadata={"hnsw:space": "cosine", "embedding_model": settings.EMBEDDING_MODEL},
    )

def open_index(name: str) -> Chroma:
    # Membuka indeks ChromaDB
    store = open_collection(name)
    collection = store._collection
    if collection.count() == 0:
        raise AIServiceError(f"Indeks ChromaDB '{name}' kosong. Jalankan: python -m app.rag.build_index")
    built_with = (collection.metadata or {}).get("embedding_model")
    if built_with != settings.EMBEDDING_MODEL:
        raise AIServiceError(
            f"Indeks '{name}' dibuat dengan model '{built_with}', sedangkan EMBEDDING_MODEL="
            f"'{settings.EMBEDDING_MODEL}'. Jalankan ulang: python -m app.rag.build_index"
        )
    return store
