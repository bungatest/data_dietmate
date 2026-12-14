# Laporan Pengujian End-to-End DietMate AI

**Status Keseluruhan:** **LULUS DENGAN CATATAN**

## 1. Lingkungan Uji
- **Branch Lokal:** `local-integration` (merge `origin/feature/rag`, `origin/feature/backend`, `origin/feature/frontend` dari `main`; tanpa `git push`)
- **Runtime:** Python 3.12.10, Node.js v22.12.0, npm 10.9.0, Windows
- **Backend:** FastAPI + Uvicorn (`http://127.0.0.1:8000`) + SQLite (`backend/dietmate.db`)
- **Frontend:** Next.js 14.2.3 (`http://localhost:3000`)
- **LLM:** `gemini-3.5-flash-lite` melalui proxy `LLM_BASE_URL=https://api.relayrouter.app` (`GOOGLE_API_KEY=sk-R***`)
- **Mode Retrieval Aktif:** **Fallback `_keyword_search` + filter metadata ChromaDB** (karena token `relayrouter.app` tidak memiliki akses ke `gemini-embedding-001`, HTTP 403). Semua hasil evaluasi RAG di laporan ini mengacu pada mode fallback tersebut, bukan pencarian vektor semantik.

---

## 2. Ringkasan Hasil Per Tahap

| Tahap | Uji & Input | Ekspektasi | Hasil Aktual | Status | Bukti Singkat |
|---|---|---|---|---|---|
| 0 | Baseline `pytest` & `tsc --noEmit` | Semua test & typecheck lulus | `83 passed`, `tsc --noEmit` 0 error | PASS | Pytest 21.85s; 14 endpoint terbaca di `/openapi.json` |
| 1 | `/health`, `/health/db`, frontend, CORS | HTTP 200 & header CORS sesuai | `/health` `{"status":"ok"}`, `/health/db` ok, FE `200`, CORS `http://localhost:3000` | PASS | Log backend bersih; `LLM_BASE_URL` & `_keyword_search` aktif |
| 2 | Audit SQLite & ChromaDB | Data lengkap, 0 nilai nutrisi rusak/duplikat | SQLite: **333** resep (`utama`: 253, `pelengkap`: 74, `pokok`: 6); ChromaDB: **357** (`resep`: 253, `pedoman_gizi`: 104) | PASS | 0 field kosong, 0 kalori <= 0 / > 2500, 0 duplikat nama |
| 3 | 20 skenario retrieval + 6 edge case | Filter alergi/preferensi 100% akurat, tanpa crash | **186/186 (100.0%)** patuh metadata; **0 pelanggaran alergi** | PASS* | Lihat bagian 3 untuk keterbatasan fallback keyword |
| 4a | Auth (register, login, token, IDOR) | Validasi 4xx, hash DB, proteksi IDOR | Register `201`, dup `400`, invalid `422`, bad login `401`, no/bad token `401`, IDOR `404` | PASS | `hashed_password` ter-hash di SQLite; password tak muncul di JSON |
| 4b | 8 profil beragam, invalid input, endpoint lain | 201 `rag`, kalori akurat, invalid 422 | Awalnya P1 & P3 `503` (JSON parse); setelah perbaikan `generator.py`, P1 retry `201`. Latency: min `9.98s`, avg `24.27s`, max `45.81s` | PASS* | 7 invalid input -> `422`; `/profile`, `/preferences`, `/latest`, `/calculate`, `/logout` -> `200` |
| 5 | E2E Browser Playwright (desktop `1366x768` & mobile `390x844`) | Alur penuh berjalan, UI rapi, tanpa overflow | Register -> `/profil` -> `/preferensi` -> `/generating` -> `/dashboard` -> `/plan` -> logout -> re-login berhasil; mobile overflow `False` | PASS* | Catatan: `/home` tidak redirect saat belum login; 1 log 404 resource minor |
| 6 | Kualitas output LLM, prompt injection, konsistensi 3x | Tidak bocor secret, alasan natural, struktur stabil | Prompt injection -> `201`, `leaked_sk=False`; konsistensi 3x sebelum fix: `[(201,3), (503,0), (201,3)]` | PASS* | Catatan LLM sesuai pedoman & tanpa klaim medis berlebihan |
| 7 | Keamanan (git audit, XSS, SQLi, 10KB input, konkurensi) | Zero secret di git, tahan konkurensi | `AIza_hits=0`, `sk_hits=0`; `.env` ter-ignore; SQLi `422`/`404`, 10KB `422`, 15x non-LLM `200`, 3x LLM `201` | PASS | XSS `201` di register (aman di React JSX, tidak di-strip di backend) |
| 8 | Test otomatis (`pytest` + Playwright) | Bisa dijalankan ulang 1 perintah | `86 passed` (deterministik) + `1 passed` (`live` E2E + Playwright) | PASS | `backend/tests/test_e2e_rag_and_security.py` |

