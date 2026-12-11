from functools import lru_cache

from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.core.config import settings
from app.rag import AIServiceError


@lru_cache(maxsize=1)
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    """SATU-SATUNYA tempat model embedding dibuat. Ganti model cukup di sini (lihat RANCANGAN bagian 17).

    embed_documents() otomatis memakai task RETRIEVAL_DOCUMENT dan embed_query() memakai RETRIEVAL_QUERY.
    """
    if not settings.GOOGLE_API_KEY:
        raise AIServiceError("GOOGLE_API_KEY belum diisi di backend/.env.")
    return GoogleGenerativeAIEmbeddings(
        model=settings.EMBEDDING_MODEL,
        google_api_key=settings.GOOGLE_API_KEY,
    )
