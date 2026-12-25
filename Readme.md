# Topik A — Akselerasi Pemrosesan Sinyal RF (CPU Multi-Core vs. GPU)

Repositori eksperimen Proyek Akhir Mata Kuliah Sistem Paralel (Berbasis Python) yang membandingkan kinerja pemrosesan sinyal I/Q `complex64` (FFT dan korelasi/*matched filter* `M = 128`) hingga `10^7` sampel pada empat pendekatan: sekuensial (`numpy.fft`, `np.correlate`), CPU paralel (`scipy.fft` dan Numba `@njit(parallel=True)` + `prange`), serta GPU Google Colab T4 (`cupy.fft` dan kernel CUDA kustom).

## Struktur Repositori

- `src/` — kode sekuensial (`baseline.py`) dan paralel CPU (`cpu_parallel.py`)
- `tests/` — uji kriteria kebenaran (`test_correctness.py`, ambang error relatif `< 1e-4`)
- `bench/` — harness pengukuran CPU 1 perintah (`run_cpu_bench.py`) dan notebook Colab (`gpu_colab_t4.ipynb`)
- `results/` — log CSV mentah, spesifikasi JSON, skrip pembuat grafik (`plot_results.py`), dan seluruh grafik PNG
- `data/` — skrip `download_verified_datasets.py` dan `verified/topik_a/dataset_manifest.json` (data mentah `.npy`/`.npz` tidak di-commit ke Git)
- `requirements.txt`, `pyproject.toml`, `uv.lock` — penguncian versi pustaka

## Spesifikasi Lingkungan

**Mesin Lokal (CPU):**
- OS: `Windows-11-10.0.26300-SP0`
- CPU: `Intel64 Family 6 Model 183 Stepping 1, GenuineIntel` *(tambahkan nama komersial lengkap dari PowerShell)*
- Core fisik / logis: `14` fisik / `20` logis
- RAM: `27.7 GB`
- Python: `3.13.14` (`gil_aktif: true`, build standar)
- Pustaka utama: `numpy 2.5.5`, `scipy 1.18.1`, `numba 0.68.1`, `pandas 3.1.2`, `psutil 7.2.2`, `threadpoolctl 3.8.0`, `matplotlib 3.11.2`
- Mode daya & charger saat benchmark: *(isi setelah run, mis. Best Performance, charger terpasang, tidak ada thermal throttling)*

**Mesin Cloud (GPU — Google Colab T4):**
- GPU name : Tesla T4
- compute capability: 7.5
- vram: 14.56 gb
- cuda runtime : 13000
- cupy version : 14.0.1
- numpy_version": 2.4.6
- python_version": 3.13.18
- os : Linux-6.6.159+-x86_64-with-glibc2.39
- vcpu_count: 2

## Dataset & Verifikasi

Proyek ini hanya menggunakan dua berkas data sintetis ber-seed tetap `2026` dari `download_verified_datasets.py v2.0.0` (tanpa dataset opsional DeepSig RadioML 2016.10A): `iq_stream_10M_complex64.npy` dan `frames_sintetis_N2x128.npz`. Untuk memverifikasi paket data lokal secara offline:

```powershell
python data\download_verified_datasets.py verify --topik A
