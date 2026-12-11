# DietMate AI — Backend FastAPI

Backend layanan nutrisi dan validasi meal plan untuk **DietMate AI**.

## Fitur yang Sudah Tersedia

- `GET /health` — Health check status server.
- `POST /nutrition/calculate` — Menghitung BMI, BMR (Mifflin-St Jeor), TDEE (PAL), target kalori harian, serta target makronutrien dalam gram.
- `POST /nutrition/validate` — Memvalidasi meal plan dengan menghitung ulang nutrisi langsung dari database PostgreSQL (`recipes`), memeriksa hard constraint (`recipe_id`, porsi, dan alergen melalui pencocokan teks pada `bahan_bahan`), serta soft constraint (toleransi deviasi nutrisi `±10%` dan batas pengulangan resep maksimal `2` kali).
- `POST /api/v1/meal-plans/generate` — **Wajib login** (`Authorization: Bearer <token>`). Menyusun meal plan dengan pipeline RAG: retrieval kandidat resep & pedoman gizi dari ChromaDB (embedding Gemini), lalu Gemini memilih menu dalam bentuk JSON, dan backend memvalidasi ulang (alergi, porsi, nutrisi) dengan maksimal 3 percobaan. Lihat `RANCANGAN_SISTEM_RAG.md`.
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

### Database cloud: Neon (untuk deploy)

Backend tidak perlu diubah: cukup arahkan `DATABASE_URL` ke Neon.

1. Buat proyek di [neon.tech](https://neon.tech), pilih region **Singapore**
   (samakan dengan region hosting backend agar latensi kecil).
2. Di dashboard Neon, buka **Connect**, aktifkan **Connection pooling**, lalu salin
   connection string (`postgresql://...-pooler...neon.tech/...?sslmode=require`).
3. Isi tabel dan 327 resep **sekali** dari laptop. Variabel environment di shell
   mengalahkan isi `.env`, jadi `.env` lokal tidak perlu diubah:

   ```powershell
   $env:DATABASE_URL = "<connection string Neon>"
   python -m app.db.load_recipes
   Remove-Item Env:DATABASE_URL
   ```

   Script mencetak database tujuan (tanpa password) sebelum menulis; pastikan host-nya
   `neon.tech`. Tabel lain (`users`, `meal_plans`, dll.) dibuat otomatis oleh `init_db()`.
4. Di hosting backend, isi environment variable `DATABASE_URL` dengan connection string
   yang sama. Cek koneksi lewat `GET /health/db` (`/health` sengaja tidak menyentuh
   database agar health check rutin hosting tidak membuat Neon terus menyala).

Catatan: Neon "tidur" setelah beberapa menit tanpa aktivitas; request pertama setelahnya
sedikit lebih lambat (`DB_CONNECT_TIMEOUT`, default 10 detik). Koneksi yang diputus saat
tidur dibuka ulang otomatis (`pool_pre_ping`). Untuk evaluasi, data `generation_logs`
dapat di-export dari Neon (SQL Editor / `pg_dump`).

### Konfigurasi production (deploy)

Set `ENVIRONMENT=production` di environment server. Backend akan **menolak start**
bila konfigurasinya masih tidak aman:

| Variabel | Syarat di production |
|----------|----------------------|
| `SECRET_KEY` | Bukan nilai bawaan, minimal 32 karakter (`python -c "import secrets;print(secrets.token_hex(32))"`) |
| `DATABASE_URL` | Wajib diisi (koneksi database cloud) |
| `CORS_ORIGINS` | Domain frontend, tidak boleh `*`. Bisa dipisah koma: `https://dietmate.vercel.app,http://localhost:3000` |
| `CORS_ORIGIN_REGEX` | Opsional, mis. untuk preview Vercel: `https://dietmate-.*\.vercel\.app` |

Di development (`ENVIRONMENT=development`, default), origin `localhost`/`127.0.0.1`
port berapa pun otomatis diizinkan; di production hanya origin yang dicantumkan.

File database lokal (`*.db`, `*.sqlite3`) tidak boleh di-commit karena bisa berisi
akun pengguna; sudah diabaikan lewat `backend/.gitignore`.

### Menyiapkan data & indeks RAG

Isi `GOOGLE_API_KEY` di `backend/.env` (lihat `.env.example`), lalu jalankan dari folder `backend/`:

```powershell
python -m app.db.label_recipes
```

Skrip ini memberi label resep `dataset/cleaned_recipes.csv` dengan Gemini (waktu makan, alergen,
vegetarian, pedas, ringkasan) ke `dataset/recipes_enriched.csv`. Bila terputus (mis. kuota habis),
jalankan ulang: resep yang sudah berlabel dilewati. Cek manual sampel ID yang dicetak di akhir.

```powershell
python -m app.db.load_recipes
```

Memuat `recipes_enriched.csv` + `makanan_pokok.csv` ke tabel `recipes` (insert/update per `recipe_id`).

```powershell
python -m app.rag.build_index
```

Membuat embedding resep utama + pedoman gizi (`doc/`) ke folder `chroma_db/` di root repository.
Folder ini di-commit, jadi server deploy tidak perlu embedding ulang. Ulangi langkah ini setiap data
resep, pedoman, atau `EMBEDDING_MODEL` berubah; bila indeks kosong atau dibuat dengan model lain,
API mengembalikan HTTP 503 dengan pesan untuk menjalankan perintah ini.

Kode error `POST /api/v1/meal-plans/generate`: 422 (input tidak valid / resep yang cocok tidak cukup),
502 (menu dari Gemini tetap melanggar aturan setelah 3 percobaan), 503 (Gemini/ChromaDB tidak bisa dipakai).

### Menjalankan server

Jalankan server FastAPI dari folder `backend/`:

```powershell
python -m uvicorn app.main:app --reload
```

Akses dokumentasi interaktif di `http://localhost:8000/docs`.

---

## Menjalankan Pengujian (Pytest)

```powershell
Set-Location ..
python -m pytest backend\tests -v
```

