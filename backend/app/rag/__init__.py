MEAL_SLOTS: tuple[str, ...] = ("breakfast", "lunch", "dinner")

class AIServiceError(RuntimeError):
    """Gemini atau ChromaDB tidak bisa dipakai -> HTTP 503."""

class UnsafePlanError(RuntimeError):
    """Meal plan yang dihasilkan tidak aman -> HTTP 502."""
