from typing import Any, Literal
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field, create_model
from app.core.config import settings
from app.rag import MEAL_SLOTS, AIServiceError

def get_chat_model() -> ChatGoogleGenerativeAI:
    if not settings.GOOGLE_API_KEY:
        raise AIServiceError("GOOGLE_API_KEY belum diisi di backend/.env.")
    kwargs: dict[str, Any] = {
        "model": settings.LLM_MODEL,
        "google_api_key": settings.GOOGLE_API_KEY,
        "timeout": settings.LLM_TIMEOUT_SECONDS,
    }
    if settings.LLM_BASE_URL:
        kwargs["base_url"] = settings.LLM_BASE_URL
    return ChatGoogleGenerativeAI(**kwargs)

def _draft_schema(
    candidate_ids: dict[str, list[str]], staple_ids: dict[str, list[str]], duration_days: int
) -> type[BaseModel]:
    #  Generator JSON Schema untuk meal plan draft
    slot_fields: dict[str, Any] = {}
    for slot in MEAL_SLOTS:
        allowed = tuple(candidate_ids[slot] + staple_ids[slot])
        slot_fields[slot] = (
            list[Literal[allowed]],
            Field(min_length=1, max_length=2, description="ID 1 resep utama + maksimal 1 makanan pokok"),
        )
    day = create_model("MenuHarian", **slot_fields)
    return create_model(
        "MealPlanDraft",
        days=(
            list[day],
            Field(
                min_length=duration_days,
                max_length=duration_days,
                description="Satu objek per hari, berurutan dari hari 1",
            ),
        ),
        note=(str, Field(description="1–2 kalimat alasan pemilihan menu berdasarkan pedoman gizi")),
    )

def generate_draft(
    messages: list[tuple[str, str]],
    candidate_ids: dict[str, list[str]],
    staple_ids: dict[str, list[str]],
    duration_days: int,
) -> dict:
    # Mengirim prompt ke Gemini dan mengembalikan pilihan menu (ID)
    schema = _draft_schema(candidate_ids, staple_ids, duration_days)
    structured = get_chat_model().with_structured_output(schema, include_raw=True)
    last_error: Exception | None = None
    for _ in range(2):
        try:
            result = structured.invoke(messages)
        except AIServiceError:
            raise
        except Exception as exc:
            last_error = exc
            continue
        if result.get("parsed") is not None:
            return result["parsed"].model_dump()
        raw = result.get("raw")
        content = getattr(raw, "content", None)
        if isinstance(content, str) and content.strip().startswith("{"):
            try:
                return schema.model_validate_json(content).model_dump()
            except Exception as exc:
                last_error = exc
    if last_error is not None:
        raise AIServiceError(f"Gagal meminta meal plan ke Gemini ({settings.LLM_MODEL}): {last_error}") from last_error
    raise AIServiceError("Gemini mengembalikan jawaban yang tidak sesuai format JSON meal plan.")
