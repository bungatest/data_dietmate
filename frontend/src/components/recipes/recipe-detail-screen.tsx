"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/ui/app-header";
import { Icon } from "@/components/ui/icon";
import { RecipeImage } from "@/components/recipes/recipe-image";
import { getMealPlan } from "@/lib/storage/session";
import type { PlannedMeal } from "@/types/dietmate";

export function RecipeDetailScreen({ recipeId, dayNumber }: { recipeId: string; dayNumber?: number }) {
  const router = useRouter();
  const [meal, setMeal] = useState<PlannedMeal | null>(null);

  useEffect(() => {
    const plan = getMealPlan();
    if (!plan) {
      router.replace("/dashboard");
      return;
    }
    // Porsi bisa berbeda per hari, jadi pakai hari yang diklik (?hari=N); tanpa itu, kemunculan pertama.
    const days = plan.days.filter((day) => dayNumber === undefined || day.day_number === dayNumber);
    for (const day of days) {
      const found = day.meals.find((item) => item.recipe.id === recipeId);
      if (found) {
        setMeal(found);
        return;
      }
    }
  }, [recipeId, dayNumber, router]);

  if (!meal) {
    return (
      <main className="min-h-dvh bg-white p-6">
        <p className="text-sm text-gray-500">Memuat detail resep...</p>
      </main>
    );
  }

  const { recipe, nutrition, servings } = meal;
  const sourceUrl = recipe.url && /^https?:\/\//i.test(recipe.url) ? recipe.url : null;

  return (
    <main className="min-h-dvh bg-[#F7F9F8]">
      <AppHeader title="Detail Resep" backHref="/dashboard" />
      <div className="space-y-5 px-5 pb-8 pt-5">
        <RecipeImage
          recipe={recipe}
          className="h-44 w-full rounded-[24px]"
          iconSize={58}
        />
        <section>
          <div className="mb-2 flex flex-wrap gap-2">
            {recipe.tags.map((tag) => (
              <span key={tag} className="rounded-full bg-[#DDF4E5] px-2.5 py-1 text-[9px] font-medium text-dietmate-dark">{tag}</span>
            ))}
          </div>
          <h1 className="text-xl font-bold text-dietmate-deep">{recipe.name}</h1>
          <p className="mt-2 text-xs leading-5 text-gray-500">{recipe.description}</p>
          <div className="mt-3 flex items-center gap-4 text-[10px] text-gray-500">
            <span className="flex items-center gap-1"><Icon name="clock" size={13} /> {recipe.prep_time_minutes} menit</span>
            <span className="flex items-center gap-1"><Icon name="utensils" size={13} /> Resep untuk {recipe.servings} porsi</span>
          </div>
        </section>

        <section className="rounded-2xl bg-white p-3 shadow-sm">
          <p className="mb-2 text-[10px] text-gray-500">
            Nilai gizi untuk <span className="font-bold text-dietmate-dark">{servings.toLocaleString("id-ID")} porsi</span> sesuai meal plan
            (1 porsi = {Math.round(nutrition.calories_kcal / servings)} kcal)
          </p>
          <div className="grid grid-cols-4 gap-2">
            <div><p className="text-[9px] text-gray-400">Kalori</p><p className="text-xs font-bold text-dietmate-dark">{nutrition.calories_kcal}</p><p className="text-[8px] text-gray-400">kcal</p></div>
            <div><p className="text-[9px] text-gray-400">Protein</p><p className="text-xs font-bold text-dietmate-dark">{nutrition.protein_g}</p><p className="text-[8px] text-gray-400">gram</p></div>
            <div><p className="text-[9px] text-gray-400">Karbo</p><p className="text-xs font-bold text-dietmate-dark">{nutrition.carbs_g}</p><p className="text-[8px] text-gray-400">gram</p></div>
            <div><p className="text-[9px] text-gray-400">Lemak</p><p className="text-xs font-bold text-dietmate-dark">{nutrition.fat_g}</p><p className="text-[8px] text-gray-400">gram</p></div>
          </div>
        </section>

        <section className="rounded-2xl bg-white p-4 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-gray-800">Bahan-bahan</h2>
          <ul className="space-y-2">
            {recipe.ingredients.map((ingredient) => (
              <li key={ingredient} className="flex items-start gap-2 text-xs text-gray-600">
                <Icon name="check" size={14} className="mt-0.5 shrink-0 text-dietmate-accent" />
                {ingredient}
              </li>
            ))}
          </ul>
        </section>

        <section className="rounded-2xl bg-white p-4 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-gray-800">Cara Memasak</h2>
          <ol className="space-y-3">
            {recipe.instructions.map((instruction, index) => (
              <li key={instruction} className="flex gap-3 text-xs leading-5 text-gray-600">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-dietmate-light text-[10px] font-bold text-dietmate-dark">{index + 1}</span>
                {instruction}
              </li>
            ))}
          </ol>
        </section>

        {sourceUrl && (
          <a
            href={sourceUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="block text-center text-xs font-semibold text-dietmate-dark underline"
          >
            Lihat sumber resep
          </a>
        )}

        <Link href="/dashboard" className="block rounded-2xl bg-dietmate-dark py-3 text-center text-xs font-semibold text-white">
          Kembali ke Meal Plan
        </Link>
      </div>
    </main>
  );
}
