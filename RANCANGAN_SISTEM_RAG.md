# Rancangan Sistem RAG — DietMate AI

> **Versi:** 2.2 · **Tanggal:** 11 Desember 2026
>
> **Status kode:** P1–P5 sudah ditulis (lihat [bagian 15](#15-rencana-kerja-tim)); pelabelan dan indexing sudah dijalankan (253 resep utama, 104 potongan pedoman). Yang belum: cek manual label, deployment (P6), dan evaluasi (P7).
>
> **Perubahan 2.2:** porsi dihitung backend, bukan Gemini ([aturan 1](#aturan-1--llm-tidak-pernah-menghitung-angka), [11.2b](#112b-backend-menghitung-porsi)); makanan pokok ditawarkan per waktu makan ([9.3](#93-makanan-pokok)); kalori tiap waktu makan diberi rentang: sarapan & makan malam 20–30%, makan siang 40–50% ([16](#16-hal-yang-masih-perlu-disepakati)).
>
> Dokumen ini **meluruskan dan melengkapi** [PRD.md](PRD.md). Kalau ada yang bertentangan, yang dipakai adalah dokumen ini.
> Bagian yang masih perlu diputuskan bersama dikumpulkan di [bagian 16](#16-hal-yang-masih-perlu-disepakati).

---

## Daftar Isi

1. [Ringkasan singkat](#1-ringkasan-singkat)
2. [Keputusan yang sudah diambil](#2-keputusan-yang-sudah-diambil)
3. [Istilah penting](#3-istilah-penting)
4. [Pembagian peran dan 3 aturan utama](#4-pembagian-peran-dan-3-aturan-utama)
5. [Alur sistem dari awal sampai akhir](#5-alur-sistem-dari-awal-sampai-akhir)
6. [Data resep](#6-data-resep)
7. [Data pedoman gizi](#7-data-pedoman-gizi)
8. [Indexing: membangun ChromaDB](#8-indexing-membangun-chromadb)
9. [R — Retrieval](#9-r--retrieval)
10. [A — Augmentation](#10-a--augmentation)
11. [G — Generation dan validasi](#11-g--generation-dan-validasi)
12. [Penyimpanan dan evaluasi](#12-penyimpanan-dan-evaluasi)
13. [Perubahan kode](#13-perubahan-kode)
14. [Deployment](#14-deployment)
15. [Rencana kerja tim](#15-rencana-kerja-tim)
16. [Hal yang masih perlu disepakati](#16-hal-yang-masih-perlu-disepakati)
17. [Jika nanti harus pindah ke BGE-M3](#17-jika-nanti-harus-pindah-ke-bge-m3)

**Bagian yang wajib dibaca per peran:**

| Peran | Bagian |
|---|---|
| Semua anggota | 1–5, 15, 16 |
| Data | 6, 7, 8 |
| Backend / AI | 8–13 |
| Frontend | 5, 13.3 |
| Deployment | 14 |

---

## 1. Ringkasan singkat

DietMate AI menyusun **meal plan diet 1–7 hari** (sarapan, makan siang, makan malam) yang sesuai dengan tubuh, tujuan, alergi dan selera pengguna.

Inti sistemnya adalah **RAG**, yang terdiri dari tiga bagian:

| Bagian | Artinya di DietMate | Contoh singkat |
|---|---|---|
| **R — Retrieval** | Mencari resep dan potongan pedoman gizi yang cocok dari **ChromaDB** | Ambil 20 resep makan siang yang tinggi protein dan bebas udang |
| **A — Augmentation** | Menggabungkan data pengguna, resep hasil pencarian, pedoman gizi dan perintah menjadi **satu prompt** | "Kamu ahli gizi… target 2.250 kkal… ini kandidat resepnya… susun 7 hari dalam JSON" |
| **G — Generation** | **Gemini** menyusun menu dalam bentuk JSON, lalu backend **memeriksa** hasilnya | Hari 1: Telur Dadar Sayur + Roti Gandum, … |

Backend (Python) bertugas sebagai **kalkulator dan satpam**: menghitung semua angka dan memastikan menu aman sebelum ditampilkan.

### Apa yang berubah dibanding kode sekarang

| Aspek | Sekarang | Rancangan ini |
|---|---|---|
| Peran LLM | Qwen hanya **mengurutkan 5 ID** resep | Gemini **menyusun menu** seluruh hari |
| Stub (penyusun menu bergiliran) | Aktif secara default | **Dihapus** |
| Model embedding | BGE-M3, berjalan di server sendiri | `gemini-embedding-001` lewat API |
| Model LLM | Qwen 2.5 lewat Ollama | `gemini-3.5-flash-lite` lewat API |
| Indexing | Dua jalur berbeda (notebook dan backend), nama koleksi berbeda | **Satu skrip**, dua koleksi: `resep` dan `pedoman_gizi` |
| Pedoman gizi | Tidak dipakai | Dipakai sebagai konteks prompt |
| Cek alergi | Mencari kata di teks bahan | **Kolom label alergen** + filter |
| Jumlah kandidat | 5 per waktu makan | 20 per waktu makan |
| Resep berulang antar meal plan | Tidak dicek | Resep dari **2 meal plan terakhir** tidak dipakai |
| Hasil tidak lolos validasi | Hanya diberi peringatan | Dikirim balik ke Gemini untuk **diperbaiki** (maksimal 2 kali) |

---

## 2. Keputusan yang sudah diambil

| Topik | Keputusan | Alasan |
|---|---|---|
| Inti sistem | RAG dengan bagian R, A, G yang jelas | Tujuan utama proyek |
| Orkestrator | **LangChain** | Sesuai rencana awal; menghubungkan embedding, ChromaDB dan Gemini |
| LLM | **`gemini-3.5-flash-lite`** | Murah, cepat, bisa dipanggil dari server gratis |
| Embedding | **`gemini-embedding-001`** | BGE-M3 butuh RAM >2 GB, sedangkan server gratis Render hanya 512 MB |
| Vector database | **ChromaDB**, 2 koleksi: `resep` dan `pedoman_gizi` | Sesuai rencana awal |
| Database relasional | **PostgreSQL** di Neon | Sudah berjalan |
| Stub | **Dihapus** | Hanya pengisi sementara saat tim bekerja terpisah |
| Ollama / Qwen / BGE-M3 lokal | **Dihapus** | Diganti Gemini |
| Deployment | Frontend **Vercel**, backend **Render**, database **Neon**, ChromaDB **ikut di dalam backend** | Semua gratis |
| Durasi meal plan | 1–7 hari (default 7) | Sesuai pilihan di form preferensi frontend |

---

## 3. Istilah penting

| Istilah | Penjelasan sederhana | Contoh |
|---|---|---|
| **Embedding** | Mengubah teks menjadi deretan angka yang mewakili **maknanya**. Teks yang maknanya mirip menghasilkan angka yang berdekatan. | "sup ayam hangat" dan "soto ayam berkuah" letaknya berdekatan |
| **Vektor** | Deretan angka hasil embedding | Gemini menghasilkan 3.072 angka per teks |
| **Vector database (ChromaDB)** | "Lemari" yang menyimpan vektor beserta teks dan labelnya, dan bisa mencari yang paling mirip | — |
| **Koleksi** | "Laci" di dalam lemari | `resep`, `pedoman_gizi` |
| **Dokumen** | Satu isi laci | Satu resep, atau satu potongan pedoman gizi |
| **Chunk** | Potongan dari dokumen yang panjang | Satu sub-bab Pedoman Gizi Seimbang |
| **Metadata** | Label yang ditempel pada dokumen. Dipakai untuk **menyaring**, bukan untuk mencari makna. | `kalori_kkal: 252`, `alergen_telur: true` |
| **Filter** | Menyaring dokumen berdasarkan label, jawabannya ya atau tidak | `pedas = false` |
| **Top-k** | Mengambil *k* hasil yang paling mirip | k = 20 |
| **Prompt** | Pesan lengkap yang dikirim ke LLM | Lihat [bagian 10](#10-a--augmentation) |
| **Structured output** | Memaksa LLM menjawab dalam format JSON yang sudah ditentukan | Lihat [bagian 11](#11-g--generation-dan-validasi) |
| **Cooldown** | Masa jeda ketika resep tidak boleh dipakai lagi | Resep dari 2 meal plan terakhir |

---

## 4. Pembagian peran dan 3 aturan utama

| Komponen | Tugasnya | Tidak boleh |
|---|---|---|
| **PostgreSQL** | Menyimpan akun, profil, preferensi, resep (sumber kebenaran angka gizi), meal plan dan log | — |
| **Backend (Python)** | Menghitung BMI/BMR/TDEE, target kalori dan makro; menyusun query dan filter; menyusun prompt; **menghitung porsi**; **memeriksa** hasil Gemini | — |
| **ChromaDB** | Mencari resep dan pedoman yang **mirip** dengan kebutuhan pengguna | Menentukan sebuah resep aman atau tidak |
| **Gemini** | **Memilih dan menyusun** menu dari kandidat yang diberikan, serta menulis alasannya (`note`) | Menghitung angka (termasuk porsi), mengarang resep baru |

### Aturan 1 — LLM tidak pernah menghitung angka

Semua angka (kalori, protein, total harian) dihitung oleh backend dari **database**. Gemini hanya menjawab "resep apa"; **porsinya dihitung backend**.

> Contoh: kalau Gemini menyebut "Tahu Telur 300 kkal", angka itu **diabaikan**. Database mencatat 203 kkal per porsi, jadi yang dipakai 203 kkal.
>
> Kenapa porsi juga dihitung backend: memilih porsi supaya total harian pas sebenarnya pekerjaan berhitung (6 item × 4 nilai gizi × 7 hari). Pada uji coba, Gemini yang memilih porsi sendiri memenuhi kalori tetapi protein meleset sampai +67%, walau sudah 3 kali diperbaiki.

### Aturan 2 — Hal yang berbunyi "tanpa" atau "tidak" diurus oleh filter, bukan vektor

Vector search **tidak paham kata "tanpa"**. Query "resep tanpa udang" justru mirip dengan resep udang, karena kata "udang" mendominasi maknanya.

| Jenis kebutuhan | Diurus oleh | Contoh |
|---|---|---|
| Larangan: alergi, vegetarian, tidak pedas, cooldown | **Filter metadata** | `alergen_kerang_udang = false` |
| Keinginan: tinggi protein, praktis, mengenyangkan | **Query vektor** dan prompt | "makan siang tinggi protein dan mengenyangkan" |
| Angka: kalori, makro | **Prompt** (sebagai target) dan **validasi** | "makan siang 900–1.125 kkal" |

### Aturan 3 — LLM hanya boleh memilih dari kandidat

Gemini hanya boleh memakai `recipe_id` yang ada di daftar kandidat hasil retrieval. Kalau Gemini memakai ID lain, hasilnya **ditolak**.

---

## 5. Alur sistem dari awal sampai akhir

```mermaid
flowchart TD
    A["1. Daftar dan login"] --> B["2. Isi profil<br/>tinggi, berat, usia, gender, aktivitas"]
    B --> C["3. Backend menghitung<br/>BMI, BMR, TDEE, target kalori dan makro"]
    C --> D["4. Isi preferensi<br/>tujuan, durasi, alergi, preferensi tambahan"]
    D --> E["5. Simpan ke PostgreSQL"]
    E --> F["6. Klik 'Buat Meal Plan'"]
    F --> R["7. RETRIEVAL<br/>3 query resep + 1 query pedoman<br/>+ filter metadata → ChromaDB"]
    R --> AU["8. AUGMENTATION<br/>susun prompt utuh"]
    AU --> G["9. GENERATION<br/>Gemini → JSON menu (ID resep)"]
    G --> P["9b. Backend menghitung porsi<br/>kombinasi terdekat ke target"]
    P --> V{"10. VALIDASI<br/>backend hitung ulang dari database"}
    V -- "ada masalah, percobaan belum 3 kali" --> FB["Kirim umpan balik ke Gemini"]
    FB --> G
    V -- "lolos, atau percobaan sudah 3 kali" --> S["11–12. Simpan meal plan dan log<br/>tampilkan ke pengguna"]
```

### Contoh lengkap: pengguna bernama Budi

Contoh ini dipakai di seluruh dokumen.

| Langkah | Data Budi |
|---|---|
| 2. Profil | Laki-laki, 25 tahun, 175 cm, 80 kg, aktivitas sedang |
| 3. Hitungan backend | BMI 26,1 (Gemuk, standar Kemenkes) · BMR ±1.774 kkal · TDEE ±2.749 kkal · **target 2.250 kkal/hari** · protein 112 g, karbohidrat 281 g, lemak 75 g |
| Rentang per waktu makan | Sarapan 20–30% ≈ **450–675 kkal** · makan siang 40–50% ≈ **900–1.125 kkal** · makan malam 20–30% ≈ **450–675 kkal** |
| 4. Preferensi | Turun berat badan · 7 hari · alergi udang/kerang · tidak pedas · tinggi protein |
| 7. Retrieval | 20 resep sarapan, 20 resep siang, 20 resep malam, 3 potongan pedoman gizi |
| 9. Generation | Gemini memilih 21 menu (7 hari × 3 waktu makan), mis. makan siang "Tahu Telur + nasi merah" |
| 9b. Hitung porsi | Backend mencoba semua kombinasi porsi dan memilih yang paling dekat target, mis. Tahu Telur 2,5 + nasi merah 1,5 |
| 10. Validasi | Total harian harus 2.025–2.475 kkal (±10%), tanpa alergen, tanpa resep pedas |

---

## 6. Data resep

### 6.1 Kondisi `dataset/cleaned_recipes.csv` saat ini

- **327 resep**, 12 kolom: `recipe_id`, `nama_masakan`, `kategori`, `jumlah_porsi`, `basis_porsi`, `kalori_kkal`, `protein_g`, `karbohidrat_g`, `lemak_g`, `bahan_bahan`, `cara_memasak`, `url`.
- **Kelebihan:** nilai gizi lengkap per porsi; tidak ada resep berkalori 0.
- **Kekurangan** untuk rancangan RAG ini:

| Masalah | Bukti di data | Akibatnya |
|---|---|---|
| Tidak ada label waktu makan | Kategori "Makan Pagi" hanya 11 resep | Sulit memilih resep sarapan |
| Tidak ada label alergen | 85 resep bahannya campur bahasa Inggris (mis. RCP_0001 memakai "1 besar **egg**") | Pencarian kata "telur" bisa terlewat |
| Tidak ada label vegetarian, pedas, waktu masak | — | Preferensi tidak bisa difilter dengan pasti |
| **Kalori per porsi kecil** | Dari 275 resep makanan utama, **183 (67%) di bawah 300 kkal** dan hanya 14 yang ≥500 kkal | Makan siang Budi (900–1.125 kkal) butuh 4–5 porsi Tahu Telur. Tidak masuk akal. |
| Kategori bukan makanan utama | Minuman, saus, makanan penutup, makanan ringan | Tidak boleh jadi menu utama |

### 6.2 Kolom yang ditambahkan

Intinya, setiap resep **ditempeli label "ya/tidak"** supaya sistem bisa menyaring resep tanpa harus membaca teks bahannya.

> **Analogi:** bayangkan toples di dapur yang diberi stiker "mengandung kacang" atau "pedas". Orang yang alergi kacang cukup melihat stikernya, tidak perlu membaca komposisi satu per satu.

**Masalahnya sekarang.** Untuk tahu apakah Toge Telur (RCP_0001) mengandung telur, sistem harus mencari kata "telur" di teks bahan. Padahal bahannya ditulis "1 besar **egg**", jadi bisa terlewat.

**Sesudah ditambah kolom,** setiap resep punya jawaban pasti untuk pertanyaan-pertanyaan ini:

| Kelompok kolom | Pertanyaan yang dijawab | Contoh untuk Toge Telur |
|---|---|---|
| `jenis` | Ini lauk utama, nasi/roti, atau saus/minuman? | utama |
| `cocok_sarapan`, `cocok_siang`, `cocok_malam` | Pantas dimakan kapan? | siang ✔, malam ✔, sarapan ✘ |
| `alergen_kacang`, `alergen_kerang_udang`, `alergen_susu`, `alergen_gluten`, `alergen_telur` | Mengandung bahan alergi apa? | telur ✔ (bahan "egg"), kerang/udang ✔ (saus tiram) |
| `vegetarian`, `pedas`, `waktu_masak_menit` | Vegetarian? Pedas? Berapa lama dimasak? | tidak (ada bakso sapi), ya (bubuk cabai), 15 menit |
| `ringkasan` | Kalimat singkat untuk dicari maknanya oleh ChromaDB | "Toge rebus berkuah dengan telur dan bakso sapi, dibumbui kecap dan saus tiram." |
| `sumber_label` | Siapa yang mengisi label ini? | `ai` (diisi Gemini) |

`true` artinya **ya**, `false` artinya **tidak**. Jadi `alergen_telur = true` berarti resep ini **mengandung** telur.

Semua kolom ini disimpan di file baru **`dataset/recipes_enriched.csv`**, supaya file asli `cleaned_recipes.csv` tidak berubah. Cara mengisinya dijelaskan di [6.3](#63-cara-mengisi-kolom-baru-data-semi-sintetis).

#### Daftar kolom lengkap (untuk tim data)

| Kolom | Tipe | Contoh | Dipakai untuk |
|---|---|---|---|
| `jenis` | `utama` / `pokok` / `pelengkap` | `utama` | Membedakan lauk, nasi/roti, dan pelengkap (saus, minuman) |
| `cocok_sarapan` | true/false | `false` | Filter retrieval sarapan |
| `cocok_siang` | true/false | `true` | Filter retrieval makan siang |
| `cocok_malam` | true/false | `true` | Filter retrieval makan malam |
| `alergen_kacang` | true/false | `false` | Filter alergi |
| `alergen_kerang_udang` | true/false | `true` | Filter alergi |
| `alergen_susu` | true/false | `false` | Filter alergi |
| `alergen_gluten` | true/false | — | Filter alergi |
| `alergen_telur` | true/false | `true` | Filter alergi |
| `vegetarian` | true/false | `false` | Filter preferensi |
| `pedas` | true/false | `true` | Filter "tidak pedas" |
| `waktu_masak_menit` | angka | `15` | Preferensi "menu praktis" |
| `ringkasan` | 1–2 kalimat | lihat contoh di bawah | Teks embedding |
| `sumber_label` | `ai` / `manual` / `sintetis` | `ai` | Transparansi di laporan |

Resep dengan `jenis = pelengkap` mendapat `cocok_* = false`, jadi otomatis tidak pernah terpilih.

#### Cara label dipakai

Budi alergi udang/kerang dan tidak suka pedas, jadi sistem cukup melihat dua kolom:

| Resep | `alergen_kerang_udang` | `pedas` | Boleh untuk Budi? |
|---|---|---|---|
| Toge Telur | true | true | ❌ |
| Tahu Telur | false | false | ✅ |
| Sup Tomat | false | false | ✅ |
| Ayam Sambal Matah *(contoh)* | false | true | ❌ |

Penyaringan ini terjadi di ChromaDB sebagai **filter** (lihat [9.2](#92-cara-menyusun-query)), sebelum resep dicari berdasarkan maknanya.

### 6.3 Cara mengisi kolom baru (data semi-sintetis)

Dosen mengizinkan data sintetis, jadi caranya:

1. **Gemini memberi label** pada 327 resep. Masukannya nama, bahan dan cara memasak; keluarannya JSON berisi kolom-kolom di atas.
2. **Cek manual sekitar 10% (±33 resep)** secara acak, terutama kolom alergen. Perbaiki kalau ada yang salah dan catat tingkat kesalahannya untuk laporan.
3. Isi `sumber_label` sesuai asal datanya.

### 6.4 Data tambahan: makanan pokok (sintetis)

Karena sebagian besar resep berupa **lauk** dengan kalori kecil, tambahkan sekitar **10 makanan pokok** dengan `recipe_id` berawalan `PKK_`:

| ID | Nama | Ukuran 1 porsi | Catatan |
|---|---|---|---|
| PKK_001 | Nasi putih | 100 g | Nilai gizi dari TKPI (Tabel Komposisi Pangan Indonesia), mis. ±180 kkal |
| PKK_002 | Nasi merah | 100 g | |
| PKK_003 | Roti gandum | 2 lembar | Mengandung gluten |
| PKK_004 | Kentang rebus | 150 g | |
| PKK_005 | Oatmeal | 40 g | Cocok untuk sarapan |
| … | Ubi rebus, jagung rebus, lontong, dsb. | | |

Dengan begitu satu waktu makan bisa berisi **1 resep utama + 1 makanan pokok**. Contoh makan siang Budi: Tahu Telur 2 porsi + nasi merah 2 porsi. Ini lebih masuk akal daripada Tahu Telur 4 porsi.

### 6.5 Target jumlah resep

Supaya menu 7 hari tetap bervariasi:

- Setiap waktu makan punya **minimal 40 resep utama** (`cocok_* = true`).
- Untuk pengguna vegetarian, minimal **20 resep** per waktu makan.
- Kalau kurang, tambahkan **resep sintetis** buatan Gemini (nilai gizi wajar, `sumber_label = sintetis`). Biasanya yang kurang adalah sarapan.

### 6.6 Opsi alergi di frontend harus cocok dengan kolom

| Pilihan di frontend | Kolom |
|---|---|
| `nut_free` (Tanpa kacang) | `alergen_kacang` |
| `shellfish_free` (Tanpa kerang/udang) | `alergen_kerang_udang` |
| `dairy_free` (Tanpa susu) | `alergen_susu` |
| `gluten_free` (Bebas gluten) | `alergen_gluten` |
| **`egg_free` (Tanpa telur) — baru** | `alergen_telur` |

---

## 7. Data pedoman gizi

### 7.1 Sumber

Folder `doc/` berisi 4 file. File **`pedoman_gizi_lengkap.md` adalah gabungan 3 file lainnya**, jadi yang diindeks **hanya 3 file** agar isinya tidak dobel:

| File | Isi |
|---|---|
| `extracted_permenkes_gizi_seimbang_2014.md` | Pedoman Gizi Seimbang: 4 pilar, 10 pesan umum, Piring Makanku |
| `akg_2019_bersih.md` | Angka Kecukupan Gizi 2019 versi bersih (dibuat dari `extracted_permenkes_akg_2019.md`, lihat 7.3) |
| `extracted_bab2_pedoman_gizi.md` | Landasan teori gizi dan rumus perhitungan |

### 7.2 Peran pedoman gizi

Pedoman gizi dipakai sebagai **konteks anjuran** untuk Gemini, misalnya anjuran porsi sayur atau batas lemak. Pedoman ini **tidak dipakai untuk menghitung target**, karena target sudah dihitung dengan rumus di backend.

> Contoh: untuk Budi yang ingin turun berat badan, retrieval bisa menemukan potongan pedoman tentang membatasi makanan berlemak. Gemini lalu cenderung tidak memilih gorengan.

### 7.3 Cara menyiapkan

1. **Cleaning:** buang sisa format PDF (nomor halaman, header/footer, baris kosong berlebih).
2. **Ubah tabel AKG menjadi kalimat.** Tabel yang dipotong-potong akan rusak, jadi tiap baris diubah jadi satu kalimat utuh:
   ```
   AKG 2019 — Laki-laki 19–29 tahun: energi … kkal, protein … g, lemak … g, karbohidrat … g, serat … g.
   ```
   Hasilnya ada di `doc/akg_2019_bersih.md`: 12 kalimat untuk dewasa (laki-laki & perempuan, 16 tahun ke atas) + bagian "Petunjuk Penggunaan". Pembukaan hukum dan tabel vitamin/mineral dibuang.
3. **Chunking per judul bagian:** baris PDF yang terpotong disambung menjadi paragraf, lalu paragraf digabung sampai ±800 karakter. Karena selalu dipotong di batas paragraf (bukan di tengah kalimat), **tidak perlu overlap**. Hasil: ±104 chunk.
4. **Metadata tiap chunk:** `sumber` (PGS 2014 / AKG 2019 / Landasan Teori) dan `judul_bagian`.

---

## 8. Indexing: membangun ChromaDB

### 8.1 Gambaran besar

```
                       ┌─ resep (enriched CSV) ── 1 resep = 1 dokumen ─┐
 Data bersih ──────────┤                                               ├─► embedding ─► ChromaDB
                       └─ pedoman gizi (3 file) ── chunking ───────────┘   (Gemini)     (folder chroma_db/)
```

Alur "bersihkan → chunking → embedding → simpan" **berlaku untuk pedoman gizi**. **Resep tidak di-chunk**, karena teksnya pendek (rata-rata ±430 karakter). Kalau dipotong, bahan dan nilai gizinya bisa terpisah:

```
Potongan A: "Ayam Bakar Madu — bahan: ayam, madu, kecap…"
Potongan B: "…620 kkal, protein 35 g"
```

Hasil pencarian jadi hanya mendapat setengah resep.

### 8.2 Isi satu dokumen resep

**Teks yang di-embed** hanya berisi kata-kata yang menggambarkan makna. Angka tidak dimasukkan, karena embedding tidak paham angka; angka disimpan di metadata.

```
Toge Telur. Toge rebus berkuah dengan telur dan bakso sapi, dibumbui kecap dan saus tiram.
Kategori: Makanan Pembuka. Cocok untuk: makan siang, makan malam.
Bahan utama: toge, telur, bakso daging sapi, saus tiram, kecap manis.
Ciri: tinggi protein, berkuah, cepat dimasak.
```

**Metadata** dipakai untuk filter dan untuk prompt:

```json
{
  "recipe_id": "RCP_0001", "nama_masakan": "Toge Telur", "jenis": "utama",
  "kalori_kkal": 252.0, "protein_g": 21.9, "karbohidrat_g": 26.73, "lemak_g": 6.84,
  "cocok_sarapan": false, "cocok_siang": true, "cocok_malam": true,
  "alergen_kacang": false, "alergen_kerang_udang": true, "alergen_susu": false,
  "alergen_gluten": false, "alergen_telur": true,
  "vegetarian": false, "pedas": true, "waktu_masak_menit": 15
}
```

> Nilai `alergen_gluten` di atas hanyalah contoh. Nilai sebenarnya ditentukan saat pelabelan dan pengecekan manual, karena kecap manis bisa mengandung gandum.

Makanan pokok (`PKK_`) **tidak dimasukkan ke ChromaDB**. Jumlahnya sedikit, jadi langsung diambil dari PostgreSQL dan disaring alergennya (lihat 9.3).

### 8.3 Pengaturan embedding

| Hal | Nilai |
|---|---|
| Model | `gemini-embedding-001` |
| Saat indexing | task type **`RETRIEVAL_DOCUMENT`** |
| Saat mencari | task type **`RETRIEVAL_QUERY`** |
| Dimensi | Bawaan model (3.072). Harus sama untuk indexing dan pencarian. |
| Tempat kode | **Satu fungsi saja:** `get_embeddings()` di `app/rag/embeddings.py` |

Gemini membedakan embedding untuk dokumen dan untuk query, dan pembedaan ini membuat pencarian lebih akurat. Di LangChain, `embed_documents()` dan `embed_query()` biasanya sudah mengatur task type ini. Cek dokumentasi versi `langchain-google-genai` yang dipakai.

### 8.4 Cara menjalankan

```powershell
cd backend
python -m app.rag.build_index
```

Skrip ini:

1. Membaca resep berjenis `utama` dari PostgreSQL (tabel `recipes` yang sudah berisi kolom baru) dan pedoman dari `doc/`.
2. Menghapus koleksi lama, lalu membuat ulang `resep` dan `pedoman_gizi`.
3. Menyimpan **nama model embedding** di metadata koleksi. Setiap ada permintaan meal plan, nama ini dicek; kalau koleksi kosong atau modelnya berbeda dengan `EMBEDDING_MODEL` di `.env`, API mengembalikan **503** dengan pesan untuk menjalankan indexing ulang. (Dicek saat request, bukan saat start, supaya `/health` dan login tetap jalan.)
4. Menolak resep `utama` yang belum berlabel (jalankan `label_recipes` dulu).
5. Mencetak ringkasan, misalnya "resep: 253 dokumen, pedoman_gizi: 104 chunk".

Indexing **cukup dijalankan sekali di laptop**, lalu diulang hanya ketika data resep atau pedoman berubah. Kuota gratis embedding dihitung **per teks** (100 teks/menit), bukan per kiriman. Karena itu skrip mengirim 90 teks lalu jeda 1 menit; untuk ±357 teks butuh sekitar 5 menit. Setiap indexing penuh memakai ±357 dari kuota harian, jadi jangan diulang-ulang (cek batas harian di Google AI Studio).

### 8.5 Uji retrieval setelah indexing

| Query | Hasil yang diharapkan |
|---|---|
| "sarapan ringan dan mengenyangkan" | Mayoritas resep `cocok_sarapan` seperti oatmeal, telur, roti |
| "makan malam berkuah hangat" | Sup dan resep berkuah |
| "makan siang tinggi protein" | Resep ayam, telur, tahu, daging dengan protein tinggi |
| "membatasi makanan berlemak untuk menurunkan berat badan" (koleksi pedoman) | Potongan pesan gizi seimbang yang relevan |

Target: **minimal 6 dari 10** hasil teratas terasa relevan.

---

## 9. R — Retrieval

### 9.1 Ada empat pencarian per permintaan

| # | Koleksi | Query (keinginan) | Filter (larangan) | k |
|---|---|---|---|---|
| 1 | `resep` | Sarapan sesuai tujuan dan selera | `cocok_sarapan = true` + alergi + preferensi wajib + cooldown | 20 |
| 2 | `resep` | Makan siang sesuai tujuan dan selera | `cocok_siang = true` + … | 20 |
| 3 | `resep` | Makan malam sesuai tujuan dan selera | `cocok_malam = true` + … | 20 |
| 4 | `pedoman_gizi` | Profil dan tujuan pengguna | — | 3 |

### 9.2 Cara menyusun query

**Pengguna tidak pernah mengetik query.** Saat pengguna klik "Buat Meal Plan", backend menyusun query sendiri dari preferensi yang tersimpan di PostgreSQL.

- Bagian yang **tetap** adalah **template**, ditulis di kode (`app/rag/retriever.py`).
- Bagian yang **berubah** adalah **isinya**, diambil dari data tiap pengguna.

#### Template query

```
Resep   : "{waktu makan} {kata dari preferensi}, {kata dari tujuan}"
Pedoman : "anjuran gizi {gender} dewasa {usia} tahun untuk {tujuan}, aktivitas {tingkat aktivitas}"
```

- Template resep dijalankan **3 kali**, dengan `{waktu makan}` diisi "sarapan", "makan siang" dan "makan malam".
- Kalau pengguna memilih lebih dari satu preferensi, katanya digabung dengan koma, misalnya "tinggi protein, praktis dan cepat dibuat".
- Kalau tidak ada kata preferensi, bagian itu dilewati, misalnya "makan siang seimbang dan bergizi".

#### Kamus kata

Kamus ini ditulis tim di kode dan menentukan kata apa yang masuk ke query:

| Pilihan pengguna | Kata yang masuk ke query resep |
|---|---|
| Tujuan: turun berat badan (`weight_loss`) | "mengenyangkan, cocok untuk menurunkan berat badan" |
| Tujuan: jaga berat badan (`maintenance`) | "seimbang dan bergizi" |
| Tujuan: tambah otot (`muscle_gain`) | "tinggi energi, cocok untuk menambah massa otot" |
| Preferensi: tinggi protein (`high_protein`) | "tinggi protein" (juga ditulis sebagai instruksi di prompt) |
| Preferensi: menu praktis (`simple_meals`) | "praktis dan cepat dibuat" (juga ditulis di prompt, dengan `waktu_masak_menit`) |
| Vegetarian (`vegetarian`) | **Tidak masuk query** → filter `vegetarian = true` |
| Tidak pedas (`low_spicy`) | **Tidak masuk query** → filter `pedas = false` |
| Semua alergi | **Tidak masuk query** → filter `alergen_… = false` (pemetaan di [6.6](#66-opsi-alergi-di-frontend-harus-cocok-dengan-kolom)) |

| Isian template pedoman | Kata |
|---|---|
| `{gender}` | male → "laki-laki", female → "perempuan" |
| `{tujuan}` | "menurunkan berat badan" / "menjaga berat badan" / "menambah massa otot" |
| `{tingkat aktivitas}` | sedentary → "sangat ringan", light → "ringan", moderate → "sedang", active → "berat", very_active → "sangat berat" |

#### Aturan isi query

**Query berisi kata-kata positif dan deskriptif. Tidak ada angka, tidak ada kata "tanpa" atau "tidak".**

| ✅ Benar | ❌ Salah | Kenapa salah |
|---|---|---|
| "makan siang tinggi protein, mengenyangkan, cocok untuk menurunkan berat badan" | "makan siang tanpa udang dan tidak pedas" | Justru menemukan resep udang dan pedas |
| "sarapan praktis dan cepat dibuat" | "sarapan 600 kkal" | Embedding tidak paham angka |

#### Contoh dua pengguna (makan siang)

| | Budi | Sari |
|---|---|---|
| Pilihan | Turun berat badan, tinggi protein, tidak pedas, alergi udang/kerang | Tambah otot, vegetarian, menu praktis, alergi kacang |
| **Query** | "makan siang tinggi protein, mengenyangkan, cocok untuk menurunkan berat badan" | "makan siang praktis dan cepat dibuat, tinggi energi, cocok untuk menambah massa otot" |
| **Filter** | `cocok_siang = true`, `alergen_kerang_udang = false`, `pedas = false` | `cocok_siang = true`, `vegetarian = true`, `alergen_kacang = false` |

#### Contoh lengkap untuk Budi

```
Query sarapan : "sarapan tinggi protein, mengenyangkan, cocok untuk menurunkan berat badan"
Query siang   : "makan siang tinggi protein, mengenyangkan, cocok untuk menurunkan berat badan"
Query malam   : "makan malam tinggi protein, mengenyangkan, cocok untuk menurunkan berat badan"
Query pedoman : "anjuran gizi laki-laki dewasa 25 tahun untuk menurunkan berat badan, aktivitas sedang"

Filter (sama untuk tiga query resep, ditambah cocok_<waktu> = true):
  jenis = "utama"
  alergen_kerang_udang = false      ← dari alergi "shellfish_free"
  pedas = false                     ← dari preferensi "tidak pedas"
  recipe_id NOT IN [ID resep dari 2 meal plan terakhir Budi]   ← cooldown
```

Target angka (kalori dan makro) tidak masuk query. Angka itu masuk ke **prompt** (bagian 10) dan dicek oleh **validasi** (bagian 11).

#### Kenapa pakai template, bukan meminta Gemini menulis query?

- **Lebih cepat dan hemat kuota:** tidak menambah satu panggilan AI lagi.
- **Hasilnya bisa ditebak:** input yang sama selalu menghasilkan query yang sama, jadi mudah dijelaskan di laporan.
- **Mudah disetel:** kalau saat uji retrieval ([8.5](#85-uji-retrieval-setelah-indexing)) hasilnya kurang relevan, cukup ubah kata di kamus. Misalnya kalau kata "mengenyangkan" malah memunculkan resep yang tidak cocok, kata itu diganti.

### 9.3 Makanan pokok

Semua makanan pokok (`PKK_`) yang lolos filter alergi diambil langsung dari PostgreSQL dan dimasukkan ke prompt **per waktu makan** sesuai label `cocok_*`-nya. Contohnya, roti gandum tidak ikut kalau pengguna memilih bebas gluten, dan oatmeal (hanya `cocok_sarapan`) tidak ditawarkan untuk makan siang atau malam.

### 9.4 Cooldown dan jika kandidat terlalu sedikit

- **Cooldown:** resep utama yang dipakai di **2 meal plan terakhir** pengguna tidak dijadikan kandidat. Ini pengganti aturan "resep lama tidak boleh muncul lagi selamanya", yang akan membuat resep habis dalam beberapa minggu.
  > Hitungannya: 1 meal plan 7 hari memakai sampai 21 resep. Pengguna vegetarian hanya punya ±135 resep, jadi tanpa cooldown resepnya habis dalam ±6 minggu.
- **Kalau kandidat suatu waktu makan kurang dari batas minimum** = ⌈durasi ÷ `MAX_RECIPE_REPEATS`⌉ (7 hari → 4 resep), yaitu jumlah paling sedikit agar batas "maksimal 2 kali" masih bisa dipenuhi:
  1. Longgarkan cooldown menjadi 1 meal plan terakhir.
  2. Kalau masih kurang, hapus cooldown.
  3. Kalau masih kurang juga, kembalikan error **422**: "Kombinasi alergi dan preferensi terlalu ketat, resep yang cocok tidak cukup."

---

## 10. A — Augmentation

Backend menggabungkan semua bahan menjadi satu prompt. Template prompt disimpan di **`app/rag/prompts.py`**.

### 10.1 Isi prompt

| Bagian | Isi | Asal data |
|---|---|---|
| Peran | "Kamu ahli gizi yang menyusun meal plan." | Template |
| Data pengguna | Profil singkat, **target kalori dan makro harian serta rentang kalori per waktu makan**, tujuan, durasi, preferensi | PostgreSQL + hitungan backend |
| Pedoman gizi | 3 potongan pedoman hasil retrieval | ChromaDB `pedoman_gizi` |
| Kandidat resep | 20 resep per waktu makan: ID, nama, kkal, P/K/L, waktu masak | ChromaDB `resep` (angka dari metadata) |
| Makanan pokok | Daftar `PKK_` yang lolos filter, per waktu makan | PostgreSQL |
| Aturan | Hanya memakai ID kandidat, tulis ID tanpa porsi, target gizi harian, batas pengulangan | Template |
| Format | Contoh JSON yang harus diikuti | Template |

### 10.2 Contoh prompt untuk Budi (dipersingkat)

```
[PERAN]
Kamu ahli gizi yang menyusun meal plan harian untuk pengguna aplikasi DietMate.

[DATA PENGGUNA]
Laki-laki, 25 tahun, BMI 26,1 (Gemuk). Tujuan: menurunkan berat badan. Durasi: 7 hari.
Target harian: 2.250 kkal, protein 112 g, karbohidrat 281 g, lemak 75 g.
Kalori per waktu makan: sarapan 450–675 kkal, makan siang 900–1125 kkal, makan malam 450–675 kkal.
Preferensi: tinggi protein.

[PEDOMAN GIZI]
(3 potongan pedoman hasil retrieval, misalnya tentang membatasi lemak dan memperbanyak sayur)

[KANDIDAT SARAPAN] (id | nama | kkal | protein | karbo | lemak per porsi)
RCP_0279 | Telur Dadar Sayur | 268 | 7,6 | 13,8 | 16,6
RCP_0285 | Papaya Yogurt with Almonds | 210 | 5,5 | 42,7 | 3,2
... (18 lainnya)

[KANDIDAT MAKAN SIANG]
RCP_0060 | Tahu Telur | 203 | 14,7 | 3,7 | 15,0
RCP_0028 | Chicken Ramen Shirataki | 426 | 34,2 | 60,8 | 5,0
...
Makanan pokok untuk makan siang (opsional, maksimal 1):
PKK_001 | Nasi putih (100 g) | ...
PKK_002 | Nasi merah (100 g) | ...

[KANDIDAT MAKAN MALAM]
RCP_0032 | Sup Tomat | 206 | 20,6 | 11,4 | 10,2
RCP_0025 | Sup Daging Sapi dengan Kacang Panjang | 247 | 20,8 | 19,9 | 9,7
...
Makanan pokok untuk makan malam (opsional, maksimal 1):
...

[ATURAN]
1. Gunakan HANYA id dari daftar di atas, sesuai waktu makannya.
2. Setiap hari wajib ada breakfast, lunch, dan dinner.
3. Setiap waktu makan: tepat 1 resep utama, ditambah maksimal 1 makanan pokok dari daftar waktu makan itu.
   Jangan tambahkan makanan pokok bila resep utamanya sudah berbasis karbohidrat (nasi, roti, mie, pasta, oat, pancake, kentang).
4. Tulis id saja tanpa porsi. Porsi dihitung sistem: resep utama 0,5–3 porsi, makanan pokok 0,5–2 porsi.
5. Pilih kombinasi resep yang total gizi hariannya bisa mendekati target setelah porsinya diatur
   (kalori ±10%, protein/karbohidrat/lemak ±20%). Makanan pokok menambah kalori dari karbohidrat
   tanpa banyak menambah protein.
6. Satu resep utama paling banyak dipakai 2 kali dan tidak boleh di hari yang berurutan.
7. Utamakan resep tinggi protein, sesuai pedoman gizi di atas.

[FORMAT JAWABAN]
Balas hanya dalam JSON sesuai skema yang diberikan.
```

Kandidat sudah lolos filter alergi dan pedas, jadi alergi Budi **tidak perlu disebut** di prompt. Menyebutnya tidak dilarang, tapi bukan alat pengaman utama.

---

## 11. G — Generation dan validasi

### 11.1 Memanggil Gemini

- Model: **`gemini-3.5-flash-lite`**, lewat LangChain `ChatGoogleGenerativeAI`.
- Gunakan **structured output** (`with_structured_output` + skema Pydantic) supaya jawaban pasti berupa JSON yang bisa dibaca backend.
- Daftar ID kandidat tiap waktu makan (+ makanan pokok waktu makan itu) dimasukkan ke skema sebagai pilihan (*enum*), dan jumlah hari dikunci (`minItems`/`maxItems`). Dengan begitu Gemini tidak bisa menulis ID lain atau jumlah hari yang salah.
- Perkiraan ukuran: ±4.000 token masuk dan ±500 token keluar per percobaan.

### 11.2 Format jawaban Gemini

Gemini hanya menulis **ID resep**, tanpa porsi:

```json
{
  "days": [
    {
      "breakfast": ["RCP_0279", "PKK_003"],
      "lunch":     ["RCP_0060", "PKK_002"],
      "dinner":    ["RCP_0025", "PKK_001"]
    }
  ],
  "note": "Menu tinggi protein dari telur, tahu dan daging sapi; setiap waktu makan ada sayur sesuai anjuran gizi seimbang."
}
```

`note` adalah penjelasan singkat dari Gemini yang bisa ditampilkan di dashboard. Fungsinya menunjukkan bahwa menu benar-benar disusun oleh AI berdasarkan pedoman.

### 11.2b Backend menghitung porsi

Untuk setiap hari, backend (`assign_servings` di `mealplan_service.py`) mencoba **semua kombinasi porsi** kelipatan 0,5 (resep utama 0,5–3, makanan pokok 0,5–2; paling banyak 24 × 24 × 24 kombinasi per hari; cepat karena hanya hitungan angka, tanpa memanggil AI). Kombinasi yang dipilih:

1. paling sedikit pelanggaran: nilai gizi harian di luar toleransi (kalori ±10%, protein/karbo/lemak ±20%) dan kalori waktu makan di luar rentangnya (sarapan & makan malam 20–30%, makan siang 40–50% dari target harian), lalu
2. paling dekat ke target harian (dan paling sedikit keluar dari rentang waktu makan).

> Contoh makan siang Budi: Gemini memilih Tahu Telur + nasi merah. Backend mencoba Tahu Telur 0,5–3 porsi × nasi merah 0,5–2 porsi (bersama sarapan dan makan malam di hari itu), lalu memilih misalnya Tahu Telur 2,5 + nasi merah 1,5 karena total harinya paling dekat ke 2.250 kkal dan target makro.

Backend tidak menambah atau membuang resep; ia hanya mengatur porsi pilihan Gemini.

### 11.3 Aturan validasi

Backend menghitung ulang semua nutrisi dari **PostgreSQL**, lalu memeriksa:

| # | Jenis | Aturan |
|---|---|---|
| 1 | **Wajib** | Semua `recipe_id` ada di daftar kandidat yang dikirim |
| 2 | **Wajib** | Tidak ada alergen pengguna (dicek ulang dari kolom alergen di PostgreSQL) |
| 3 | **Wajib** | Sesuai preferensi wajib (vegetarian, tidak pedas) |
| 4 | **Wajib** | Jumlah hari = durasi; tiap hari punya breakfast, lunch, dinner; tiap waktu makan berisi 1 resep utama + maksimal 1 makanan pokok yang cocok untuk waktu makan itu |
| 5 | **Wajib** | Porsi dalam batas (utama 0,5–3, pokok 0,5–2). Selalu terpenuhi karena backend yang memilih porsi; tetap dicek sebagai pengaman |
| 6 | Diusahakan | Kalori harian ±10% dari target |
| 7 | Diusahakan | Protein, karbohidrat, lemak harian ±20% dari target *(usulan, lihat [bagian 16](#16-hal-yang-masih-perlu-disepakati))* |
| 8 | Diusahakan | Resep utama maksimal 2 kali per meal plan dan tidak di hari berurutan |
| 9 | Diusahakan | Kalori tiap waktu makan: sarapan & makan malam 20–30%, makan siang 40–50% dari target harian (`check_meal_distribution`) |

Aturan 1–3 sebenarnya sudah dijaga oleh filter retrieval. Validasi tetap mengecek ulang sebagai **lapisan pengaman kedua**.

### 11.4 Perbaikan (retry)

Maksimal **3 percobaan**: 1 percobaan awal + 2 perbaikan.

Kalau ada aturan yang dilanggar, backend mengirim prompt yang sama ditambah jawaban sebelumnya (ID pilihan Gemini) dan daftar masalahnya. Karena porsi sudah diatur sebaik mungkin, masalah gizi yang tersisa hanya bisa diperbaiki dengan **mengganti resep**:

```
Jawaban sebelumnya belum memenuhi aturan:
- Hari 3: total protein (186.63) menyimpang +27.68% dari target (146.17), di luar toleransi ±20.0%.
- Hari 3: resep RCP_0060 juga dipakai di hari 2; resep utama tidak boleh muncul di hari berurutan.
Porsi sudah diatur sistem sebaik mungkin, jadi perbaiki dengan mengganti resep di hari yang bermasalah
(mis. protein berlebih → pilih resep yang proteinnya lebih rendah atau tambahkan makanan pokok).
Gunakan kandidat yang sama.
```

### 11.5 Keputusan akhir

| Kondisi setelah percobaan terakhir | Yang dilakukan |
|---|---|
| Semua aturan lolos | Simpan dan tampilkan (`validation.passed = true`) |
| Aturan wajib lolos, aturan "diusahakan" masih ada yang meleset | Simpan dan tampilkan **percobaan terbaik** dengan peringatan (`validation.passed = false` + daftar `warnings`) |
| Aturan wajib masih dilanggar | **Tidak ditampilkan.** Error **502**: "Gagal menyusun menu yang aman, silakan coba lagi." |
| Gemini tidak bisa dihubungi atau timeout | Error **503**: "Layanan AI sedang sibuk, silakan coba lagi." |

**Tidak ada stub.** Kalau AI gagal, pengguna mendapat pesan yang jujur, bukan menu palsu.

---

## 12. Penyimpanan dan evaluasi

### 12.1 Tabel PostgreSQL

| Tabel | Isi | Perubahan |
|---|---|---|
| `users` | Akun | Tetap |
| `user_profiles` | Profil + preferensi terakhir | Tetap |
| `recipes` | Resep + makanan pokok | **Tambah kolom** dari 6.2 |
| `meal_plans` | Hasil meal plan (dipakai untuk cooldown) | `source` = `"rag"`; tambah `note`. Jumlah percobaan dicatat di `generation_logs.attempts` |
| `generation_logs` | Jejak setiap proses: query, ID hasil retrieval, prompt, jawaban mentah Gemini, jumlah percobaan, hasil validasi, waktu proses | Sudah ada; tambah `embedding_model` |

### 12.2 Evaluasi (untuk laporan)

Jalankan **20 skenario pengguna** (variasi umur, gender, tujuan, alergi, vegetarian), lalu ukur dari `generation_logs`:

| Ukuran | Target |
|---|---|
| Lolos validasi di percobaan pertama | ≥ 60% |
| Lolos validasi setelah perbaikan | ≥ 80% |
| Rata-rata selisih kalori harian dari target | ≤ 10% |
| Pelanggaran alergi | **0** |
| Resep utama dipakai di hari berurutan | 0 |
| Waktu proses (server sudah aktif) | ≤ 30 detik |
| Relevansi retrieval (dinilai manual, 10 teratas) | ≥ 6/10 |

---

## 13. Perubahan kode

### 13.1 Backend: struktur baru

```
backend/app/
├── rag/                        ← BARU: semua bagian RAG di satu tempat
│   ├── __init__.py             AIServiceError (→ 503), UnsafePlanError (→ 502)
│   ├── embeddings.py           get_embeddings() — SATU-SATUNYA tempat model embedding dibuat
│   ├── vector_store.py         membuka koleksi resep & pedoman_gizi, mengecek model embedding
│   ├── build_index.py          skrip indexing: python -m app.rag.build_index
│   ├── retriever.py            menyusun query + filter, mengambil kandidat (R)
│   ├── prompts.py              template prompt awal & prompt perbaikan (A)
│   └── generator.py            memanggil Gemini dengan structured output (G)
├── services/
│   ├── mealplan_service.py     ORKESTRASI: hitung → R → A → G → validasi → retry → simpan
│   ├── validation_service.py   diperluas sesuai aturan 11.3
│   └── (bmi, calorie, macro, nutrition, auth, profile, generation_log — tetap)
└── db/
    ├── label_recipes.py        pelabelan resep dengan Gemini → dataset/recipes_enriched.csv
    └── load_recipes.py         membaca recipes_enriched.csv + makanan_pokok.csv
```

### 13.2 Yang dihapus dan yang dipertahankan

| Dihapus | Alasan |
|---|---|
| `generate_meal_plan_stub()` dan logika round-robin di `mealplan_service.py` | Stub |
| `app/services/rag_service.py` (Ollama/Qwen) | Diganti `app/rag/` |
| Folder `rag/` (prototipe `RAG.py`) | Prototipe lama |
| `requirements-rag.txt`, `sentence-transformers`, `ollama` | Digabung ke `requirements.txt` dengan dependency baru |
| Pengaturan `RAG_ENABLED`, `RAG_OLLAMA_HOST`, `RAG_LLM_MODEL`, dsb. | Diganti pengaturan baru (lihat 14.2) |
| Notebook `04_index_chromadb.ipynb` sebagai cara indexing | Diganti `build_index.py` (notebook boleh disimpan sebagai arsip) |

| **Dipertahankan** | Alasan |
|---|---|
| Filter alergi, perhitungan nutrisi per porsi, validasi | Ini **satpam**, bukan stub |
| Auth, profil, perhitungan BMI/BMR/TDEE/makro | Sudah benar |
| `generation_logs` | Untuk evaluasi |

Dependency baru di `requirements.txt`: `langchain-core`, `langchain-google-genai`, `langchain-chroma`, `chromadb`.

Tes otomatis **tidak boleh memanggil Gemini sungguhan**. Gemini diganti jawaban palsu, sedangkan ChromaDB tetap sungguhan di folder sementara dengan embedding palsu (`DeterministicFakeEmbedding`), supaya filter retrieval ikut teruji tanpa memakai kuota.

### 13.3 Frontend

| Perubahan | Detail |
|---|---|
| Hapus mode mock | `lib/mock/meal-plan.ts` dan `NEXT_PUBLIC_USE_MOCK_API`, supaya tidak ada data palsu |
| Opsi alergi baru | Tambah "Tanpa telur" (`egg_free`) |
| Pesan error | 422 → "Pilihan terlalu ketat…", 502/503 → "Coba lagi", 401 → kembali ke login |
| Layar loading | Siapkan waktu tunggu sampai ±60 detik (server Render bisa sedang "tidur") |
| Dashboard | Tampilkan `note` dari Gemini dan peringatan validasi bila ada |
| Detail porsi | Satu waktu makan bisa berisi 2 item (resep utama + makanan pokok) |

### 13.4 API

Endpoint **tidak berubah**: `POST /api/v1/meal-plans/generate`, `GET /api/v1/meal-plans/latest`, `GET /api/v1/meal-plans/{plan_id}`.

Perubahan pada isi respons dan request:
- Batas `duration_days` di backend disamakan dengan frontend menjadi 1–7 (sekarang 1–30).
- `source` selalu `"rag"`.
- Tambah `note`.
- Tiap waktu makan bisa berisi resep utama + makanan pokok. Makanan pokok dikirim sebagai item `meals` tambahan dengan `meal_type` yang sama, tepat setelah resep utamanya.
- `allergies` dan `food_preferences` hanya menerima kode yang ada di frontend (`egg_free` dll.); kode lain ditolak 422 karena tidak bisa dijamin aman.

---

## 14. Deployment

### 14.1 Peta layanan

| Komponen | Layanan | Catatan penting |
|---|---|---|
| Frontend | **Vercel** | Hanya butuh `NEXT_PUBLIC_API_BASE_URL` |
| Backend + ChromaDB | **Render** (paket gratis) | RAM 512 MB, **tidak ada disk permanen**, "tidur" setelah 15 menit tanpa pengunjung, bangun ±1 menit |
| Database | **Neon** | Juga "tidur" saat tidak dipakai |
| LLM & embedding | **Gemini API** | API key hanya di backend |
| Cadangan backend | Railway | Cek dulu kuota gratis terbarunya |

**ChromaDB ikut di dalam backend.** Karena Render gratis tidak punya disk permanen:

1. Folder `chroma_db/` dibuat di laptop dengan `build_index.py`.
2. Folder itu **ikut di-commit** ke repo. Hapus `chroma_db/` dari `.gitignore`. Ukurannya kecil, hanya beberapa MB.
3. Di Render, backend **hanya membaca** folder tersebut.

### 14.2 Environment variable backend (Render)

| Variabel | Contoh |
|---|---|
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | Connection string Neon |
| `SECRET_KEY` | String acak ≥ 32 karakter |
| `CORS_ORIGINS` | `https://<nama-app>.vercel.app` |
| `GOOGLE_API_KEY` | API key Gemini (**rahasia**, jangan pernah ditaruh di frontend atau di-commit) |
| `LLM_MODEL` | `gemini-3.5-flash-lite` |
| `EMBEDDING_MODEL` | `gemini-embedding-001` |
| `CHROMA_PATH` | `chroma_db` |
| `RETRIEVAL_K` | `20` |
| `MAX_GENERATION_ATTEMPTS` | `3` |
| `LLM_TIMEOUT_SECONDS` | `120` |
| `MACRO_TOLERANCE_PCT` | `20` (toleransi protein/karbohidrat/lemak; kalori tetap `NUTRITION_TOLERANCE_PCT` = 10) |

### 14.3 Tips demo

Buka URL backend (`/health`) sekitar **2 menit sebelum presentasi** supaya Render dan Neon sudah bangun.

---

## 15. Rencana kerja tim

| Paket | Isi | Bergantung pada | Selesai jika |
|---|---|---|---|
| **P1 — Data resep** | Pelabelan dengan Gemini + cek manual 10%, makanan pokok, resep sintetis bila kurang | — | `recipes_enriched.csv` ada; target jumlah di 6.5 terpenuhi; tingkat kesalahan label tercatat |
| **P2 — Data pedoman** | Bersihkan 3 file, ubah tabel AKG menjadi kalimat | — | File pedoman bersih siap di-chunk |
| **P3 — Indexing** | `embeddings.py`, `vector_store.py`, `build_index.py`, update loader & tabel `recipes` | P1, P2 | Jumlah dokumen koleksi `resep` = jumlah resep utama; uji 8.5 lolos |
| **P4 — Pipeline RAG backend** | `retriever.py`, `prompts.py`, `generator.py`, validasi + retry, cooldown, hapus stub & Ollama, tes | P3 | Generate 7 hari untuk Budi berhasil; log tersimpan; semua tes lolos |
| **P5 — Frontend** | Hapus mock, opsi alergi telur, pesan error, loading, tampilan `note` & 2 item per waktu makan | Kesepakatan format respons (13.4) | Alur Daftar → Generate → Dashboard lancar dengan backend lokal |
| **P6 — Deployment** | Render, Vercel, Neon, commit `chroma_db/` | P4, P5 | Alur lengkap berjalan di URL publik |
| **P7 — Evaluasi** | 20 skenario dan tabel 12.2 | P4 | Angka evaluasi siap untuk laporan |

**Urutan:** P1 dan P2 bisa dikerjakan bersamaan → P3 → P4 → P6 → P7. P5 bisa berjalan bersamaan dengan P4 setelah format respons disepakati.

---

## 16. Hal yang masih perlu disepakati

| # | Pertanyaan | Usulan |
|---|---|---|
| 1 | Toleransi makro harian | ±20% (sudah dipakai lewat `MACRO_TOLERANCE_PCT`; kalori tetap ±10%). |
| 2 | Batas porsi | Resep utama 0,5–3, makanan pokok 0,5–2 |
| 3 | Panjang cooldown | 2 meal plan terakhir |
| 4 | Satu waktu makan boleh berisi 1 resep utama + 1 makanan pokok? | Ya (lihat 6.4) |
| 5 | Tampilkan `note` dari Gemini di dashboard? | Ya, berguna untuk demo |
| 6 | Bentuk persis respons API untuk 2 item per waktu makan | Sudah diputuskan: item tambahan dengan `meal_type` sama (lihat 13.4) |
| 7 | Siapa mengerjakan paket P1–P7 | Diisi tim |
| 8 | Pembagian kalori per waktu makan | Sudah dipakai: sarapan & makan malam 20–30%, makan siang 40–50% (`MEAL_CALORIE_RANGES`). Sumber: penjelasan dokter di video; untuk laporan sebaiknya dicarikan rujukan tertulis (mis. pesan "Biasakan Sarapan" di PGS 2014). Menggantikan pembagian 28/39/33% di PRD. |

---

## 17. Jika nanti harus pindah ke BGE-M3

Kalau dosen mewajibkan BGE-M3, perpindahan **tidak berat** (perkiraan ½–1 hari kerja), asalkan aturan berikut dipatuhi **dari sekarang**:

| Lakukan | Hindari |
|---|---|
| Model embedding hanya dibuat di **`get_embeddings()`** | Memanggil `GoogleGenerativeAIEmbeddings` langsung di banyak file |
| Pilihan model diatur lewat `.env` (`EMBEDDING_MODEL`; tambahkan `EMBEDDING_PROVIDER` hanya saat benar-benar pindah) | Menulis nama model langsung di kode |
| Nama model disimpan di metadata koleksi dan dicek setiap request | Diam-diam memakai indeks lama dengan model baru |
| Indexing hanya lewat **satu skrip** | Indexing tersebar di notebook dan backend |
| Retrieval memakai **top-k** | Memakai ambang skor tetap (mis. "> 0,75"), karena skala skor tiap model berbeda |

Yang wajib dikerjakan saat pindah:

1. **Indexing ulang seluruh koleksi.** Vektor Gemini (3.072 angka) dan BGE-M3 (1.024 angka) tidak bisa dicampur.
2. **Siapkan server embedding BGE-M3** di luar Render, misalnya Hugging Face Space, karena Render gratis tidak cukup RAM.
3. **Ulangi uji retrieval** di 8.5.

Bagian retrieval, prompt, Gemini, validasi dan frontend **tidak perlu diubah**.

---

## Referensi

- [Gemini 3.5 Flash-Lite — Gemini API](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite.md.txt)
- [Gemini Embedding — Google Developers Blog](https://developers.googleblog.com/en/gemini-embedding-available-gemini-api/)
- [Render — Deploy for Free](https://render.com/docs/free)
- Permenkes No. 41 Tahun 2014 tentang Pedoman Gizi Seimbang (`2014permenkes041.pdf`)
- Permenkes No. 28 Tahun 2019 tentang Angka Kecukupan Gizi (`2019permenkes028.pdf`)
