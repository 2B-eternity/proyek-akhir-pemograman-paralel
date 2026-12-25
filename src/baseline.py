"""Baseline sekuensial (1 thread) dan utilitas data untuk Topik A."""

from __future__ import annotations

import os

# Kunci thread BLAS/OpenMP sebelum mengimpor NumPy (untuk baseline 1 thread).
for _var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ.setdefault(_var, "1")

from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data" / "verified" / "topik_a"
SIZES_DEFAULT = (10_000, 100_000, 1_000_000, 10_000_000)
REL_ERR_THRESHOLD = 1e-4


def load_topik_a_data(data_dir: Path = DATA_DIR) -> tuple[np.ndarray, np.ndarray]:
    """Muat aliran I/Q 10M complex64 dan 1 template frame QPSK SNR 18 dB (panjang 128)."""
    stream_path = data_dir / "iq_stream_10M_complex64.npy"
    frames_path = data_dir / "frames_sintetis_N2x128.npz"

    if not stream_path.is_file() or not frames_path.is_file():
        raise FileNotFoundError(
            f"Data Topik A tidak lengkap di {data_dir}. "
            "Pastikan iq_stream_10M_complex64.npy dan frames_sintetis_N2x128.npz tersedia."
        )

    stream = np.ascontiguousarray(np.load(stream_path), dtype=np.complex64)
    frames = np.load(frames_path)
    idx = np.where((frames["mod"] == "QPSK") & (frames["snr"] == 18))[0][0]
    template = np.ascontiguousarray(
        frames["X"][idx, 0] + 1j * frames["X"][idx, 1], dtype=np.complex64
    )
    return stream, template


def normalized_rel_error(ref: np.ndarray, candidate: np.ndarray) -> float:
    """Error relatif ternormalisasi ||a - b||_2 / ||a||_2 dalam presisi complex128."""
    a = np.asarray(ref, dtype=np.complex128)
    b = np.asarray(candidate, dtype=np.complex128)
    denom = np.linalg.norm(a)
    if denom == 0.0:
        return float(np.linalg.norm(a - b))
    return float(np.linalg.norm(a - b) / denom)


def fft_seq(x: np.ndarray) -> np.ndarray:
    """FFT sekuensial 1 thread menggunakan numpy.fft.fft."""
    x_c = np.ascontiguousarray(x, dtype=np.complex64)
    with threadpool_limits(limits=1, user_api="blas"):
        return np.asarray(np.fft.fft(x_c), dtype=np.complex64)


def corr_seq(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Korelasi / matched filter valid 1 thread: sum_n x[k+n] * conj(h[n])."""
    x_c = np.ascontiguousarray(x, dtype=np.complex64)
    h_c = np.ascontiguousarray(h, dtype=np.complex64)
    with threadpool_limits(limits=1, user_api="blas"):
        return np.asarray(np.correlate(x_c, h_c, mode="valid"), dtype=np.complex64)


if __name__ == "__main__":
    stream, template = load_topik_a_data()
    print(f"stream   : shape={stream.shape}, dtype={stream.dtype}")
    print(f"template : shape={template.shape}, dtype={template.dtype}")
    y_fft = fft_seq(stream[:10_000])
    y_corr = corr_seq(stream[:10_000], template)
    print(f"uji fft  : shape={y_fft.shape}, dtype={y_fft.dtype}")
    print(f"uji corr : shape={y_corr.shape}, dtype={y_corr.dtype}")
