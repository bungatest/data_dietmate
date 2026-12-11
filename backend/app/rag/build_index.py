import re
import time
from collections.abc import Iterator
from langchain_core.documents import Document
from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.models.recipe import LABEL_COLUMNS, Recipe
from app.rag.vector_store import (
    GUIDELINE_COLLECTION,
    RECIPE_COLLECTION,
    REPO_ROOT,
    chroma_path,
    open_collection,
)

# Pedoman Gizi
GUIDELINE_FILES = {
    "Pedoman Gizi Seimbang 2014": "doc/extracted_permenkes_gizi_seimbang_2014.md",
    "AKG 2019": "doc/akg_2019_bersih.md",
    "Landasan Teori Gizi": "doc/extracted_bab2_pedoman_gizi.md",
}
CHUNK_CHARS = 800
EMBED_BATCH = 90
EMBED_PAUSE_SECONDS = 60
SLOT_WORDS = {"cocok_sarapan": "sarapan", "cocok_siang": "makan siang", "cocok_malam": "makan malam"}
LIST_ITEM = re.compile(r"^(\d+|[a-zA-Z]|[IVX]+)[.)]\s")


def recipe_document(recipe: Recipe) -> Document:
    # Dokumen resep untuk ChromaDB. Metadata: kolom label + recipe_id + nama_masakan.
    missing = [column for column in LABEL_COLUMNS if getattr(recipe, column) is None]
    if missing:
        raise ValueError(
            f"Resep {recipe.recipe_id} belum berlabel ({', '.join(missing)}). "
            "Jalankan label_recipes lalu load_recipes."
        )
    traits = []
    if recipe.kalori_kkal and (recipe.protein_g or 0) * 4 / recipe.kalori_kkal >= 0.25:
        traits.append("tinggi protein")  # ≥25% energi dari protein
    if recipe.vegetarian:
        traits.append("vegetarian")
    if recipe.waktu_masak_menit is not None and recipe.waktu_masak_menit <= 20:
        traits.append("praktis dan cepat dibuat")
    slots = [word for column, word in SLOT_WORDS.items() if getattr(recipe, column)]
    text = (
        f"{recipe.nama_masakan}. {recipe.ringkasan or ''}\n"
        f"Kategori: {recipe.kategori or '-'}. Cocok untuk: {', '.join(slots) or '-'}.\n"
        f"Ciri: {', '.join(traits) or '-'}.\n"
        f"Bahan: {recipe.bahan_bahan or '-'}"
    )
    metadata = {
        "recipe_id": recipe.recipe_id,
        "nama_masakan": recipe.nama_masakan,
        **{column: bool(getattr(recipe, column)) for column in LABEL_COLUMNS},
    }
    return Document(page_content=text, metadata=metadata, id=recipe.recipe_id)


def _paragraphs(text: str) -> Iterator[tuple[str, str]]:
    # Menyambung baris terpotong di tengah paragraf, memisahkan paragraf, dan menandai heading.
    heading, current = "", []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        starts_new = (
            not line
            or line.startswith("#")
            or LIST_ITEM.match(line)
            or (current and current[-1].endswith((".", ":")))
        )
        if starts_new and current:
            yield heading, " ".join(current)
            current = []
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
        elif line and line != "---":
            current.append(line)
    if current:
        yield heading, " ".join(current)


def guideline_documents() -> list[Document]:
    # Chunk dokumen pedoman gizi untuk ChromaDB
    documents = []
    for source, relative_path in GUIDELINE_FILES.items():
        text = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
        chunk, chunk_heading = "", ""
        for heading, paragraph in _paragraphs(text):
            if chunk and (heading != chunk_heading or len(chunk) + len(paragraph) > CHUNK_CHARS):
                documents.append(_guideline_document(source, chunk_heading, chunk))
                chunk = ""
            chunk_heading = heading
            chunk = f"{chunk}\n{paragraph}".strip()
        if chunk:
            documents.append(_guideline_document(source, chunk_heading, chunk))
    return documents

def _guideline_document(source: str, heading: str, chunk: str) -> Document:
    return Document(
        page_content=f"{source} — {heading}\n{chunk}",
        metadata={"sumber": source, "judul_bagian": heading},
    )

def _add_in_batches(name: str, documents: list[Document]) -> None:
    store = open_collection(name)
    for start in range(0, len(documents), EMBED_BATCH):
        batch = documents[start : start + EMBED_BATCH]
        for attempt in range(3):
            try:
                store.add_documents(batch)
                break
            except Exception as exc:
                if attempt == 2:
                    raise
                print(f"  Gagal ({exc}); menunggu 60 detik lalu mencoba lagi...")
                time.sleep(60)
        print(f"  {name}: {start + len(batch)}/{len(documents)} dokumen, jeda {EMBED_PAUSE_SECONDS} detik...")
        time.sleep(EMBED_PAUSE_SECONDS)


def build_index(db: Session) -> tuple[int, int]:
    recipes = db.query(Recipe).filter(Recipe.jenis == "utama").order_by(Recipe.recipe_id).all()
    if not recipes:
        raise ValueError("Tidak ada resep berjenis 'utama'. Jalankan label_recipes lalu load_recipes.")
    recipe_documents = [recipe_document(recipe) for recipe in recipes]
    guideline_docs = guideline_documents()
    for name, documents in ((RECIPE_COLLECTION, recipe_documents), (GUIDELINE_COLLECTION, guideline_docs)):
        open_collection(name).delete_collection()
        _add_in_batches(name, documents)
    return len(recipe_documents), len(guideline_docs)

def main() -> None:
    with SessionLocal() as db:
        recipe_count, guideline_count = build_index(db)
    print(f"Selesai. resep: {recipe_count} dokumen, pedoman_gizi: {guideline_count} chunk → {chroma_path()}")

if __name__ == "__main__":
    main()
