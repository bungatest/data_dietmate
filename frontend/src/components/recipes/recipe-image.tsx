"use client";

import { useState } from "react";
import { Icon } from "@/components/ui/icon";
import { getRecipeImageSrc } from "@/lib/recipes/recipe-images";

interface RecipeImageProps {
  recipe: {
    id?: string;
    name: string;
    image_url?: string;
  };
  className?: string;
  iconSize?: number;
}

export function RecipeImage({
  recipe,
  className = "h-[76px] w-[76px] rounded-xl",
  iconSize = 27
}: RecipeImageProps) {
  const [failed, setFailed] = useState(false);
  const src = getRecipeImageSrc(recipe);

  if (!src || failed) {
    return (
      <div
        className={`flex shrink-0 items-center justify-center bg-dietmate-light text-dietmate-dark ${className}`}
      >
        <Icon name="utensils" size={iconSize} />
      </div>
    );
  }

  return (
    <div
      className={`shrink-0 overflow-hidden bg-dietmate-light ${className}`}
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={src}
        alt={recipe.name}
        loading="lazy"
        onError={() => setFailed(true)}
        className="h-full w-full object-cover"
      />
    </div>
  );
}
