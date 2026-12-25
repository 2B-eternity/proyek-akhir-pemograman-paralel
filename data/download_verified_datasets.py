#!/usr/bin/env python3
"""
Paket Data Proyek Akhir: Pembekuan (freeze) & Verifikasi (verify)
Mata Kuliah: Sistem Paralel & Komputasi Terdistribusi (Berbasis Python)

Alur kerja
----------
1. DOSEN menjalankan `freeze` SEKALI. Hasilnya folder `verified/` berisi data
   beku + `dataset_manifest.json` (SHA-256 setiap file, seed, versi pustaka,
   sumber, sitasi). Folder ini dibagikan ke mahasiswa (zip/drive).
2. MAHASISWA menjalankan `verify` pada Hari ke-1. Tidak butuh internet; hanya
   memastikan file yang diterima identik dengan yang dibekukan dosen.

Contoh (dosen)
--------------
    python download_verified_datasets.py freeze --topik all --kontak dosen@kampus.ac.id
    python download_verified_datasets.py freeze --topik A --radioml RML2016.10a_dict.pkl
    python download_verified_datasets.py freeze --topik B --data-kampus evaluasi_anonim.csv
    python download_verified_datasets.py freeze --topik C --harga-csv harga_lq45.csv
    python download_verified_datasets.py freeze --topik D --snapshot-api --kontak dosen@kampus.ac.id

Contoh (mahasiswa)
------------------
    python download_verified_datasets.py verify --topik all
    python download_verified_datasets.py verify --topik C --out path/ke/verified

Jenis data di manifest
----------------------
    "asli"      : data dari sumber resmi, tidak diubah
    "turunan"   : dihitung deterministik dari data asli (mis. parameter GBM)
    "sintetis"  : dibangkitkan dengan seed; BUKAN data dunia nyata
    "snapshot"  : salinan API publik pada waktu tertentu (isi API terus berubah)
"""

import argparse
import asyncio
import hashlib
import json
import platform
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "2.0.0"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = SCRIPT_DIR / "verified"
DEFAULT_SEED = 2026


# ==============================================================================
# UTILITAS
# ==============================================================================
def log(msg=""):
    print(msg, flush=True)


def judul(teks):
    log("\n" + "=" * 72)
    log(teks)
    log("=" * 72)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def versi_pustaka(*nama):
    hasil = {}
    for n in nama:
        try:
            mod = __import__(n)
            hasil[n] = getattr(mod, "__version__", "?")
        except ImportError:
            hasil[n] = None
    return hasil


def unduh(url: str, dest: Path, timeout=30, percobaan=3, user_agent=None):
    """Unduh ke file sementara, lalu rename. Gagal = exception (tidak diam-diam)."""
    headers = {"User-Agent": user_agent or f"ParallelSystemsCourse-DataFreeze/{__version__}"}
    err = None
    for i in range(percobaan):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp, \
                    tempfile.NamedTemporaryFile(delete=False, dir=dest.parent, suffix=".part") as tmp:
                shutil.copyfileobj(resp, tmp)
                tmp_path = Path(tmp.name)
            tmp_path.replace(dest)
            return
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = e
            if isinstance(e, urllib.error.HTTPError) and e.code == 404:
                break
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"Gagal mengunduh {url}: {err}")


class Manifest:
    def __init__(self, topik_dir: Path, topik: str, judul_topik: str, seed: int):
        self.dir = topik_dir
        self.data = {
            "schema": 2,
            "topik": topik,
            "judul": judul_topik,
            "dibuat_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "script_version": __version__,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "pustaka": versi_pustaka("numpy", "pandas"),
            "seed": seed,
            "sumber": [],
            "sitasi": [],
            "catatan": [],
            "files": {},
            "external_files": {},
        }

    def tambah_file(self, path: Path, jenis: str, keterangan: str, distribusi="umum"):
        rel = path.relative_to(self.dir).as_posix()
        self.data["files"][rel] = {
            "sha256": sha256_file(path), "bytes": path.stat().st_size,
            "jenis": jenis, "distribusi": distribusi, "keterangan": keterangan,
        }
        log(f"   [OK] {rel}  ({path.stat().st_size / 1e6:.2f} MB, {jenis})")

    def simpan(self):
        p = self.dir / "dataset_manifest.json"
        p.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        selesaikan_dir(self.dir)
        log(f"   [OK] Manifest: {self.dir.parent / self.dir.name[1:-4] / p.name}")


def siapkan_dir(out: Path, nama: str, force: bool) -> Path:
    """Data ditulis ke folder sementara; folder lama baru diganti bila freeze berhasil."""
    final = out / nama
    if final.exists() and any(final.iterdir()) and not force:
        sys.exit(f"[GAGAL] {final} sudah berisi data. Pakai --force untuk membekukan ulang.")
    tmp = out / f".{nama}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    return tmp


def selesaikan_dir(tmp: Path):
    final = tmp.parent / tmp.name[1:-4]
    if final.exists():
        shutil.rmtree(final)
    tmp.rename(final)