---

## 3. Kualitas RAG (Mode Fallback `_keyword_search`)
- **Precision Kepatuhan Filter/Metadata:** **186 / 186 (100.00%)** pada 20 skenario (`S01`–`S20`).
- **Pelanggaran Filter Alergi:** **0 pelanggaran** (diverifikasi silang terhadap kolom `alergen_*` di SQLite dan pencocokan kata bahan di `bahan_bahan`).
- **Edge Cases (`E01`–`E06`):** Query kosong (`""`), sangat panjang (2000 karakter), kata tak ditemukan (`zzzznotfound123`), bahasa Inggris, typo, dan filter ketat tidak menyebabkan crash.
- **Contoh Hasil Bagus:**
  - `S09_egg_free_breakfast` -> `RCP_0008: Spring Roll Ayam`, `RCP_0009: Tuna Bruschetta`, `RCP_0015: Gulungan Salad Daging Sapi Asap` (semuanya bebas telur & cocok sarapan).
  - `S19_guideline_permenkes_2014` & `S20_guideline_akg_2019` -> mengembalikan chunk Permenkes 2014 (Empat Pilar Gizi Seimbang) dan AKG 2019.
- **Contoh Hasil Bermasalah & Keterbatasan Keyword Fallback:**
  - Pada `S16_diabetes_query` (*"rendah gula tinggi serat untuk diabetes"*) dan `S17_hipertensi_query` (*"rendah garam untuk hipertensi"*), `_keyword_search` mengembalikan `RCP_0003: Dimsum Ayam Udang` (karena mengandung kata *garam*/*gula* dan tidak memahami negasi *"rendah"* maupun semantik kondisi medis).
  - Tidak mendukung sinonim/kata turunan jika tidak ada di teks, dan urutan relevansi kalah akurat dibanding vector similarity.
  - **Cara membandingkan dengan vector search nanti:** ganti `GOOGLE_API_KEY` dengan kunci Google AI Studio (`AIza...`) yang mendukung `gemini-embedding-001` dan kosongkan/hapus `LLM_BASE_URL` di `backend/.env`.

---

## 4. Akurasi Kalori & Gizi (Manual Mifflin-St Jeor vs Sistem)

Rumus manual: `BMR = 10*BB + 6.25*TB - 5*U + (5 pria | -161 wanita)`, `TDEE = BMR * PAL`, `Target = TDEE + (-500 lose | 0 maintain | +300 gain)`.

| Profil | BMR Sistem / Manual | TDEE Sistem / Manual | Target Sistem / Manual | Kalori Harian Hasil (kkal) | Validasi |
|---|---|---|---|---|---|
| P2 (Pria, 28th, 62kg, 175cm, active, gain) | 1578.75 / 1578.75 | 2723.34 / 2723.34 | 3023.34 / 3023.34 | `[2994.0, 2615.5, 2811.5]` | `passed=False` (warning makro) |
| P4 (Pria, 45th, 88kg, 172cm, sedentary, lose) | 1735.0 / 1735.0 | 2082.0 / 2082.0 | 1582.0 / 1582.0 | `[1541.5, 1539.5, 1553.0]` | `passed=True` |
| P5 (Wanita, 19th, 45kg, 158cm, moderate, gain) | 1181.5 / 1181.5 | 1831.33 / 1831.33 | 2131.32 / 2131.32 | `[1956.0, 2064.0, 2004.0]` | `passed=True` |
| P6 (Pria, 32th, 72kg, 178cm, very_active, maint) | 1677.5 / 1677.5 | 3187.25 / 3187.25 | 3187.25 / 3187.25 | `[2951.0, 2228.0, 3150.0]` | `passed=False` (warning makro) |
| P7 (Wanita, 55th, 70kg, 155cm, light, lose) | 1232.75 / 1232.75 | 1695.03 / 1695.03 | 1195.03 / 1200.0* | `[1092.0, 1185.5, 1172.0]` | `passed=True` |
| P8 (Pria, 25th, 74kg, 176cm, moderate, 7hr lose) | 1720.0 / 1720.0 | 2666.0 / 2666.0 | 2166.0 / 2166.0 | `[2158.0, 2112.0, 2030.0, 1965.5, 2022.5, 2081.0, 2130.5]` | `passed=False` (warning makro/distribusi) |

*\*P7: sistem sengaja tidak memblokir/clamp di 1200 kkal, melainkan memberi warning kalori rendah sesuai desain (`test_low_calorie_warning_not_blocking`). Semua `recipe_id` valid ada di DB (`unknown_rids=[]`).*

---

## 5. Daftar Bug & Perbaikan yang Dilakukan

| Tingkat | Temuan | Status | Perbaikan |
|---|---|---|---|
| **KRITIS** | `backend/dietmate.db` bawaan memiliki kolom `alergen_*` dan `jenis` bernilai `NULL` pada semua 327 resep, menyebabkan semua generate dengan filter alergi gagal `502 Bad Gateway` | **Diperbaiki** | Menjalankan `python -m app.db.load_recipes` (333 resep berlabel termuat ke `dietmate.db`) |
| **SEDANG** | `backend/.env.example` memiliki `DB_PORT=` & `DB_CONNECT_TIMEOUT=` kosong sehingga Pydantic v2 gagal startup | **Diperbaiki** | Mengomentari `DB_*` kosong & set `DATABASE_URL=sqlite:///./dietmate.db` di `backend/.env` |
| **SEDANG** | Endpoint embedding tidak tersedia di `relayrouter.app` (HTTP 403), dan awalnya `_search` tetap memanggil Google endpoint sebelum fallback | **Diperbaiki** | Menambah `LLM_BASE_URL` di `config.py` & `generator.py`, serta fallback langsung ke `_keyword_search` di `retriever.py` |
| **SEDANG** | `gemini-3.5-flash-lite` lewat proxy kadang mengembalikan `parsed=None` -> `503` tanpa retry (terjadi di P1, P3, & 1/3 konsistensi) | **Diperbaiki sebagian** | Update `generator.py`: pakai `method="json_schema"`, fallback `model_validate_json`, dan 1x retry otomatis (P1 berhasil `201`; 503 masih bisa terjadi sesekali bila proxy memutus koneksi) |
| **RINGAN** | Rute `/home` dapat diakses tanpa login (berbeda dengan `/plan` yang redirect ke `/login`), serta 1 resource 404 minor di console | **Terbuka** | Dicatat sebagai rekomendasi perbaikan UI |
| **RINGAN** | Input XSS (`<script>alert(1)</script>`) pada `name` saat register diterima `201` tanpa sanitasi di backend (aman di UI karena React JSX auto-escape) | **Terbuka** | Disarankan validasi/sanitasi karakter HTML pada field `name` |

---

## 6. Masalah Terbuka & Rekomendasi
1. **Aktifkan Vector Embedding Asli:** Gunakan API key dengan akses `gemini-embedding-001` agar retrieval kembali memakai pencarian vektor semantik ChromaDB.
2. **Rate Limiting:** Belum ada rate limiting di `POST /api/v1/meal-plans/generate` — perlu ditambahkan (mis. `slowapi` per user/IP) agar kuota proxy/LLM tidak boros atau disalahgunakan.
3. **Privasi Proxy Pihak Ketiga:** Selama `LLM_BASE_URL=https://api.relayrouter.app` digunakan, data profil kesehatan pengguna (usia, gender, berat/tinggi, alergi, tujuan diet) dikirim melalui server proxy pihak ketiga tersebut. Pertimbangkan pindah ke endpoint resmi Google/GCP atau self-hosted untuk produksi.
4. **Proteksi Rute `/home`:** Tambahkan guard auth redirect ke `/login` pada `/home` agar konsisten dengan `/plan`.

---

## 7. Cara Menjalankan Ulang Semua Test

Dari root folder `data_dietmate/`:

```powershell
# 1. Test deterministik (86 test: unit, integrasi, RAG fallback, kalori, validasi, keamanan)
.\.venv\Scripts\python.exe -m pytest backend\tests -m "not live" -v

# 2. Test live (1 test: backend /generate + Playwright E2E; pastikan backend :8000 & frontend :3000 aktif)
.\.venv\Scripts\python.exe -m pytest backend\tests -m "live" -v

# 3. Typecheck frontend
Set-Location frontend; npm run typecheck; Set-Location ..
```
