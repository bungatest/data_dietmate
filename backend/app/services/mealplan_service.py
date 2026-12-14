from datetime import datetime, timezone
from itertools import product
import json
import math
import re
import time
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.meal_plan import MealPlan
from app.models.recipe import Recipe
from app.rag import MEAL_SLOTS, UnsafePlanError, generator, prompts, retriever
from app.schemas.mealplan import (
    MealPlanDay,
    MealPlanResponse,
    NutritionSummary,
    NutritionValues,
    PlannedMeal,
    RecipeDetail,
    UnifiedMealPlanRequest,
    ValidationSummary,
)
from app.schemas.nutrition import (
    DayValidationInput,
    MealValidationItem,
    NutritionResult,
    TargetNutritionInput,
)
from app.schemas.user import UserProfile
from app.services.generation_log_service import GenerationTrace, record_generation
from app.services.nutrition_service import calculate_user_nutrition
from app.services.profile_service import upsert_profile
from app.services.validation_service import (
    MAIN_SERVINGS_RANGE,
    MEAL_CALORIE_RANGES,
    STAPLE_SERVINGS_RANGE,
    check_draft,
    check_meal_distribution,
    recipe_from_orm,
    validate_meal_plan,
)

MEALS_PER_DAY = len(MEAL_SLOTS)

GOAL_MAPPING = {
    "weight_loss": "lose_weight",
    "maintenance": "maintain",
    "muscle_gain": "gain_muscle",
    "lose_weight": "lose_weight",
    "maintain": "maintain",
    "gain_muscle": "gain_muscle",
}

COOLDOWN_STEPS = (2, 1, 0)

def _halves(low: float, high: float) -> tuple[float, ...]:
    return tuple(step / 2 for step in range(int(low * 2), int(high * 2) + 1))

MAIN_PORTIONS = _halves(*MAIN_SERVINGS_RANGE)
STAPLE_PORTIONS = _halves(*STAPLE_SERVINGS_RANGE)

def _split_ingredients(text: str | None) -> list[str]:
    # Memecah bahan masakan 
    if not text:
        return []
    items = re.split(r"[\n;]+|(?:^|\s)-\s+", text)
    return [item.strip(" -") for item in items if item and item.strip(" -")]

def _split_instructions(text: str | None) -> list[str]:
    # Memecah langkah memasak
    if not text:
        return []
    items = re.split(r"[\n;]+|(?:^|\s)\d+[\.\)]\s+", text)
    return [item.strip() for item in items if item and item.strip()]

def _build_recipe_detail(recipe: Recipe) -> RecipeDetail:
    # Membentuk objek RecipeDetail lengkap untuk halaman resep frontend
    ingredients = _split_ingredients(recipe.bahan_bahan)
    instructions = _split_instructions(recipe.cara_memasak)
    tags = [recipe.kategori.strip()] if recipe.kategori else ["Sehat"]

    return RecipeDetail(
        id=recipe.recipe_id,
        name=recipe.nama_masakan,
        description=recipe.ringkasan or f"Resep lezat dan bergizi {recipe.nama_masakan}",
        prep_time_minutes=recipe.waktu_masak_menit or 20,
        servings=recipe.jumlah_porsi or 1,
        ingredients=ingredients or ["Bahan makanan segar sesuai takaran porsi"],
        instructions=instructions or ["Masak hingga matang dan sajikan hangat."],
        tags=tags,
        url=recipe.url,
    )

def _extract_user_profile_and_options(
    request: UnifiedMealPlanRequest,
) -> tuple[UserProfile, int]:
    # Ekstrak profil pengguna dan durasi dari request
    if request.profile is not None:
        raw_goal = request.preferences.goal if request.preferences else "maintenance"
        diet_goal = GOAL_MAPPING.get(raw_goal, "maintain")
        allergies = request.preferences.allergies if request.preferences else []
        preferences = request.preferences.food_preferences if request.preferences else []
        duration = request.preferences.duration_days if request.preferences else request.duration_days

        profile = UserProfile(
            age=request.profile.age,
            gender=request.profile.gender,
            weight_kg=request.profile.weight_kg,
            height_cm=request.profile.height_cm,
            activity_level=request.profile.activity_level,
            diet_goal=diet_goal,  # type: ignore[arg-type]
            allergies=allergies,    # type: ignore[arg-type]
            preferences=preferences,    # type: ignore[arg-type]
        )
        return profile, duration

    if request.user_profile is not None:
        return request.user_profile, request.duration_days

    raise ValueError("Request harus menyertakan data 'profile'.")