def tulis_gitignore(out: Path):
    """Folder data tidak boleh masuk Git; hanya manifest yang boleh."""
    out.mkdir(parents=True, exist_ok=True)
    (out / ".gitignore").write_text(
        "# Data tidak di-commit. Hanya manifest yang boleh masuk repositori.\n"
        "*\n!*/\n!.gitignore\n!**/dataset_manifest.json\n", encoding="utf-8")


def tulis_csv(df: pd.DataFrame, path: Path, **kw):
    df.to_csv(path, index=False, lineterminator="\n", **kw)


# ==============================================================================
# TOPIK A: SINYAL RF I/Q
# ==============================================================================
MODULASI_A = {
    "BPSK": np.array([1, -1], dtype=np.complex128),
    "QPSK": np.exp(1j * (np.pi / 4 + np.pi / 2 * np.arange(4))),
    "8PSK": np.exp(1j * 2 * np.pi * np.arange(8) / 8),
    "QAM16": np.array([complex(i, q) for i in (-3, -1, 1, 3) for q in (-3, -1, 1, 3)]),
    "QAM64": np.array([complex(i, q) for i in range(-7, 8, 2) for q in range(-7, 8, 2)]),
}


def _bangkitkan_baseband(rng, konst, n_sampel, sps, snr_db, cfo=0.0, fase=0.0):
    """Simbol acak -> pulsa persegi (sps sampel/simbol) -> CFO & fase -> AWGN. Daya sinyal = 1."""
    konst = konst / np.sqrt(np.mean(np.abs(konst) ** 2))
    n_sym = -(-n_sampel // sps)
    sym = konst[rng.integers(0, len(konst), n_sym)]
    x = np.repeat(sym, sps)[:n_sampel]
    if cfo or fase:
        x = x * np.exp(1j * (2 * np.pi * cfo * np.arange(n_sampel) + fase))
    sigma = np.sqrt(10 ** (-snr_db / 10) / 2)
    noise = rng.normal(0, sigma, n_sampel) + 1j * rng.normal(0, sigma, n_sampel)
    return (x + noise).astype(np.complex64)


def freeze_topik_a(args):
    judul("TOPIK A: Sinyal RF I/Q (CPU multi-core vs. GPU)")
    d = siapkan_dir(args.out, "topik_a", args.force)
    m = Manifest(d, "A", "Akselerasi Pemrosesan Sinyal RF Hibrida CPU vs GPU", args.seed)
    rng = np.random.default_rng(args.seed)

    # 1) Frame berlabel berformat (N, 2, 128) ala RadioML, tetapi SINTETIS.
    snrs = [-10, -4, 0, 6, 12, 18]
    n_per = 500
    X, y_mod, y_snr = [], [], []
    for mod, konst in MODULASI_A.items():
        for snr in snrs:
            for _ in range(n_per):
                s = _bangkitkan_baseband(rng, konst, 128, 8, snr,
                                         cfo=rng.uniform(-0.01, 0.01), fase=rng.uniform(0, 2 * np.pi))
                X.append(np.stack([s.real, s.imag]))
                y_mod.append(mod)
                y_snr.append(snr)
    frames = d / "frames_sintetis_N2x128.npz"
    np.savez(frames, X=np.asarray(X, dtype=np.float32), mod=np.asarray(y_mod), snr=np.asarray(y_snr, dtype=np.int16))
    log(f"1. Frame sintetis: {len(X)} frame, {len(MODULASI_A)} modulasi x {len(snrs)} SNR")
    m.tambah_file(frames, "sintetis",
                  "Frame I/Q (N,2,128) float32: 5 modulasi linear, pulsa persegi 8 sps, CFO & fase acak, AWGN. "
                  "Kunci: X, mod, snr. Format terinspirasi RadioML, BUKAN data RadioML.")

    # 2) Aliran kontinu 10^7 sampel complex64 untuk benchmark FFT/korelasi.
    n = 10_000_000
    stream = _bangkitkan_baseband(rng, MODULASI_A["QPSK"], n, 8, 10.0)
    assert stream.shape == (n,) and stream.dtype == np.complex64 and np.isfinite(stream).all()
    sp = d / "iq_stream_10M_complex64.npy"
    np.save(sp, stream)
    log("2. Aliran kontinu: 10.000.000 sampel QPSK, SNR 10 dB")
    m.tambah_file(sp, "sintetis",
                  "Aliran I/Q kontinu QPSK, 8 sps, SNR 10 dB, complex64. Untuk benchmark ukuran 10^4..10^7: "
                  "ambil potongan awal stream[:N].")

    # 3) RadioML asli (opsional): hanya dicatat hash-nya. Tidak disalin.
    if args.radioml:
        src = Path(args.radioml)
        if not src.is_file():
            sys.exit(f"[GAGAL] File RadioML tidak ditemukan: {src}")
        log(f"3. Memeriksa RadioML asli: {src}")
        digest = sha256_file(src)
        import pickle  # hanya untuk file yang diunduh dosen dari sumber resmi
        with open(src, "rb") as f:
            rml = pickle.load(f, encoding="latin1")
        kunci = list(rml.keys())
        if not all(isinstance(k, tuple) and len(k) == 2 for k in kunci):
            sys.exit("[GAGAL] Struktur kunci RadioML tidak dikenali (harus (modulasi, snr)).")
        bentuk = {v.shape[1:] for v in rml.values()}
        if bentuk != {(2, 128)}:
            sys.exit(f"[GAGAL] Dimensi frame RadioML tidak (2,128): {bentuk}")
        n_frame = sum(v.shape[0] for v in rml.values())
        mods = sorted({k[0] for k in kunci})
        snr_r = sorted({k[1] for k in kunci})
        log(f"   -> {n_frame} frame, {len(mods)} modulasi, SNR {min(snr_r)}..{max(snr_r)} dB")
        m.data["external_files"]["RML2016.10a_dict.pkl"] = {
            "sha256": digest, "bytes": src.stat().st_size, "jenis": "asli",
            "keterangan": f"DeepSig RadioML 2016.10A: {n_frame} frame, {len(mods)} modulasi. Unduh dari sumber "
                          "resmi DeepSig, letakkan di folder topik_a/, lalu jalankan verify SEBELUM membuka "
                          "dengan pickle. Lisensi: lihat halaman DeepSig (umumnya CC BY-NC-SA 4.0).",
        }
        m.data["sumber"].append("DeepSig RadioML 2016.10A (file asli, diverifikasi dengan SHA-256)")
        m.data["sitasi"].append("T. J. O'Shea and N. West, \"Radio Machine Learning Dataset Generation with "
                                "GNU Radio,\" Proc. GNU Radio Conference, 2016.")
    else:
        log("3. RadioML asli tidak diberikan (--radioml); hanya data sintetis yang dibekukan.")

    m.data["sumber"].insert(0, f"Generator sintetis download_verified_datasets.py v{__version__}, seed {args.seed}")
    m.data["catatan"] += [
        "Data sintetis tidak boleh disitasi sebagai RadioML. Tulis di paper: 'sinyal I/Q sintetis (QPSK, AWGN)'.",
        "Frame RadioML asli adalah potongan pendek berbeda modulasi/SNR; bila dirangkai, sebut 'rangkaian "
        "untuk keperluan benchmark'.",
        "Jangan membuka file pickle dari mirror sebelum SHA-256 cocok dengan manifest (pickle bisa menjalankan kode).",
    ]
    m.simpan()


# ==============================================================================
# TOPIK B: INDONLU SmSA + DATA EVALUASI
# ==============================================================================
SMSA_BASE = "https://raw.githubusercontent.com/IndoNLP/indonlu/master/dataset/smsa_doc-sentiment-prosa"
SMSA_FILES = {
    "train": ["train_preprocess.tsv"],
    "valid": ["valid_preprocess.tsv"],
    "test": ["test_preprocess.tsv", "test_preprocess_masked_label.tsv"],
}
SMSA_EXPECTED = {"train": 11000, "valid": 1260, "test": 500}
LABEL_SMSA = {"positive", "neutral", "negative"}
KOLOM_TERLARANG = re.compile(r"(^|_)(nim|npm|nama|name|email|e_mail|telp|telepon|phone|hp|wa|alamat|"
                             r"address|dosen|lecturer|nik|ktp)($|_)", re.I)
POLA_IDENTITAS = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "telepon": re.compile(r"(\+62|\b0)8\d{7,11}\b"),
    "deret angka >= 8 digit (NIM/NIK?)": re.compile(r"\b\d{8,}\b"),
}
JURUSAN = ["Teknik Informatika", "Sistem Informasi", "Teknik Elektro"]


