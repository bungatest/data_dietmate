# Menjalankan DietMate AI Secara Lokal

Panduan ini menjelaskan cara menyiapkan dan menjalankan **DietMate AI** (Frontend Next.js + Backend FastAPI + Pipeline RAG ChromaDB & Gemini) secara lokal dari branch `local-integration`.

---

## 1. Prasyarat

- **Python**: 3.12+ (diverifikasi dengan Python 3.12.10)
- **Node.js**: 18+ / 20+ (diverifikasi dengan Node v22.12.0 & npm 10.9.0)
- **Git**
- **API Key**:
  - Google AI Studio API Key (`AIza...`) untuk `GOOGLE_API_KEY` (mendukung LLM Gemini & `gemini-embedding-001`), **atau**
  - Proxy/Relay API Key (`sk-...`) beserta `LLM_BASE_URL` (mis. `https://api.relayrouter.app`). Jika endpoint embedding tidak tersedia pada proxy, backend otomatis memakai *fallback* pencarian lokal pada indeks `chroma_db/`.

---

## 2. Setup Environment (Sekali Saja)

Dari root repository (`data_dietmate/`):

### Backend & RAG (Python)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

### Frontend (Next.js)
```powershell
Set-Location frontend
npm install
Set-Location ..
```

---

## 3. Konfigurasi Environment Variable

### `backend/.env`
Salin dari `backend/.env.example` dan sesuaikan:

```env
# Gunakan SQLite bawaan (backend/dietmate.db sudah berisi 327 resep)
DATABASE_URL=sqlite:///./dietmate.db

ENVIRONMENT=development
HOST=0.0.0.0
PORT=8000
DEBUG=true

# CORS untuk frontend lokal
CORS_ORIGINS=["http://localhost:3000","http://127.0.0.1:3000"]

# Standar & parameter nutrisi
BMI_STANDARD=kemenkes
NUTRITION_TOLERANCE_PCT=10
MAX_RECIPE_REPEATS=2
MACRO_TOLERANCE_PCT=20

# LLM & Embedding
GOOGLE_API_KEY=<isi_api_key_anda>
LLM_MODEL=gemini-3.5-flash-lite
# Opsional: isi jika memakai proxy/relay selain endpoint resmi Google
LLM_BASE_URL=https://api.relayrouter.app
LLM_TIMEOUT_SECONDS=120

EMBEDDING_MODEL=gemini-embedding-001
CHROMA_PATH=chroma_db
RETRIEVAL_K=20
MAX_GENERATION_ATTEMPTS=3
```

> **Catatan:** Jika memakai PostgreSQL lokal atau Neon, ganti `DATABASE_URL` ke connection string PostgreSQL dan jalankan `python -m app.db.load_recipes` dari folder `backend/`.

### `frontend/.env.local`
Salin dari `frontend/.env.example`:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
```

---

## 4. Data & Indeks RAG

- **Database resep**: `backend/dietmate.db` sudah tersedia (327 resep).
- **ChromaDB**: folder `chroma_db/` di root repository sudah berisi koleksi `resep` dan `pedoman_gizi` (357 embeddings dengan `gemini-embedding-001`).
- Jika suatu saat perlu membangun ulang indeks ChromaDB (membutuhkan `GOOGLE_API_KEY` resmi dengan akses `gemini-embedding-001`):
  ```powershell
  Set-Location backend
  ..\.venv\Scripts\python.exe -m app.rag.build_index
  ```

---

## 5. Menjalankan Aplikasi (2 Terminal Terpisah)

### Terminal 1 — Backend (FastAPI)
```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Terminal 2 — Frontend (Next.js)
```powershell
Set-Location frontend
npm run dev
```

---

## 6. URL Penting

- **Aplikasi Frontend**: http://localhost:3000
- **Backend API**: http://127.0.0.1:8000
- **Swagger / OpenAPI Docs**: http://127.0.0.1:8000/docs
- **Health Check**: http://127.0.0.1:8000/health

---

## 7. Pengujian

```powershell
# Unit & integration test backend (83 test)
.\.venv\Scripts\python.exe -m pytest backend\tests -v

# Typecheck frontend
Set-Location frontend
npm run typecheck
```
