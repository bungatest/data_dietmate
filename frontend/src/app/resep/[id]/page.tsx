import { RecipeDetailScreen } from "@/components/recipes/recipe-detail-screen";

export default function RecipePage({
  params,
  searchParams
}: {
  params: { id: string };
  searchParams: { hari?: string };
}) {
  return <RecipeDetailScreen recipeId={params.id} dayNumber={Number(searchParams.hari) || undefined} />;
}