def cek_anonimisasi(df: pd.DataFrame) -> list:
    masalah = []
    for c in df.columns:
        norm = re.sub(r"\W+", "_", str(c).strip().lower())
        if KOLOM_TERLARANG.search(norm):
            masalah.append(f"kolom '{c}' tampak berisi identitas")
    for c in df.select_dtypes(include="object").columns:
        teks = df[c].dropna().astype(str)
        for nama, pola in POLA_IDENTITAS.items():
            n = int(teks.str.contains(pola).sum())
            if n:
                masalah.append(f"kolom '{c}': {n} baris mengandung pola {nama}")
    return masalah


def _baris_evaluasi(rng, pool: pd.DataFrame, n: int, semester=True) -> pd.DataFrame:
    idx = rng.integers(0, len(pool), size=n)
    df = pd.DataFrame({
        "responden_id": np.arange(1, n + 1),
        "jurusan": rng.choice(JURUSAN, size=n),
    })
    if semester:
        df["semester"] = rng.choice(["Ganjil 2025/2026", "Genap 2025/2026"], size=n)
    df["skor_materi"] = rng.integers(1, 6, size=n)
    df["skor_penyampaian"] = rng.integers(1, 6, size=n)
    df["komentar_terbuka"] = pool["teks"].to_numpy()[idx]
    df["label_sentimen"] = pool["label"].to_numpy()[idx]
    return df


