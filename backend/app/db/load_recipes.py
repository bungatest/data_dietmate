import argparse
import csv
import math
from pathlib import Path
from typing import Mapping

from app.db.database import engine, init_db
from app.db.session import SessionLocal
from app.models.recipe import LABEL_COLUMNS, Recipe

DATASET_DIR = Path(__file__).resolve().parents[3] / "dataset"
ENRICHED_CSV_PATH = DATASET_DIR / "recipes_enriched.csv"
STAPLES_CSV_PATH = DATASET_DIR / "makanan_pokok.csv"
DEFAULT_CSV_PATHS = (ENRICHED_CSV_PATH, STAPLES_CSV_PATH)
REQUIRED_COLUMNS = {
    "recipe_id",
    "nama_masakan",
    "kategori",
    "jumlah_porsi",
    "basis_porsi",
    "kalori_kkal",
    "protein_g",
    "karbohidrat_g",
    "lemak_g",
    "bahan_bahan",
    "cara_memasak",
    "url",
}

def _cell(row: Mapping[str, str | None], column: str) -> str:
    return (row.get(column) or "").strip()

def _optional_text(row: Mapping[str, str | None], column: str) -> str | None:
    return _cell(row, column) or None

def _optional_float(row: Mapping[str, str | None], column: str, line_number: int) -> float | None:
    raw_value = _cell(row, column)
    if raw_value.lower() in {"", "nan", "none", "null"}:
        return None
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(
            f"CSV baris {line_number}: kolom '{column}' harus berupa angka."
        ) from exc
    if not math.isfinite(value):
        raise ValueError(f"CSV baris {line_number}: kolom '{column}' harus berupa angka finite.")
    return value

def _optional_bool(row: Mapping[str, str | None], column: str, line_number: int) -> bool | None:
    raw_value = _cell(row, column).lower()
    if raw_value == "":
        return None  # kolom label belum diisi (mis. cleaned_recipes.csv lama)
    if raw_value in {"true", "1"}:
        return True
    if raw_value in {"false", "0"}:
        return False
    raise ValueError(f"CSV baris {line_number}: kolom '{column}' harus true/false.")

def parse_recipe_row(row: Mapping[str, str | None], line_number: int) -> Recipe:
    recipe_id = _cell(row, "recipe_id")
    nama_masakan = _cell(row, "nama_masakan")
    if not recipe_id:
        raise ValueError(f"CSV baris {line_number}: 'recipe_id' wajib diisi.")
    if not nama_masakan:
        raise ValueError(f"CSV baris {line_number}: 'nama_masakan' wajib diisi.")

    raw_servings = _cell(row, "jumlah_porsi")
    try:
        jumlah_porsi = int(raw_servings) if raw_servings else 1
    except ValueError as exc:
        raise ValueError(
            f"CSV baris {line_number}: kolom 'jumlah_porsi' harus berupa bilangan bulat."
        ) from exc
    if jumlah_porsi <= 0:
        raise ValueError(f"CSV baris {line_number}: 'jumlah_porsi' harus lebih besar dari 0.")

    jenis = _optional_text(row, "jenis")
    if jenis not in {None, "utama", "pokok", "pelengkap"}:
        raise ValueError(f"CSV baris {line_number}: 'jenis' harus utama/pokok/pelengkap.")
    waktu_masak = _optional_float(row, "waktu_masak_menit", line_number)

    return Recipe(
        **{column: _optional_bool(row, column, line_number) for column in LABEL_COLUMNS},
        jenis=jenis,
        waktu_masak_menit=int(waktu_masak) if waktu_masak is not None else None,
        ringkasan=_optional_text(row, "ringkasan"),
        sumber_label=_optional_text(row, "sumber_label"),
        recipe_id=recipe_id,
        nama_masakan=nama_masakan,
        kategori=_optional_text(row, "kategori"),
        jumlah_porsi=jumlah_porsi,
        basis_porsi=_cell(row, "basis_porsi") or "1 porsi",
        kalori_kkal=_optional_float(row, "kalori_kkal", line_number),
        protein_g=_optional_float(row, "protein_g", line_number),
        karbohidrat_g=_optional_float(row, "karbohidrat_g", line_number),
        lemak_g=_optional_float(row, "lemak_g", line_number),
        bahan_bahan=_optional_text(row, "bahan_bahan"),
        cara_memasak=_optional_text(row, "cara_memasak"),
        url=_optional_text(row, "url"),
    )

def read_recipes_csv(csv_path: Path) -> list[Recipe]:
    recipes: list[Recipe] = []
    seen_recipe_ids: set[str] = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise ValueError(f"CSV tidak memiliki header: {csv_path}")

        headers = [header.strip() for header in reader.fieldnames]
        if len(headers) != len(set(headers)):
            raise ValueError("CSV memiliki nama kolom yang duplikat.")

        missing_columns = REQUIRED_COLUMNS.difference(headers)
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"Kolom berikut tidak ditemukan pada CSV: {missing}")
        reader.fieldnames = headers

        for line_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"CSV baris {line_number}: jumlah nilai tidak sesuai dengan header.")

            recipe = parse_recipe_row(row, line_number)
            if recipe.recipe_id in seen_recipe_ids:
                raise ValueError(
                    f"CSV baris {line_number}: recipe_id '{recipe.recipe_id}' muncul lebih dari sekali."
                )
            seen_recipe_ids.add(recipe.recipe_id)
            recipes.append(recipe)

    if not recipes:
        raise ValueError(f"CSV tidak berisi data resep: {csv_path}")
    return recipes

def load_recipes(*csv_paths: Path) -> int:
    recipes = [recipe for path in csv_paths for recipe in read_recipes_csv(path)]
    init_db()
    with SessionLocal.begin() as session:
        session.query(Recipe).all()
        for recipe in recipes:
            session.merge(recipe)
    return len(recipes)

def main() -> None:
    parser = argparse.ArgumentParser(description="Muat resep dari CSV ke tabel PostgreSQL recipes.")
    parser.add_argument(
        "--csv",
        type=Path,
        nargs="+",
        default=list(DEFAULT_CSV_PATHS),
        help="Lokasi CSV resep (default: dataset/recipes_enriched.csv dan dataset/makanan_pokok.csv).",
    )
    args = parser.parse_args()

    for path in args.csv:
        if not path.is_file():
            hint = " Jalankan dulu: python -m app.db.label_recipes" if path == ENRICHED_CSV_PATH else ""
            parser.error(f"File CSV tidak ditemukan: {path}.{hint}")

    print(f"Database tujuan: {engine.url.render_as_string(hide_password=True)}")
    count = load_recipes(*args.csv)
    print(f"Berhasil memuat atau memperbarui {count} resep dari {', '.join(map(str, args.csv))}.")

if __name__ == "__main__":
    main()
