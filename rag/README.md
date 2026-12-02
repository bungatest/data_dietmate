# DietMate RAG

Modul retrieval untuk memilih resep DietMate dari dataset utama. Sumber data
adalah tabel PostgreSQL `recipes`, yang diisi dari
`dataset/cleaned_recipes.csv` menggunakan loader backend. RAG tidak lagi memakai
contoh resep hardcode.

## Integrasi aplikasi

- BGE-M3 membuat embedding resep dan menyimpannya secara persisten di koleksi
  ChromaDB `dietmate_recipes`.
- Retrieval dibatasi ke resep yang sudah lolos filter alergi dan preferensi
  backend. ID resep tetap diverifikasi terhadap daftar kandidat tersebut.
- Qwen 2.5 hanya mengurutkan ID resep yang diambil; backend yang menghitung
  porsi, nutrisi, melakukan validasi meal plan, dan menyusun response API.
- Endpoint tetap `POST /api/v1/meal-plans/generate` dengan bentuk response yang
  dipakai frontend. Frontend menampilkan label `AI · RAG` dan URL sumber resep
  jika tersedia.

## Menjalankan RAG dengan backend

Siapkan environment dan dependency dari root repository, lalu pindah ke
`backend/`:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements-rag.txt
cd backend
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Pastikan PostgreSQL aktif dan konfigurasi database di `backend/.env` benar.
Muat dataset bersih ke PostgreSQL:

```powershell
python -m app.db.load_recipes
```

Install dan jalankan Ollama, lalu unduh Qwen:

```powershell
ollama pull qwen2.5
```

Atur `RAG_ENABLED=true` di `backend/.env`. Model dan path default:

```env
RAG_EMBEDDING_MODEL=BAAI/bge-m3
RAG_LLM_MODEL=qwen2.5
RAG_OLLAMA_HOST=http://localhost:11434
RAG_CHROMA_PATH=chroma_db
RAG_RETRIEVAL_K=5
```

Jalankan API dari folder `backend/`:

```powershell
python -m uvicorn app.main:app --reload
```

Frontend Next.js memakai endpoint generate yang sama. Pastikan
`NEXT_PUBLIC_API_BASE_URL` mengarah ke backend dan
`NEXT_PUBLIC_USE_MOCK_API` tidak disetel ke `true`.

Pada request pertama, BGE-M3 diunduh bila belum ada di cache dan resep dari
PostgreSQL diindeks ke ChromaDB. Bila Ollama/model tidak tersedia atau output
LLM tidak valid, backend mengembalikan error alih-alih menyajikan hasil yang
seolah-olah dibuat RAG.

## Uji retrieval dan ranking

Dengan dependency RAG terpasang, Ollama berjalan, dan model sudah tersedia:

```powershell
python ..\rag\RAG.py
```

Perintah ini membaca `dataset/cleaned_recipes.csv`, mengambil kandidat resep,
dan menampilkan ranking ID dari Qwen. Command ini tidak memerlukan PostgreSQL;
endpoint aplikasi tetap menggunakan resep dari PostgreSQL.