def freeze_topik_b(args):
    judul("TOPIK B: IndoNLU SmSA & Data Evaluasi Institusi")
    d = siapkan_dir(args.out, "topik_b", args.force)
    m = Manifest(d, "B", "Pipeline ETL & Analisis Sentimen Paralel", args.seed)
    rng = np.random.default_rng(args.seed)

    # 1) Unduh SmSA resmi; kegagalan = berhenti.
    log("1. Mengunduh IndoNLU SmSA (GitHub IndoNLP)...")
    splits = {}
    for split, kandidat in SMSA_FILES.items():
        dest = d / f"smsa_{split}.tsv"
        terakhir = None
        for nama in kandidat:
            try:
                unduh(f"{SMSA_BASE}/{nama}", dest)
                terakhir = nama
                break
            except RuntimeError as e:
                log(f"   - {nama}: {e}")
        if terakhir is None:
            sys.exit(f"[GAGAL] Split '{split}' SmSA tidak bisa diunduh. Periksa koneksi/URL.")
        df = pd.read_csv(dest, sep="\t", names=["teks", "label"], quoting=3, dtype=str)
        labels = set(df["label"].dropna().unique())
        berlabel = labels <= LABEL_SMSA
        if split != "test" and not berlabel:
            sys.exit(f"[GAGAL] Label split {split} tidak valid: {labels - LABEL_SMSA}")
        if len(df) != SMSA_EXPECTED[split]:
            log(f"   [PERINGATAN] {split}: {len(df)} baris (paper IndoNLU: {SMSA_EXPECTED[split]})")
        splits[split] = df
        m.tambah_file(dest, "asli", f"IndoNLU SmSA split {split} (sumber: {terakhir}); "
                                    f"{'berlabel' if berlabel else 'LABEL DISAMARKAN'}")
        m.data["sumber"].append(f"{SMSA_BASE}/{terakhir}")
        if split == "test" and not berlabel:
            m.data["catatan"].append("Split test berlabel tidak tersedia; akurasi dievaluasi pada split valid.")

    # 2) Pool augmentasi = train + valid saja (test TIDAK dipakai, mencegah kebocoran).
    pool = pd.concat([splits["train"], splits["valid"]], ignore_index=True).dropna()
    log(f"2. Pool augmentasi: {len(pool)} baris (train+valid; test dikeluarkan)")

    # 3) Data evaluasi 685 baris: asli-teranonimkan (opsional) + versi sintetis (selalu).
    if args.data_kampus:
        src = Path(args.data_kampus)
        if not src.is_file():
            sys.exit(f"[GAGAL] File data kampus tidak ditemukan: {src}")
        df_k = pd.read_csv(src)
        masalah = cek_anonimisasi(df_k)
        if masalah:
            log("[GAGAL] Data kampus belum teranonimkan:")
            for x in masalah:
                log(f"   - {x}")
            sys.exit("Hapus/samarkan kolom & teks di atas, lalu jalankan ulang.")
        priv = d / "private"
        priv.mkdir()
        (priv / ".gitignore").write_text("*\n", encoding="utf-8")
        dest = priv / "evaluasi_institusi_anonim.csv"
        tulis_csv(df_k, dest)
        log(f"3a. Data institusi lolos cek anonimisasi otomatis: {len(df_k)} baris, {df_k.shape[1]} kolom")
        m.tambah_file(dest, "asli", "Data evaluasi institusi teranonimkan. JANGAN diunggah ke repositori, "
                                    "cloud pribadi, atau layanan AI.", distribusi="terbatas")
        m.data["catatan"].append("Cek anonimisasi otomatis hanya mendeteksi pola umum; dosen tetap wajib "
                                 "memeriksa manual sebelum distribusi.")
    df_s = _baris_evaluasi(rng, pool, 685)
    dest = d / "evaluasi_sintetis_685.csv"
    tulis_csv(df_s, dest)
    log("3b. Data evaluasi SINTETIS 685 baris (struktur tiruan, aman untuk repositori)")
    m.tambah_file(dest, "sintetis", "Tiruan struktur data evaluasi: skor acak + komentar dari pool SmSA. "
                                    "Bukan data institusi.")

    # 4) Data uji skalabilitas berbagai ukuran.
    log("4. Data uji skalabilitas:")
    for n in args.sizes_b:
        df_n = _baris_evaluasi(rng, pool, n, semester=False)
        dest = d / f"evaluasi_benchmark_{n}.csv"
        tulis_csv(df_n, dest)
        m.tambah_file(dest, "sintetis", f"{n} baris; komentar & label diambil acak (dengan pengembalian) dari "
                                        "train+valid SmSA. Hanya untuk uji performa, bukan evaluasi akurasi.")

    m.data["pustaka"]["urllib"] = "stdlib"
    m.data["sitasi"].append("B. Wilie et al., \"IndoNLU: Benchmark and Resources for Evaluating Indonesian "
                            "Natural Language Understanding,\" Proc. AACL-IJCNLP, 2020.")
    m.data["catatan"] += [
        "Akurasi sentimen dievaluasi HANYA pada smsa_test.tsv asli.",
        "Data benchmark berisi duplikat kalimat (sampling dengan pengembalian); jangan dipakai untuk melatih "
        "lalu menguji model.",
    ]
    m.simpan()


