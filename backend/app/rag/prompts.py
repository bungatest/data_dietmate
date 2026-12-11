import json
from app.core.config import settings
from app.models.recipe import Recipe
from app.rag import MEAL_SLOTS
from app.rag.retriever import GENDER_WORDS, GOAL_WORDS, SLOT_WORDS
from app.schemas.nutrition import NutritionResult
from app.schemas.user import UserProfile
from app.services.validation_service import MAIN_SERVINGS_RANGE, MEAL_CALORIE_RANGES, STAPLE_SERVINGS_RANGE

SYSTEM_PROMPT = (
    "Kamu ahli gizi yang menyusun meal plan harian untuk pengguna aplikasi DietMate. "
    "Pilih hanya dari resep yang diberikan dan jangan memberi nasihat medis."
)
SLOT_TITLES = {"breakfast": "SARAPAN", "lunch": "MAKAN SIANG", "dinner": "MAKAN MALAM"}
PREFERENCE_TEXT = {
    "high_protein": "utamakan menu tinggi protein",
    "simple_meals": "utamakan menu praktis (waktu masak singkat)",
    "vegetarian": "vegetarian",
    "low_spicy": "tidak pedas",
}

def _recipe_line(recipe: Recipe) -> str:
    return (
        f"{recipe.recipe_id} | {recipe.nama_masakan} | {recipe.kalori_kkal or 0:g} kkal | "
        f"protein {recipe.protein_g or 0:g} g | karbo {recipe.karbohidrat_g or 0:g} g | "
        f"lemak {recipe.lemak_g or 0:g} g | masak {recipe.waktu_masak_menit or '-'} menit"
    )

def build_messages(
    *,
    profile: UserProfile,
    target: NutritionResult,
    duration_days: int,
    candidates: dict[str, list[Recipe]],
    staples: dict[str, list[Recipe]],
    guidelines: list[str],
) -> list[tuple[str, str]]:
    preferences = [PREFERENCE_TEXT[p] for p in profile.preferences if p in PREFERENCE_TEXT]
    slot_kcal = {
        slot: (low * target.target_calories, high * target.target_calories)
        for slot, (low, high) in MEAL_CALORIE_RANGES.items()
    }
    lines = [
        "[DATA PENGGUNA]",
        f"{GENDER_WORDS[profile.gender].capitalize()}, {profile.age} tahun, BMI {target.bmi} "
        f"({target.bmi_category}). Tujuan: {GOAL_WORDS[profile.diet_goal]}. Durasi: {duration_days} hari.",
        f"Target harian: {target.target_calories:.0f} kkal, protein {target.macros.protein_g:.0f} g, "
        f"karbohidrat {target.macros.carbs_g:.0f} g, lemak {target.macros.fat_g:.0f} g.",
        "Kalori per waktu makan: "
        + ", ".join(f"{SLOT_WORDS[slot]} {slot_kcal[slot][0]:.0f}-{slot_kcal[slot][1]:.0f} kkal" for slot in MEAL_SLOTS)
        + ".",
        f"Preferensi: {', '.join(preferences) or 'tidak ada'}.",
        "",
        "[PEDOMAN GIZI]",
        *(f"- {chunk}" for chunk in guidelines),
    ]
    for slot in MEAL_SLOTS:
        lines += ["", f"[KANDIDAT {SLOT_TITLES[slot]}] (id | nama | nilai gizi per porsi)"]
        lines += [_recipe_line(recipe) for recipe in candidates[slot]]
        lines += [f"Makanan pokok untuk {SLOT_WORDS[slot]} (opsional, maksimal 1):"]
        lines += [_recipe_line(recipe) for recipe in staples[slot]] or ["(tidak ada)"]
    lines += [
        "",
        "[ATURAN]",
        "1. Gunakan HANYA id dari daftar di atas, sesuai waktu makannya.",
        f"2. Susun tepat {duration_days} hari; setiap hari wajib ada breakfast, lunch, dan dinner.",
        "3. Setiap waktu makan: tepat 1 resep utama dari kandidatnya, ditambah maksimal 1 makanan pokok "
        "dari daftar waktu makan itu. Jangan tambahkan makanan pokok bila resep utamanya sudah berbasis "
        "karbohidrat (nasi, roti, mie, pasta, oat, pancake, kentang).",
        "4. Tulis id saja tanpa porsi. Porsi dihitung sistem: resep utama "
        f"{MAIN_SERVINGS_RANGE[0]:g}-{MAIN_SERVINGS_RANGE[1]:g} porsi, makanan pokok "
        f"{STAPLE_SERVINGS_RANGE[0]:g}-{STAPLE_SERVINGS_RANGE[1]:g} porsi.",
        "5. Pilih kombinasi resep yang total gizi hariannya bisa mendekati target setelah porsinya diatur "
        f"(kalori ±{settings.NUTRITION_TOLERANCE_PCT:g}%, protein/karbohidrat/lemak "
        f"±{settings.MACRO_TOLERANCE_PCT:g}%). Makanan pokok menambah kalori dari karbohidrat "
        "tanpa banyak menambah protein.",
        f"6. Satu resep utama paling banyak dipakai {settings.MAX_RECIPE_REPEATS} kali "
        "dan tidak boleh di hari yang berurutan.",
        "7. Ikuti preferensi dan pedoman gizi di atas.",
        "8. Isi 'note' dengan 1-2 kalimat alasan pemilihan menu dan pedoman gizi yang diikuti.",
    ]
    return [("system", SYSTEM_PROMPT), ("human", "\n".join(lines))]


def add_feedback(
    messages: list[tuple[str, str]],
    draft: dict,
    problems: list[str],
) -> list[tuple[str, str]]:
    # Prompt feedback perbaikan jawaban
    feedback = (
        "Jawaban sebelumnya belum memenuhi aturan:\n"
        + "\n".join(f"- {problem}" for problem in problems)
        + "\nPorsi sudah diatur sistem sebaik mungkin, jadi perbaiki dengan mengganti resep di hari yang "
        "bermasalah (mis. protein berlebih → pilih resep yang proteinnya lebih rendah atau tambahkan "
        "makanan pokok). Gunakan kandidat yang sama."
    )
    return [*messages, ("ai", json.dumps(draft, ensure_ascii=False)), ("human", feedback)]
