# DietMate AI — Backend FastAPI

Backend layanan nutrisi dan validasi meal plan untuk **DietMate AI**.

## Fitur yang Sudah Tersedia

- `GET /health` — Health check status server.
- `POST /nutrition/calculate` — Menghitung BMI, BMR (Mifflin-St Jeor), TDEE (PAL), target kalori harian, serta target makronutrien dalam gram.
- `POST /nutrition/validate` — Memvalidasi meal plan dengan menghitung ulang nutrisi langsung dari database PostgreSQL (`recipes`), memeriksa hard constraint (`recipe_id`, porsi, dan alergen melalui pencocokan teks pada `bahan_bahan`), serta soft constraint (toleransi deviasi nutrisi `±10%` dan batas pengulangan resep maksimal `2` kali).
- `POST /api/v1/meal-plans/generate` — Menyusun meal plan dari tabel `recipes`, menerapkan filter alergi, menghitung nutrisi dan validasi; mendukung generator database default atau pemeringkatan RAG+Qwen opsional.
- `GET /mealplan/{id}` — Mengambil hasil meal plan tersimpan dari tabel `meal_plans`.

---

## Catatan Konfigurasi Standar Gizi

1. **Standar BMI (Default: Kemenkes RI)**
   - Nilai `BMI_STANDARD` pada `.env` secara default disetel ke `kemenkes` (`Sangat Kurus < 17.0`, `Kurus 17.0–18.4`, `Normal 18.5–25.0`, `Gemuk 25.1–27.0`, `Obesitas > 27.0`).
   - Jika ingin beralih ke standar WHO global (`Underweight`, `Normal`, `Overweight`, `Obese`), cukup ubah `BMI_STANDARD=who` di `.env` (atau ubah definisi ambang batas pada `BMI_STANDARDS` di `app/services/bmi_service.py`).
2. **Distribusi Makronutrien**
   - Default rasio energi: **50% Karbohidrat**, **20% Protein**, **30% Lemak** (berada dalam rentang Pedoman Gizi Seimbang: Karbohidrat 45–65%, Protein 10–20%, Lemak 20–35%, total wajib 100%).
3. **Batas Pengulangan Resep**
   - Default `MAX_RECIPE_REPEATS=2` (maksimal 2 kali per bulan / periode rencana makan).

---

## Setup & Menjalankan Server

Jalankan perintah berikut dari root repository untuk menyiapkan virtual
environment bersama:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
Set-Location backend
```

Salin `.env.example` menjadi `.env` (jika belum ada) dan sesuaikan kredensial
PostgreSQL (`dietmate_db`):

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

```env
DATABASE_URL=postgresql://postgres:password@localhost:5432/dietmate_db
```

Pastikan service PostgreSQL berjalan. Tabel database dibuat otomatis saat
FastAPI pertama kali dijalankan (`init_db()`), atau dapat dibuat dengan perintah
loader resep di bawah.

### Memuat data resep

Loader membaca `dataset/cleaned_recipes.csv` dari root project, membuat tabel yang belum ada, lalu memasukkan atau memperbarui resep berdasarkan `recipe_id`. Jalankan dari folder `backend/`:

```powershell
python -m app.db.load_recipes
```

Untuk memakai CSV di lokasi lain, berikan path secara eksplisit:

```powershell
python -m app.db.load_recipes --csv "D:\path\ke\cleaned_recipes.csv"
```

Jalankan server FastAPI dari folder `backend/`:

```powershell
python -m uvicorn app.main:app --reload
```

Akses dokumentasi interaktif di `http://localhost:8000/docs`.

### Mengaktifkan RAG (BGE-M3 + Qwen 2.5)

Mode default tetap `stub` agar backend dapat berjalan tanpa Ollama atau model
embedding. Untuk mengaktifkan RAG:

1. Install dependency model dari folder `backend/`:
   ```powershell
   python -m pip install -r requirements-rag.txt
   ```
2. Pastikan resep dari `dataset/cleaned_recipes.csv` sudah dimuat ke PostgreSQL
   dan Ollama berjalan dengan model tersedia:
   ```powershell
   ollama pull qwen2.5
   ```
3. Aktifkan konfigurasi berikut di `backend/.env`:
   ```env
   RAG_ENABLED=true
   RAG_EMBEDDING_MODEL=BAAI/bge-m3
   RAG_LLM_MODEL=qwen2.5
   RAG_OLLAMA_HOST=http://localhost:11434
   RAG_CHROMA_PATH=chroma_db
   ```
4. Restart FastAPI dan buat meal plan melalui frontend atau
   `POST /api/v1/meal-plans/generate`.

RAG memakai BGE-M3 dan ChromaDB untuk retrieval, kemudian Qwen hanya mengurutkan
ID resep dari hasil retrieval. Backend tetap menjadi sumber kebenaran untuk
resep, alergi, porsi, nutrisi, dan validasi. Koleksi ChromaDB disinkronkan dari
tabel `recipes` secara lazy saat request RAG pertama. Jika Ollama atau model
tidak tersedia, API mengembalikan HTTP 503; tidak ada fallback diam-diam.

Dependency model juga dapat dipakai untuk uji retrieval standalone melalui
`python ..\rag\RAG.py` dari folder `backend/`; command tersebut membaca CSV
bersih tanpa PostgreSQL.

---

## Menjalankan Pengujian (Pytest)

```powershell
Set-Location ..
python -m pytest backend\tests -v
```