# ==============================================================================
# TOPIK C: HARGA SAHAM LQ45
# ==============================================================================
TICKERS_DEFAULT = ["BBCA.JK", "BBRI.JK", "BMRI.JK", "BBNI.JK", "TLKM.JK",
                   "ASII.JK", "UNTR.JK", "ICBP.JK", "INDF.JK", "KLBF.JK"]


def _ambil_yfinance(tickers, start, end):
    try:
        import yfinance as yf
    except ImportError:
        sys.exit("[GAGAL] Pustaka 'yfinance' belum terpasang: pip install yfinance  "
                 "(atau pakai --harga-csv untuk sumber lain)")
    raw = yf.download(tickers, start=start, end=end, auto_adjust=True, actions=False,
                      progress=False, threads=False)
    if raw is None or raw.empty:
        sys.exit("[GAGAL] yfinance tidak mengembalikan data (rate limit/koneksi). Coba lagi nanti "
                 "atau pakai --harga-csv.")
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
    if isinstance(close, pd.Series):
        close = close.to_frame(tickers[0])
    return close, {"yfinance": getattr(yf, "__version__", "?"), "auto_adjust": True}


def freeze_topik_c(args):
    judul("TOPIK C: Harga Penutupan Harian Saham (Monte Carlo VaR)")
    d = siapkan_dir(args.out, "topik_c", args.force)
    m = Manifest(d, "C", "Simulasi Monte Carlo Terdistribusi (Value at Risk)", args.seed)
    tickers = args.tickers

    if args.harga_csv:
        log(f"1. Membaca harga dari file: {args.harga_csv}")
        close = pd.read_csv(args.harga_csv, index_col=0, parse_dates=True)
        hilang = [t for t in tickers if t not in close.columns]
        if hilang:
            sys.exit(f"[GAGAL] Kolom ticker tidak ada di CSV: {hilang}")
        close = close[tickers]
        info = {"sumber_file": Path(args.harga_csv).name}
        m.data["sumber"].append(f"File harga yang diberikan dosen: {Path(args.harga_csv).name}")
    else:
        log(f"1. Mengunduh via yfinance ({args.start} s.d. {args.end}, auto_adjust=True)...")
        close, info = _ambil_yfinance(tickers, args.start, args.end)
        close = close[[t for t in tickers if t in close.columns]]
        m.data["sumber"].append("Yahoo Finance via yfinance (bukan API resmi), harga disesuaikan dividen/split")
    m.data["pustaka"].update(info)

    close = close.sort_index()
    close.index = pd.to_datetime(close.index).tz_localize(None)
    n_awal = len(close)
    close = close.dropna(how="any")
    log(f"   -> {len(close)} hari bursa lengkap (dari {n_awal}), {close.shape[1]} emiten")
    if close.shape[1] != len(tickers):
        sys.exit(f"[GAGAL] Tidak semua ticker tersedia: ada {list(close.columns)}")
    if len(close) < 250:
        sys.exit(f"[GAGAL] Hari bursa terlalu sedikit ({len(close)}).")
    if not (close > 0).all().all():
        sys.exit("[GAGAL] Ada harga <= 0.")

    # Cek lonjakan (aksi korporasi/salah data) yang merusak estimasi kovarians.
    lr = np.log(close / close.shift(1)).dropna()
    lonjakan = (lr.abs() > args.batas_lonjakan).stack()
    lonjakan = lonjakan[lonjakan]
    if len(lonjakan):
        log(f"   [PERINGATAN] {len(lonjakan)} log-return harian melebihi {args.batas_lonjakan}:")
        for (tgl, tk), _ in lonjakan.head(10).items():
            log(f"      {tgl.date()}  {tk}  {lr.loc[tgl, tk]:+.3f}")
        if not args.izinkan_lonjakan:
            sys.exit("Periksa aksi korporasi/data. Ganti ticker, atau jalankan dengan --izinkan-lonjakan "
                     "bila sudah diperiksa.")

    harga = d / "harga_penutupan.csv"
    close.to_csv(harga, float_format="%.6f", index_label="tanggal", lineterminator="\n")
    m.tambah_file(harga, "asli", f"Harga penutupan harian (disesuaikan) {len(tickers)} emiten, "
                                 f"{close.index[0].date()} s.d. {close.index[-1].date()}")

    # Parameter GBM dihitung dari CSV yang sudah dibekukan (round-trip) agar konsisten.
    c2 = pd.read_csv(harga, index_col=0, parse_dates=True)
    lr = np.log(c2 / c2.shift(1)).dropna()
    mu, cov = lr.mean().to_numpy(), lr.cov().to_numpy()
    L = np.linalg.cholesky(cov)
    assert np.allclose(L @ L.T, cov)
    for nama, arr, ket in [("logreturn_mean_harian.npy", mu, "Rata-rata log-return harian per emiten"),
                           ("logreturn_cov_harian.npy", cov, "Kovarians log-return harian"),
                           ("cholesky_L.npy", L, "Faktor Cholesky bawah dari kovarians (L @ L.T = cov)")]:
        p = d / nama
        np.save(p, arr)
        m.tambah_file(p, "turunan", ket)
    (d / "tickers.json").write_text(json.dumps(tickers, indent=2), encoding="utf-8")
    m.tambah_file(d / "tickers.json", "turunan", "Urutan kolom emiten (sama dengan urutan mu/cov/L)")

    m.data["catatan"] += [
        "Mahasiswa TIDAK mengunduh ulang data harga; hash akan berbeda karena penyesuaian dividen/split.",
        "Drift GBM: mu_GBM = mean(log-return) + 0.5 * var(log-return). Jangan memakai mean log-return "
        "langsung sebagai mu GBM.",
        "Daftar ticker adalah pilihan kelompok saham berkapitalisasi besar; keanggotaan LQ45 berubah tiap "
        "periode evaluasi, sebut tanggal acuannya di paper.",
    ]
    m.simpan()


