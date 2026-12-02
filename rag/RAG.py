import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.db.load_recipes import read_recipes_csv
from app.services.rag_service import rank_recipes_for_slots


def main() -> None:
    dataset_path = PROJECT_ROOT / "dataset" / "cleaned_recipes.csv"
    recipes = read_recipes_csv(dataset_path)
    meal_queries = {
        "breakfast": "Sarapan praktis seimbang dari resep dataset DietMate.",
        "lunch": "Makan siang bergizi dengan protein cukup dari resep dataset DietMate.",
        "dinner": "Makan malam bergizi dari resep dataset DietMate.",
    }
    excluded_categories = {"minuman", "saus dan bumbu", "makanan penutup", "makanan ringan"}
    meal_candidates = [
        recipe
        for recipe in recipes
        if (recipe.kategori or "").strip().lower() not in excluded_categories
        and (recipe.kalori_kkal or 0) > 0
    ]

    result = rank_recipes_for_slots(
        all_recipes=recipes,
        candidates_by_slot={slot: meal_candidates for slot in meal_queries},
        queries_by_slot=meal_queries,
    )
    recipes_by_id = {recipe.recipe_id: recipe for recipe in recipes}

    print(f"Dataset: {dataset_path} ({len(recipes)} resep)")
    for slot, recipe_ids in result.ranked_recipe_ids.items():
        print(f"\n{slot.title()}:")
        for recipe_id in recipe_ids:
            recipe = recipes_by_id[recipe_id]
            print(
                f"- [{recipe.recipe_id}] {recipe.nama_masakan} "
                f"({float(recipe.kalori_kkal or 0):g} kkal, "
                f"protein {float(recipe.protein_g or 0):g} g)"
            )
    print(f"\nModel LLM: {result.model}")
    print("Ranking hanya berisi recipe_id dari resep yang diambil dari dataset.")


if __name__ == "__main__":
    main()
