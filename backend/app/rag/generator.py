import re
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

def _extract_json_text(raw: Any) -> str | None:
    content = getattr(raw, "content", None)
    if isinstance(content, list):
        parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        text = "\n".join(parts)
    elif isinstance(content, str):
        text = content
    else:
        return None
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return None


def generate_draft(
    messages: list[tuple[str, str]],
    candidate_ids: dict[str, list[str]],
    staple_ids: dict[str, list[str]],
    duration_days: int,
) -> dict:
    # Mengirim prompt ke Gemini dan mengembalikan pilihan menu (ID)
    schema = _draft_schema(candidate_ids, staple_ids, duration_days)
    chat = get_chat_model()
    structured = chat.with_structured_output(schema, include_raw=True)
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            if attempt == 0:
                result = structured.invoke(messages)
                if result.get("parsed") is not None:
                    return result["parsed"].model_dump()
                raw = result.get("raw")
            else:
                json_hint = (
                    f"Balas HANYA dengan 1 objek JSON valid (tanpa markdown) berisi key 'days' "
                    f"(tepat {duration_days} objek dengan key 'breakfast', 'lunch', 'dinner' berupa list ID resep) "
                    f"dan key 'note' (string singkat)."
                )
                raw = chat.invoke([*messages, ("human", json_hint)])
        except AIServiceError:
            raise
        except Exception as exc:
            last_error = exc
            continue
        json_text = _extract_json_text(raw)
        if json_text:
            try:
                return schema.model_validate_json(json_text).model_dump()
            except Exception as exc:
                last_error = exc
    if last_error is not None:
        raise AIServiceError(f"Gagal meminta meal plan ke Gemini ({settings.LLM_MODEL}): {last_error}") from last_error
    raise AIServiceError("Gemini mengembalikan jawaban yang tidak sesuai format JSON meal plan.")