# ==============================================================================
# TOPIK D: MOCK SERVER + SNAPSHOT API PUBLIK (OPSIONAL)
# ==============================================================================
_P, _A = 99_999_989, 48_271  # HARUS sama dengan mock_server.py


def generate_ids(n_records: int, seed: int) -> list:
    b = (seed * 2_654_435_761) % _P
    return [f"ITM-{(i * _A + b) % _P:08d}" for i in range(n_records)]


BMKG_ENDPOINTS = {
    "autogempa": "https://data.bmkg.go.id/DataMKG/TEWS/autogempa.json",
    "gempaterkini": "https://data.bmkg.go.id/DataMKG/TEWS/gempaterkini.json",
    "gempadirasakan": "https://data.bmkg.go.id/DataMKG/TEWS/gempadirasakan.json",
}
OL_SUBJEK = ["parallel_computing", "distributed_systems", "computer_science", "algorithms",
             "data_structures", "artificial_intelligence", "machine_learning", "mathematics",
             "signal_processing", "telecommunications"]


async def ambil_json_sopan(urls: dict, user_agent: str, konkurensi=2, percobaan=4, timeout=20):
    """Ambil beberapa URL JSON dengan sopan: konkurensi kecil, backoff eksponensial,
    menghormati Retry-After untuk 429/503. Mengembalikan {label: data|None}."""
    import aiohttp

    sem = asyncio.Semaphore(konkurensi)
    to = aiohttp.ClientTimeout(total=timeout)

    async def satu(session, label, url):
        async with sem:
            for i in range(percobaan):
                try:
                    async with session.get(url) as r:
                        if r.status == 200:
                            return label, await r.json(content_type=None)
                        if r.status in (429, 500, 502, 503, 504):
                            ra = r.headers.get("Retry-After", "")
                            tunggu = float(ra) if ra.replace(".", "", 1).isdigit() else 0.5 * 2 ** i
                            await asyncio.sleep(min(tunggu, 30))
                            continue
                        log(f"   - {label}: HTTP {r.status} (tidak di-retry)")
                        return label, None
                except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                    if i == percobaan - 1:
                        log(f"   - {label}: {type(e).__name__}")
                    await asyncio.sleep(0.5 * 2 ** i)
            return label, None

    async with aiohttp.ClientSession(headers={"User-Agent": user_agent}, timeout=to) as s:
        hasil = await asyncio.gather(*(satu(s, k, u) for k, u in urls.items()))
    return dict(hasil)


