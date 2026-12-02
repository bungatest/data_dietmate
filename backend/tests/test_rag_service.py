import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from app.services.rag_service import (
    MEAL_SLOTS,
    RagServiceError,
    _recipe_document,
    rank_recipes_for_slots,
)


def test_recipe_document_uses_cleaned_dataset_fields():
    recipe = {
        "recipe_id": "RCP_0042",
        "nama_masakan": "Tumis Tempe",
        "kategori": "Hidangan Utama",
        "jumlah_porsi": 2,
        "basis_porsi": "1 porsi",
        "kalori_kkal": 240,
        "protein_g": 18,
        "karbohidrat_g": 20,
        "lemak_g": 9,
        "bahan_bahan": "- 100 g tempe - 1 sdm minyak",
        "cara_memasak": "1. Potong tempe. 2. Tumis hingga matang.",
        "url": "https://example.test/tumis-tempe",
    }

    document, metadata = _recipe_document(recipe)

    assert "Recipe ID: RCP_0042" in document
    assert "Tumis Tempe" in document
    assert "protein 18 g" in document
    assert "Bahan-bahan: - 100 g tempe - 1 sdm minyak" in document
    assert metadata["recipe_id"] == "RCP_0042"
    assert metadata["url"] == "https://example.test/tumis-tempe"


@pytest.mark.parametrize("include_unknown_id", [False, True])
def test_rag_ranking_is_limited_to_retrieved_candidate_ids(monkeypatch, include_unknown_id):
    class FakeCollection:
        def query(self, **kwargs):
            candidate_ids = kwargs["where"]["recipe_id"]["$in"]
            return {
                "ids": [candidate_ids],
                "documents": [[f"Resep {recipe_id}" for recipe_id in candidate_ids]],
                "metadatas": [[{"recipe_id": recipe_id} for recipe_id in candidate_ids]],
                "distances": [[0.1] * len(candidate_ids)],
            }

    class FakeEmbeddingModel:
        def encode(self, _query, **_kwargs):
            return SimpleNamespace(tolist=lambda: [0.1, 0.2])

    class FakeOllama:
        def chat(self, **kwargs):
            assert kwargs["format"]["additionalProperties"] is False
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps(model_output))
            )

    model_output = {
        "breakfast": ["RCP_0002", "RCP_0001"],
        "lunch": ["RCP_0003", "RCP_0002"],
        "dinner": ["RCP_0003", "RCP_0001"],
    }
    if include_unknown_id:
        model_output["breakfast"][0] = "RCP_UNKNOWN"

    fake_ollama_module = ModuleType("ollama")
    fake_ollama_module.ResponseError = type("ResponseError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "ollama", fake_ollama_module)
    monkeypatch.setattr("app.services.rag_service._sync_recipe_index", lambda *_args: None)
    monkeypatch.setattr(
        "app.services.rag_service._get_runtime",
        lambda: SimpleNamespace(
            collection=FakeCollection(),
            embedding_model=FakeEmbeddingModel(),
            ollama_client=FakeOllama(),
        ),
    )
    recipes = [
        {"recipe_id": recipe_id, "nama_masakan": recipe_id}
        for recipe_id in ("RCP_0001", "RCP_0002", "RCP_0003")
    ]
    candidates = {
        "breakfast": recipes[:2],
        "lunch": recipes[1:],
        "dinner": [recipes[0], recipes[2]],
    }
    queries = {slot: f"menu {slot}" for slot in MEAL_SLOTS}

    if include_unknown_id:
        with pytest.raises(RagServiceError, match="tidak lengkap atau tidak valid"):
            rank_recipes_for_slots(
                all_recipes=recipes,
                candidates_by_slot=candidates,
                queries_by_slot=queries,
            )
    else:
        result = rank_recipes_for_slots(
            all_recipes=recipes,
            candidates_by_slot=candidates,
            queries_by_slot=queries,
        )
        assert result.ranked_recipe_ids == model_output
        assert result.model