def generate_meal_plan(
    db: Session,
    request: UnifiedMealPlanRequest,
    user_id: str | None = None,
) -> MealPlanResponse:
    # Generate meal plan
    request_payload = request.model_dump(mode="json", exclude_none=True)
    trace = GenerationTrace(source="rag")
    started = time.perf_counter()

    def _elapsed_ms() -> int:
        return int((time.perf_counter() - started) * 1000)
    try:
        if user_id is not None and request.profile is not None:
            upsert_profile(db, user_id, request.profile, request.preferences, commit=False)
        response = _generate_with_rag(db, request, user_id=user_id, trace=trace)
    except Exception as exc:
        db.rollback()
        record_generation(
            db,
            trace=trace,
            status="failed",
            request_payload=request_payload,
            latency_ms=_elapsed_ms(),
            user_id=user_id,
            error_message=f"{type(exc).__name__}: {exc}",
        )
        raise

    record_generation(
        db,
        trace=trace,
        status="success",
        request_payload=request_payload,
        latency_ms=_elapsed_ms(),
        user_id=user_id,
        plan_id=response.plan_id,
        validation_passed=response.validation.passed,
        validation_warnings=response.validation.warnings,
    )
    return response

def _recent_recipe_ids(db: Session, user_id: str | None, plans_back: int) -> set[str]:
    if user_id is None or plans_back == 0:
        return set()
    records = (
        db.query(MealPlan)
        .filter(MealPlan.user_id == user_id)
        .order_by(MealPlan.created_at.desc(), MealPlan.plan_id.desc())
        .limit(plans_back)
        .all()
    )
    return {meal["recipe"]["id"] for record in records for day in record.days for meal in day["meals"]}

def _validation_days(draft: dict) -> list[DayValidationInput]:
    return [
        DayValidationInput(
            day=day_number,
            meals=[
                MealValidationItem(recipe_id=item["recipe_id"], servings=item["servings"], meal_type=slot)
                for slot in MEAL_SLOTS
                for item in day[slot]
            ],
        )
        for day_number, day in enumerate(draft["days"], start=1)
    ]

def assign_servings(
    day: dict[str, list[str]],
    recipes: dict[str, Recipe],
    staple_ids: dict[str, set[str]],
    target: NutritionResult,
) -> dict[str, list[dict]]:
    # Menghitung porsi tiap resep 
    goals = (target.target_calories, target.macros.protein_g, target.macros.carbs_g, target.macros.fat_g)
    tolerances = (settings.NUTRITION_TOLERANCE_PCT,) + (settings.MACRO_TOLERANCE_PCT,) * 3
    # Rentang kkal tiap waktu makan
    slot_ranges = [
        tuple(share * target.target_calories for share in MEAL_CALORIE_RANGES[slot]) for slot in MEAL_SLOTS
    ]
    slot_options = []
    for slot in MEAL_SLOTS:
        items = []
        for recipe_id in day[slot]:
            recipe = recipes[recipe_id]
            nutrients = [
                float(value or 0.0)
                for value in (recipe.kalori_kkal, recipe.protein_g, recipe.karbohidrat_g, recipe.lemak_g)
            ]
            items.append((nutrients, STAPLE_PORTIONS if recipe_id in staple_ids[slot] else MAIN_PORTIONS))
        slot_options.append([
            (portions, [sum(n[i] * p for (n, _), p in zip(items, portions)) for i in range(4)])
            for portions in product(*(steps for _, steps in items))
        ])

    def score(choice) -> tuple[int, float]:
        daily = [sum(totals[i] for _, totals in choice) for i in range(4)]
        deviations = [(actual - goal) / goal * 100 for actual, goal in zip(daily, goals)]
        # Kelebihan/kekurangan kalori tiap waktu makan dari rentangnya (0 bila di dalam), dalam % kalori harian.
        slot_excess = [
            max(low - totals[0], totals[0] - high, 0.0) / goals[0] * 100
            for (_, totals), (low, high) in zip(choice, slot_ranges)
        ]
        outside = sum(abs(dev) > tol for dev, tol in zip(deviations, tolerances)) + sum(e > 0 for e in slot_excess)
        distance = sum((dev / tol) ** 2 for dev, tol in zip(deviations, tolerances))
        distance += 2.0 * sum((excess / tolerances[0]) ** 2 for excess in slot_excess)
        return outside, distance

    # shortcut: coba semua kombinasi (≤24³ per hari); bila 1 waktu makan boleh >2 item
    best = min(product(*slot_options), key=score)
    return {
        slot: [{"recipe_id": recipe_id, "servings": servings} for recipe_id, servings in zip(day[slot], portions)]
        for slot, (portions, _) in zip(MEAL_SLOTS, best)
    }