def freeze_topik_d(args):
    judul("TOPIK D: Mock Server & Snapshot API Publik")
    d = siapkan_dir(args.out, "topik_d", args.force)
    m = Manifest(d, "D", "High-Throughput Web Scraper & Aggregator Asinkron", args.seed)

    ids = generate_ids(args.records_d, args.seed)
    try:  # cek silang dengan mock_server.py bila ada di folder yang sama
        sys.path.insert(0, str(SCRIPT_DIR))
        from mock_server import generate_ids as gen_server
        assert gen_server(args.records_d, args.seed) == ids, "ID mock_server.py tidak cocok!"
        log("1. ID referensi cocok dengan mock_server.py")
    except ImportError:
        log("1. [PERINGATAN] mock_server.py tidak ditemukan di folder skrip; cek silang dilewati.")
    assert len(set(ids)) == len(ids)
    pid = d / "mock_reference_ids.txt"
    pid.write_text("\n".join(ids) + "\n", encoding="utf-8")
    m.tambah_file(pid, "sintetis", f"{len(ids)} ID record yang disajikan mock server (seed {args.seed}). "
                                   "Dipakai untuk kriteria kebenaran: himpunan ID hasil scraping harus identik.")
    cfg = {
        "perintah": f"python mock_server.py --records {args.records_d} --seed {args.seed} "
                    "--latency-ms 100 --jitter-ms 20 --error-rate 0.01",
        "records": args.records_d, "seed": args.seed,
        "endpoint": {"daftar_id": "GET /ids?offset=0&limit=1000", "record": "GET /items/{id}",
                     "status": "GET /health", "statistik": "GET /stats"},
        "base_url_contoh": "http://127.0.0.1:8080",
    }
    pc = d / "mock_server_config.json"
    pc.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    m.tambah_file(pc, "sintetis", "Parameter mock server yang cocok dengan mock_reference_ids.txt")
    m.data["sumber"].append(f"mock_server.py (seed {args.seed}, {args.records_d} record)")

    if args.snapshot_api:
        if not args.kontak:
            sys.exit("[GAGAL] --snapshot-api butuh --kontak <email> untuk header User-Agent.")
        ua = f"ParallelSystemsCourse-DataFreeze/{__version__} (kontak: {args.kontak})"
        urls = dict(BMKG_ENDPOINTS)
        urls.update({f"ol_{s}": f"https://openlibrary.org/subjects/{s}.json?limit=100" for s in OL_SUBJEK})
        log(f"2. Snapshot sekali jalan {len(urls)} endpoint publik (konkurensi 2)...")
        hasil = asyncio.run(ambil_json_sopan(urls, ua))
        waktu = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        bmkg = {k: v for k, v in hasil.items() if k in BMKG_ENDPOINTS and v is not None}
        if bmkg:
            p = d / "snapshot_bmkg_tews.json"
            p.write_text(json.dumps({"diambil_utc": waktu, "data": bmkg}, indent=2, ensure_ascii=False),
                         encoding="utf-8")
            m.tambah_file(p, "snapshot", f"Snapshot {len(bmkg)} feed BMKG TEWS pada {waktu}")
            m.data["sumber"].append("Data Terbuka BMKG (https://data.bmkg.go.id); sumber wajib dicantumkan: BMKG")
        recs = []
        for k, v in hasil.items():
            if k.startswith("ol_") and v:
                for w in v.get("works", []):
                    recs.append({"subjek": k[3:], "key": w.get("key"), "judul": w.get("title"),
                                 "tahun_terbit": w.get("first_publish_year"),
                                 "jumlah_edisi": w.get("edition_count")})
        if recs:
            df = pd.DataFrame(recs).drop_duplicates(subset=["key"])
            p = d / "snapshot_openlibrary.csv"
            tulis_csv(df, p)
            m.tambah_file(p, "snapshot", f"Snapshot {len(df)} judul unik OpenLibrary pada {waktu}")
            m.data["sumber"].append("OpenLibrary API, Internet Archive (https://openlibrary.org/developers/api)")
        gagal = [k for k, v in hasil.items() if v is None]
        if gagal:
            log(f"   [PERINGATAN] {len(gagal)} endpoint gagal: {', '.join(gagal)}")
        m.data["pustaka"].update(versi_pustaka("aiohttp"))
    else:
        log("2. Snapshot API publik dilewati (tambahkan --snapshot-api bila perlu).")

    m.data["catatan"] += [
        "SEMUA eksperimen throughput memakai mock server, bukan API publik.",
        "API publik hanya untuk demo kecil: konkurensi <= 3, User-Agent berisi kontak, cache, patuhi syarat "
        "penggunaan & atribusi.",
    ]
    m.simpan()


# ==============================================================================
# VERIFY (MAHASISWA)
# ==============================================================================
def verify_topik(out: Path, nama: str) -> bool:
    d = out / nama
    mf = d / "dataset_manifest.json"
    log(f"\n[{nama}]")
    if not mf.is_file():
        log(f"   [GAGAL] Manifest tidak ditemukan: {mf}")
        return False
    data = json.loads(mf.read_text(encoding="utf-8"))
    ok = True
    for rel, info in data.get("files", {}).items():
        p = d / rel
        if not p.is_file():
            if info.get("distribusi") == "terbatas":
                log(f"   [LEWAT] {rel} (distribusi terbatas, tidak diterima)")
                continue
            log(f"   [GAGAL] {rel} tidak ada")
            ok = False
            continue
        if p.stat().st_size != info["bytes"] or sha256_file(p) != info["sha256"]:
            log(f"   [GAGAL] {rel} berbeda dari yang dibekukan dosen (hash tidak cocok)")
            ok = False
        else:
            log(f"   [OK]    {rel}  ({info['jenis']})")
    for rel, info in data.get("external_files", {}).items():
        p = d / rel
        if not p.is_file():
            log(f"   [LEWAT] {rel} (opsional, unduh sendiri dari sumber resmi)")
        elif sha256_file(p) != info["sha256"]:
            log(f"   [GAGAL] {rel} hash tidak cocok. JANGAN dibuka dengan pickle.")
            ok = False
        else:
            log(f"   [OK]    {rel}  (aman dibuka)")
    if nama == "topik_d" and ok:
        p = d / "mock_reference_ids.txt"
        ids = p.read_text(encoding="utf-8").split()
        if generate_ids(len(ids), data["seed"]) != ids:
            log("   [GAGAL] ID referensi tidak bisa dibangkitkan ulang dari seed")
            ok = False
    if data.get("script_version") != __version__:
        log(f"   [INFO] Dibekukan dengan skrip v{data.get('script_version')}, diverifikasi dengan v{__version__}")
    return ok


