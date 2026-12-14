import csv
import random
from typing import Literal

from pydantic import BaseModel, Field

from app.db.load_recipes import DATASET_DIR, ENRICHED_CSV_PATH
from app.models.recipe import LABEL_COLUMNS
from app.rag.generator import get_chat_model

SOURCE_CSV_PATH = DATASET_DIR / "cleaned_recipes.csv"
BATCH_SIZE = 10
LABEL_FIELDS = ("jenis", *LABEL_COLUMNS, "waktu_masak_menit", "ringkasan", "sumber_label")

INSTRUCTIONS = """Kamu memberi label data resep untuk aplikasi diet DietMate.
Isi label setiap resep berdasarkan nama, kategori, kalori, bahan, dan cara memasak.

- jenis: "utama" bila bisa menjadi menu utama satu waktu makan (lauk, hidangan utama, sup, salad
  mengenyangkan, menu sarapan). "pelengkap" untuk minuman, saus/sambal/bumbu, makanan penutup manis,
  camilan, atau resep di bawah 100 kkal per porsi.
- cocok_sarapan / cocok_siang / cocok_malam: pantas disajikan pada waktu makan itu. Pelengkap: semuanya false.
- alergen_kacang: kacang tanah atau kacang pohon (almond, mete, kenari, hazelnut, pistachio, selai kacang).
  BUKAN kacang panjang, buncis, kacang hijau, kacang merah, atau kedelai.
- alergen_kerang_udang: udang, ebi, kepiting, lobster, kerang, tiram (termasuk saus tiram), cumi, sotong.
  Ikan tidak termasuk.
- alergen_susu: susu, keju, mentega, yogurt, krim, whey, susu kental manis.
- alergen_gluten: gandum, terigu, roti, mie, pasta, tepung roti, oat/havermut, kecap asin atau saus yang
  mengandung gandum.
- alergen_telur: telur dalam bentuk apa pun (termasuk "egg", putih/kuning telur, mayones).
- vegetarian: true hanya bila tanpa daging, ayam, ikan, seafood, bakso, sosis, atau kaldu/bumbu kaldu hewani.
  Telur dan susu boleh.
- pedas: true bila memakai cabai, rawit, sambal, bubuk cabai, atau saus pedas.
- waktu_masak_menit: perkiraan total waktu persiapan dan memasak.
- ringkasan: 1-2 kalimat bahasa Indonesia tentang rasa, cara masak, dan bahan utama. Tanpa angka dan
  tanpa kata "tidak"/"tanpa".

Bila ragu tentang alergen, pilih true (lebih aman). Kembalikan label untuk SEMUA recipe_id yang diberikan."""

class RecipeLabel(BaseModel):
    recipe_id: str
    jenis: Literal["utama", "pelengkap"]
    cocok_sarapan: bool
    cocok_siang: bool
    cocok_malam: bool
    alergen_kacang: bool
    alergen_kerang_udang: bool
    alergen_susu: bool
    alergen_gluten: bool
    alergen_telur: bool
    vegetarian: bool
    pedas: bool
    waktu_masak_menit: int = Field(ge=1)
    ringkasan: str

class LabelBatch(BaseModel):
    labels: list[RecipeLabel]

def _recipe_block(row: dict[str, str]) -> str:
    return (
        f"[{row['recipe_id']}] {row['nama_masakan']} | kategori: {row['kategori']} | "
        f"{row['kalori_kkal']} kkal per porsi\nBahan: {row['bahan_bahan']}\nCara: {row['cara_memasak']}"
    )

def _read_csv(path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))

def label_missing_recipes() -> None:
    rows = _read_csv(SOURCE_CSV_PATH)
    done = {row["recipe_id"] for row in _read_csv(ENRICHED_CSV_PATH)} if ENRICHED_CSV_PATH.exists() else set()
    todo = [row for row in rows if row["recipe_id"] not in done]
    print(f"{len(done)} resep sudah berlabel, {len(todo)} resep akan dilabeli.")

    import json

    model = get_chat_model().with_structured_output(LabelBatch, include_raw=True, method="json_schema")
    is_new_file = not ENRICHED_CSV_PATH.exists()
    with ENRICHED_CSV_PATH.open("a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=[*rows[0].keys(), *LABEL_FIELDS])
        if is_new_file:
            writer.writeheader()
        for start in range(0, len(todo), BATCH_SIZE):
            batch = todo[start : start + BATCH_SIZE]
            resp = model.invoke(
                [("system", INSTRUCTIONS), ("human", "\n\n".join(map(_recipe_block, batch)))]
            )
            parsed = resp.get("parsed")
            if parsed is None:
                raw_text = getattr(resp.get("raw"), "content", "")
                obj = json.loads(raw_text)
                parsed = LabelBatch(labels=obj) if isinstance(obj, list) else LabelBatch.model_validate(obj)
            labels = {label.recipe_id: label for label in parsed.labels}
            for row in batch:
                label = labels.get(row["recipe_id"])
                if label is None:
                    print(f"  {row['recipe_id']} tidak dikembalikan Gemini; jalankan ulang skrip ini.")
                    continue
                writer.writerow({**row, **label.model_dump(exclude={"recipe_id"}), "sumber_label": "ai"})
            file.flush()  # progres tersimpan per batch
            print(f"  {min(start + BATCH_SIZE, len(todo))}/{len(todo)} selesai")

def report() -> None:
    """Ringkasan jumlah resep per waktu makan (target ≥40, vegetarian ≥20) dan sampel cek manual."""
    rows = [row for row in _read_csv(ENRICHED_CSV_PATH) if row["jenis"] == "utama"]
    for column in ("cocok_sarapan", "cocok_siang", "cocok_malam"):
        total = sum(row[column] == "True" for row in rows)
        vegetarian = sum(row[column] == "True" and row["vegetarian"] == "True" for row in rows)
        print(f"{column}: {total} resep utama ({vegetarian} vegetarian)")
    sample = sorted(random.Random(42).sample([row["recipe_id"] for row in rows], k=min(33, len(rows))))
    print("Cek manual label resep berikut, lalu ubah sumber_label menjadi 'manual':")
    print(", ".join(sample))

if __name__ == "__main__":
    label_missing_recipes()
    report()