def _generate_with_rag(
    db: Session,
    request: UnifiedMealPlanRequest,
    user_id: str | None,
    trace: GenerationTrace,
) -> MealPlanResponse:
    # Pipeline RAG: Retrieval, Augmentation, Generation
    profile, duration_days = _extract_user_profile_and_options(request)
    target = calculate_user_nutrition(profile)
    labels = retriever.label_filters(profile.allergies, profile.preferences)

    recipes = {recipe.recipe_id: recipe for recipe in db.query(Recipe).all()}
    if not recipes:
        raise LookupError("Tabel 'recipes' di database kosong. Harap load resep terlebih dahulu.")
    staples = {
        slot: [
            recipe
            for recipe in recipes.values()
            if recipe.jenis == "pokok"
            and getattr(recipe, retriever.SLOT_FILTERS[slot])
            and all(getattr(recipe, col) == want for col, want in labels.items())
        ]
        for slot in MEAL_SLOTS
    }

    queries = {slot: retriever.recipe_query(slot, profile.diet_goal, profile.preferences) for slot in MEAL_SLOTS}

    min_candidates = math.ceil(duration_days / settings.MAX_RECIPE_REPEATS)
    for plans_back in COOLDOWN_STEPS:
        exclude_ids = _recent_recipe_ids(db, user_id, plans_back)
        candidate_ids = {
            slot: [
                recipe_id
                for recipe_id in retriever.retrieve_recipe_ids(
                    slot, queries[slot], labels, exclude_ids, settings.RETRIEVAL_K
                )
                if recipe_id in recipes
            ]
            for slot in MEAL_SLOTS
        }
        if all(len(ids) >= min_candidates for ids in candidate_ids.values()):
            break
    else:
        raise ValueError("Kombinasi alergi dan preferensi terlalu ketat, resep yang cocok tidak cukup.")
    guideline_query = retriever.guideline_query(profile)
    guidelines = retriever.retrieve_guidelines(guideline_query)

    trace.retrieval_query = json.dumps({**queries, "pedoman": guideline_query}, ensure_ascii=False)
    trace.retrieved_recipes = [{"meal_type": slot, "recipe_ids": ids} for slot, ids in candidate_ids.items()]
    trace.llm_model = settings.LLM_MODEL
    trace.embedding_model = settings.EMBEDDING_MODEL

    messages = prompts.build_messages(
        profile=profile,
        target=target,
        duration_days=duration_days,
        candidates={slot: [recipes[recipe_id] for recipe_id in ids] for slot, ids in candidate_ids.items()},
        staples=staples,
        guidelines=guidelines,
    )
    trace.prompt = messages[-1][1]

    staple_ids = {slot: [recipe.recipe_id for recipe in items] for slot, items in staples.items()}
    staple_sets = {slot: set(ids) for slot, ids in staple_ids.items()}
    recipe_data = {recipe_id: recipe_from_orm(recipe) for recipe_id, recipe in recipes.items()}
    target_input = TargetNutritionInput(
        target_calories=target.target_calories,
        carbs_g=target.macros.carbs_g,
        protein_g=target.macros.protein_g,
        fat_g=target.macros.fat_g,
    )
    best = None
    for attempt in range(1, settings.MAX_GENERATION_ATTEMPTS + 1):
        trace.attempts = attempt
        picked = generator.generate_draft(messages, candidate_ids, staple_ids, duration_days)
        draft = {
            "days": [assign_servings(day, recipes, staple_sets, target) for day in picked["days"]],
            "note": picked.get("note") or "",
        }
        hard, soft = check_draft(
            draft,
            duration_days=duration_days,
            candidate_ids={slot: set(ids) for slot, ids in candidate_ids.items()},
            staple_ids=staple_sets,
            recipes=recipes,
            labels=labels,
        )
        validation = None
        if not hard:
            validation = validate_meal_plan(
                days=_validation_days(draft),
                recipes_by_id=recipe_data,
                target_nutrition=target_input,
                macro_tolerance_pct=settings.MACRO_TOLERANCE_PCT,
                repeat_exempt_ids=frozenset().union(*staple_sets.values()),
            )
            hard = list(validation.hard_violations)
            soft = (
                soft
                + validation.soft_violations
                + check_meal_distribution(draft, recipes, target.target_calories)
            )
        if best is None or (len(hard), len(soft)) < best[0]:
            best = ((len(hard), len(soft)), picked, draft, hard, soft, validation)
        if not hard and not soft:
            break
        messages = prompts.add_feedback(messages, picked, hard + soft)

    _, picked, draft, hard, soft, validation = best
    trace.llm_raw_output = json.dumps(picked, ensure_ascii=False)
    trace.selected_recipe_ids = [
        item["recipe_id"] for day in draft["days"] for slot in MEAL_SLOTS for item in day[slot]
    ]
    if hard:
        raise UnsafePlanError(
            "Gagal menyusun menu yang aman setelah beberapa percobaan, silakan coba lagi. "
            + "; ".join(hard[:3])
        )
    return _save_plan(db, user_id, profile, target, duration_days, draft, recipes, validation, soft)