# ==============================================================================
# MAIN
# ==============================================================================
TOPIK = {"A": ("topik_a", freeze_topik_a), "B": ("topik_b", freeze_topik_b),
         "C": ("topik_c", freeze_topik_c), "D": ("topik_d", freeze_topik_d)}


def pilih_topik(s: str):
    s = s.upper()
    if s == "ALL":
        return list(TOPIK)
    hasil = [t.strip() for t in s.split(",")]
    for t in hasil:
        if t not in TOPIK:
            raise argparse.ArgumentTypeError(f"topik tidak dikenal: {t}")
    return hasil


def main():
    p = argparse.ArgumentParser(description="Pembekuan & verifikasi paket data proyek akhir Sistem Paralel")
    sub = p.add_subparsers(dest="mode", required=True)

    pf = sub.add_parser("freeze", help="(dosen) unduh/bangkitkan & bekukan data + manifest")
    pv = sub.add_parser("verify", help="(mahasiswa) verifikasi data terhadap manifest, tanpa internet")
    for sp in (pf, pv):
        sp.add_argument("--topik", type=pilih_topik, default="all", help="A, B, C, D, A,C, atau all")
        sp.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"Folder data (default {DEFAULT_OUT})")

    pf.add_argument("--seed", type=int, default=DEFAULT_SEED)
    pf.add_argument("--force", action="store_true", help="Timpa folder topik yang sudah ada")
    pf.add_argument("--kontak", help="Email kontak untuk User-Agent (wajib untuk --snapshot-api)")
    pf.add_argument("--radioml", help="(A) path RML2016.10a_dict.pkl dari sumber resmi DeepSig")
    pf.add_argument("--data-kampus", help="(B) CSV evaluasi institusi yang SUDAH dianonimkan")
    pf.add_argument("--sizes-b", type=lambda s: [int(x) for x in s.split(",")],
                    default=[10_000, 100_000, 500_000], help="(B) ukuran data benchmark, mis. 10000,100000,500000")
    pf.add_argument("--harga-csv", help="(C) CSV harga (kolom pertama tanggal, kolom lain ticker) sebagai "
                                        "pengganti yfinance")
    pf.add_argument("--tickers", type=lambda s: [x.strip() for x in s.split(",")], default=TICKERS_DEFAULT)
    pf.add_argument("--start", default="2023-01-01")
    pf.add_argument("--end", default="2026-01-01")
    pf.add_argument("--batas-lonjakan", type=float, default=0.25,
                    help="(C) |log-return harian| di atas nilai ini dianggap lonjakan mencurigakan")
    pf.add_argument("--izinkan-lonjakan", action="store_true")
    pf.add_argument("--records-d", type=int, default=20_000, help="(D) jumlah record mock server")
    pf.add_argument("--snapshot-api", action="store_true", help="(D) ambil snapshot sopan BMKG & OpenLibrary")

    args = p.parse_args()
    topik = args.topik if isinstance(args.topik, list) else pilih_topik(args.topik)
    args.out = args.out.resolve()
    t0 = time.perf_counter()

    if args.mode == "freeze":
        log(f"FREEZE v{__version__} -> {args.out}")
        tulis_gitignore(args.out)
        for t in topik:
            try:
                TOPIK[t][1](args)
            finally:
                tmp = args.out / f".{TOPIK[t][0]}.tmp"
                if tmp.exists():  # freeze gagal: buang data setengah jadi, folder lama tetap utuh
                    shutil.rmtree(tmp)
        log(f"\nSELESAI dalam {time.perf_counter() - t0:.1f} detik. Bagikan folder: {args.out}")
        log("Mahasiswa memverifikasi dengan: python download_verified_datasets.py verify --topik all")
    else:
        log(f"VERIFY v{__version__} <- {args.out}")
        hasil = {t: verify_topik(args.out, TOPIK[t][0]) for t in topik}
        log("\nRingkasan: " + ", ".join(f"{t}={'LOLOS' if v else 'GAGAL'}" for t, v in hasil.items()))
        sys.exit(0 if all(hasil.values()) else 1)


if __name__ == "__main__":
    main()
