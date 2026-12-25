# Cara Menjalankan Paket Data & Mock Server

**Proyek Akhir Mata Kuliah Sistem Paralel & Komputasi Terdistribusi**

Panduan ini menjelaskan cara menjalankan `download_verified_datasets.py` dan `mock_server.py` di Antigravity IDE (atau VS Code / terminal biasa; langkahnya sama).

| Siapa | Yang dijalankan | Kapan |
| --- | --- | --- |
| Dosen | `freeze` — mengunduh, membangkitkan, dan membekukan data | Sekali, sebelum proyek dimulai |
| Mahasiswa | `verify` — memastikan data yang diterima identik | Hari ke-1 |
| Mahasiswa Topik D | `mock_server.py` — server lokal untuk eksperimen scraper | Selama eksperimen |

---

## 1. Persiapan (Dosen dan Mahasiswa)

### 1.1 Isi folder

Taruh semua file berikut dalam **satu folder yang sama**:

```text
paket_data/
├── download_verified_datasets.py
├── mock_server.py
├── CARA_MENJALANKAN.md
└── verified/                 <- dibuat oleh freeze (dosen) / diterima dari dosen (mahasiswa)
```

### 1.2 Buka folder dan terminal di Antigravity IDE

1. **File → Open Folder**, pilih folder `paket_data`.
2. **Terminal → New Terminal** (atau tekan `` Ctrl+` ``). Terminal terbuka di bagian bawah, sudah berada di folder `paket_data`.

Semua perintah di panduan ini diketik di terminal tersebut.

### 1.3 Pastikan Python terpasang (versi 3.11 atau lebih baru)

```bash
python --version
```

- Di macOS/Linux, pakai `python3` sebagai ganti `python` bila `python` tidak dikenali.
- Di Windows, bila `python` tidak dikenali, coba `py --version`, atau instal Python dari python.org dengan mencentang **Add python.exe to PATH**.

### 1.4 Buat virtual environment dan instal pustaka (cukup sekali)

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install numpy pandas aiohttp yfinance
```

Bila muncul pesan bahwa skrip tidak boleh dijalankan, ketik dulu:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

lalu ulangi baris `Activate.ps1`.

**macOS / Linux / WSL2:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install numpy pandas aiohttp yfinance
```

Setelah aktif, awal baris terminal menampilkan `(.venv)`. Setiap kali membuka terminal baru, aktifkan lagi dengan baris `Activate.ps1` / `source` di atas.

Mahasiswa yang hanya menjalankan `verify` cukup menginstal `numpy pandas`. Mahasiswa Topik D perlu `aiohttp` untuk mock server.

---

## 2. Untuk Dosen: Membekukan Data (`freeze`)

`freeze` butuh koneksi internet (GitHub untuk SmSA, Yahoo Finance untuk harga saham).

### 2.1 Jalankan per topik (disarankan)

```bash
python download_verified_datasets.py freeze --topik A
python download_verified_datasets.py freeze --topik B
python download_verified_datasets.py freeze --topik C
python download_verified_datasets.py freeze --topik D
```

Atau sekaligus:

```bash
python download_verified_datasets.py freeze --topik all --kontak email.dosen@kampus.ac.id
```

Menjalankan per topik memudahkan melacak bila ada yang gagal. Hasil disimpan di folder `verified/` (total sekitar 230 MB).

### 2.2 Opsi tambahan

| Kebutuhan | Tambahkan pada perintah |
| --- | --- |
| Memakai file RadioML asli (Topik A) | `--radioml RML2016.10a_dict.pkl` |
| Memakai data evaluasi kampus yang sudah dianonimkan (Topik B) | `--data-kampus evaluasi_anonim.csv` |
| Mengganti ukuran data benchmark (Topik B) | `--sizes-b 10000,100000,500000` |
| Yahoo Finance gagal / kena rate limit (Topik C) | `--harga-csv harga_lq45.csv` |
| Mengganti daftar saham (Topik C) | `--tickers BBCA.JK,BBRI.JK,...` |
| Mengganti periode harga (Topik C) | `--start 2023-01-01 --end 2026-01-01` |
| Mengambil snapshot BMKG & OpenLibrary (Topik D) | `--snapshot-api --kontak email.dosen@kampus.ac.id` |
| Membekukan ulang topik yang sudah ada | `--force` |

Contoh:

```bash
python download_verified_datasets.py freeze --topik B --data-kampus evaluasi_anonim.csv
python download_verified_datasets.py freeze --topik C --harga-csv harga_lq45.csv --force
```

**Format `--harga-csv`:** kolom pertama tanggal, kolom berikutnya satu kolom per ticker dengan nama persis seperti di `--tickers`.

**Data kampus:** skrip menolak file yang punya kolom seperti `nama`, `nim`, `email`, `telp`, atau teks yang mengandung email, nomor HP, atau deret angka panjang. Pemeriksaan otomatis ini hanya mendeteksi pola umum; tetap periksa manual sebelum dibagikan. File yang lolos disimpan di `verified/topik_b/private/` dan hanya dibagikan secara terbatas.

### 2.3 Periksa hasilnya

```bash
python download_verified_datasets.py verify --topik all
```

Harus muncul:

```text
Ringkasan: A=LOLOS, B=LOLOS, C=LOLOS, D=LOLOS
```

### 2.4 Bagikan ke mahasiswa

Kompres dan bagikan:

- folder `verified/` (tanpa subfolder `topik_b/private/`, kecuali untuk kelompok Topik B yang sudah mendapat izin),
- `download_verified_datasets.py`,
- `mock_server.py`,
- `CARA_MENJALANKAN.md`.

---

## 3. Untuk Mahasiswa: Verifikasi Data (`verify`) pada Hari ke-1

1. Ekstrak paket dari dosen ke satu folder, buka di Antigravity IDE (Bagian 1.2), aktifkan venv (Bagian 1.4).
2. Jalankan:

   ```bash
   python download_verified_datasets.py verify --topik all
   ```

   Atau hanya topik kelompok kalian, misalnya:

   ```bash
   python download_verified_datasets.py verify --topik C
   ```

3. Bila folder `verified/` tidak berada di samping skrip:

   ```bash
   python download_verified_datasets.py verify --topik all --out path/ke/verified
   ```

**Arti hasil:**

| Tanda | Arti | Tindakan |
| --- | --- | --- |
| `[OK]` | File identik dengan yang dibekukan dosen | Lanjut |
| `[LEWAT]` | File opsional atau berdistribusi terbatas tidak ada | Normal, kecuali kalian memang seharusnya menerimanya |
| `[GAGAL]` | File hilang atau isinya berbeda | Ekstrak ulang paket dari dosen; jangan dipakai untuk eksperimen |

`verify` tidak butuh internet. Jangan mengunduh ulang data sendiri: hash tidak akan cocok dan hasil kelompok tidak bisa dibandingkan.

**Topik A dengan RadioML asli:** unduh `RML2016.10a_dict.pkl` dari sumber resmi DeepSig, letakkan di `verified/topik_a/`, lalu jalankan `verify --topik A`. Buka file itu dengan `pickle` **hanya** bila hasilnya `[OK]`.

---

## 4. Untuk Mahasiswa Topik D: Menjalankan Mock Server

### 4.1 Jalankan server

Buka terminal pertama, aktifkan venv, lalu:

```bash
python mock_server.py --records 20000 --seed 2026 --latency-ms 100 --jitter-ms 20 --error-rate 0.01
```

Nilai `--records` dan `--seed` harus sama dengan `verified/topik_d/mock_server_config.json` supaya ID-nya cocok dengan `mock_reference_ids.txt`. Biarkan terminal ini terbuka; hentikan server dengan `Ctrl+C`.

### 4.2 Cek dari terminal kedua

Buka terminal baru (**Terminal → New Terminal**):

```bash
curl http://127.0.0.1:8080/health
curl "http://127.0.0.1:8080/ids?offset=0&limit=5"
```

Di PowerShell, pakai `curl.exe` sebagai ganti `curl`.

| Endpoint | Isi |
| --- | --- |
| `GET /health` | Status dan konfigurasi server |
| `GET /ids?offset=0&limit=1000` | Daftar ID record, berhalaman (maks. 5000 per halaman) |
| `GET /items/{id}` | Satu record JSON |
| `GET /stats` | Jumlah request, sukses, 429, 5xx, 404 per proses |

Respons yang perlu ditangani scraper:

- `429`: rate limit. Tunggu sesuai header `Retry-After` (detik) atau `X-Retry-After-Ms` (milidetik), lalu ulangi.
- `500` / `503`: error buatan. Ulangi dengan *exponential backoff*.
- `404`: ID tidak ada. Jangan diulang.

### 4.3 Variasi untuk eksperimen

| Skenario | Opsi |
| --- | --- |
| Latensi server | `--latency-ms 50` / `100` / `200`, `--jitter-ms 20` |
| Server yang tidak stabil | `--error-rate 0.05` |
| Rate limit | `--rate-limit 500` (request/detik **per proses**) |
| Server multi-proses (hanya Linux/WSL2) | `--processes 4` |
| Diakses dari laptop lain (jaringan privat kelompok) | `--host 192.168.1.10` (IP laptop server) |

Jangan memakai `--host 0.0.0.0` di Wi-Fi kampus atau jaringan publik. Laporkan semua opsi yang dipakai di paper.

---

## 5. Pemecahan Masalah

| Masalah | Solusi |
| --- | --- |
| `python` tidak dikenali | Pakai `python3` (macOS/Linux) atau `py` (Windows), atau instal ulang Python dengan opsi *Add to PATH* |
| `ModuleNotFoundError: numpy` / `aiohttp` | venv belum aktif atau pustaka belum diinstal; ulangi Bagian 1.4 |
| `UnicodeEncodeError` di Windows | Ketik `$env:PYTHONUTF8=1` di PowerShell, lalu jalankan ulang |
| `... sudah berisi data. Pakai --force` | Topik itu sudah pernah dibekukan. Tambahkan `--force` bila memang ingin mengulang; data lama tetap aman bila proses baru gagal |
| Topik B: `Split ... SmSA tidak bisa diunduh` | Periksa koneksi internet / akses ke GitHub, lalu ulangi |
| Topik C: `yfinance tidak mengembalikan data` | Yahoo sedang membatasi akses. Coba lagi nanti, atau pakai `--harga-csv` |
| Topik C: berhenti karena lonjakan harga | Periksa tanggal dan ticker yang dilaporkan (aksi korporasi?). Ganti ticker, atau ulangi dengan `--izinkan-lonjakan` bila sudah diperiksa |
| Topik D: `--snapshot-api butuh --kontak` | Tambahkan `--kontak email.anda@kampus.ac.id` |
| Mock server: `address already in use` | Server lain masih berjalan di port itu. Hentikan dengan `Ctrl+C`, atau pakai `--port 8081` |
| Mock server: `--processes > 1 hanya didukung di Linux/WSL2` | Di Windows, pakai `--processes 1` atau jalankan di WSL2 |
| `verify` menampilkan `[GAGAL]` | Jangan dipakai. Ekstrak ulang paket dari dosen; bila tetap gagal, laporkan ke dosen |
| Terminal agent Antigravity diam tanpa output | Jalankan perintah langsung di terminal (Bagian 1.2), bukan lewat agent |

---

## 6. Ringkasan Perintah

```bash
# Dosen (sekali)
python download_verified_datasets.py freeze --topik all --kontak email.dosen@kampus.ac.id
python download_verified_datasets.py verify --topik all

# Mahasiswa (Hari ke-1)
python download_verified_datasets.py verify --topik all

# Mahasiswa Topik D (selama eksperimen)
python mock_server.py --records 20000 --seed 2026 --latency-ms 100 --jitter-ms 20 --error-rate 0.01

# Bantuan lengkap semua opsi
python download_verified_datasets.py freeze --help
python mock_server.py --help
```