def _save_plan(db, user_id, profile, target, duration_days, draft, recipes, validation, soft) -> MealPlanResponse:
    days: list[MealPlanDay] = []
    for day_number, (day, summary) in enumerate(zip(draft["days"], validation.daily_summaries), start=1):
        meals = []
        for slot in MEAL_SLOTS:
            for item in day[slot]:
                recipe = recipes[item["recipe_id"]]
                servings = float(item["servings"])
                meals.append(
                    PlannedMeal(
                        meal_type=slot,  # type: ignore[arg-type]
                        servings=servings,
                        recipe=_build_recipe_detail(recipe),
                        nutrition=NutritionValues(
                            calories_kcal=round(float(recipe.kalori_kkal or 0.0) * servings, 1),
                            protein_g=round(float(recipe.protein_g or 0.0) * servings, 1),
                            carbs_g=round(float(recipe.karbohidrat_g or 0.0) * servings, 1),
                            fat_g=round(float(recipe.lemak_g or 0.0) * servings, 1),
                        ),
                    )
                )
        days.append(
            MealPlanDay(
                day_number=day_number,
                meals=meals,
                totals=NutritionValues(
                    calories_kcal=summary.actual.calories,
                    protein_g=summary.actual.protein_g,
                    carbs_g=summary.actual.carbs_g,
                    fat_g=summary.actual.fat_g,
                ),
            )
        )

    # Peringatan validasi
    warnings = list(target.warnings) + soft + [w for w in validation.warnings if w not in soft]
    passed = not soft
    plan_id = f"MP_{uuid4().hex[:12]}"
    created_at = datetime.now(timezone.utc)
    note = draft.get("note") or ""

    db.add(
        MealPlan(
            plan_id=plan_id,
            user_id=user_id,
            source="rag",
            user_profile=profile.model_dump(),
            user_target=target.model_dump(),
            duration_days=duration_days,
            meals_per_day=MEALS_PER_DAY,
            days=[day.model_dump() for day in days],
            validation_status="valid" if passed else "adjusted",
            warnings=warnings,
            note=note,
            created_at=created_at,
        )
    )
    db.commit()

    return MealPlanResponse(
        plan_id=plan_id,
        source="rag",
        generated_at=created_at.isoformat(),
        nutrition_summary=_build_nutrition_summary(target),
        days=days,
        validation=ValidationSummary(passed=passed, warnings=warnings),
        note=note,
    )


def _build_nutrition_summary(user_target: NutritionResult) -> NutritionSummary:
    return NutritionSummary(
        calories_kcal=user_target.target_calories,
        protein_g=user_target.macros.protein_g,
        carbs_g=user_target.macros.carbs_g,
        fat_g=user_target.macros.fat_g,
        bmi=user_target.bmi,
        bmi_category=user_target.bmi_category,
        bmr_kcal=user_target.bmr,
        tdee_kcal=user_target.tdee,
        target_calories_kcal=user_target.target_calories,
    )


def get_latest_meal_plan(db: Session, user_id: str) -> MealPlanResponse | None:
    # Mengambil meal plan terbaru milik user
    record = (
        db.query(MealPlan)
        .filter(MealPlan.user_id == user_id)
        .order_by(MealPlan.created_at.desc(), MealPlan.plan_id.desc())
        .first()
    )
    if record is None:
        return None
    return get_meal_plan_by_id(db, record.plan_id, user_id)


def get_meal_plan_by_id(
    db: Session,
    plan_id: str,
    user_id: str,
) -> MealPlanResponse | None:
    # Mengambil meal plan tertentu milik user
    record = (
        db.query(MealPlan)
        .filter(MealPlan.plan_id == plan_id, MealPlan.user_id == user_id)
        .first()
    )
    if record is None:
        return None

    user_target = NutritionResult.model_validate(record.user_target)
    parsed_days = [MealPlanDay.model_validate(d) for d in record.days]

    return MealPlanResponse(
        plan_id=record.plan_id,
        source=record.source,
        generated_at=record.created_at.isoformat() if record.created_at else "",
        nutrition_summary=_build_nutrition_summary(user_target),
        days=parsed_days,
        validation=ValidationSummary(
            passed=record.validation_status == "valid",
            warnings=list(record.warnings or []),
        ),
        note=record.note or "",
    )
