"""Implementasi paralel CPU Topik A: scipy.fft (workers=p) dan Numba prange."""

from __future__ import annotations

import os

# Kunci BLAS ke 1 thread agar tidak terjadi oversubscription.
for _var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")

import numba
from numba import njit, prange
import numpy as np
from scipy import fft as sp_fft
from threadpoolctl import threadpool_limits


@njit(parallel=True, fastmath=False)
def _correlate_valid_f32_numba(
    x_f: np.ndarray, h_f: np.ndarray, out_f: np.ndarray, out_len: int, m: int
) -> None:
    """Korelasi valid complex64: out[k] = sum_{n=0}^{m-1} x[k+n] * conj(h[n])."""
    for k in prange(out_len):
        sum_re = np.float32(0.0)
        sum_im = np.float32(0.0)
        for n in range(m):
            xi = 2 * (k + n)
            hi = 2 * n
            xr = x_f[xi]
            xim = x_f[xi + 1]
            hr = h_f[hi]
            him = h_f[hi + 1]
            # (xr + j*xim) * (hr - j*him)
            sum_re += xr * hr + xim * him
            sum_im += xim * hr - xr * him
        oi = 2 * k
        out_f[oi] = sum_re
        out_f[oi + 1] = sum_im


def fft_scipy_parallel(x: np.ndarray, workers: int) -> np.ndarray:
    """FFT paralel CPU menggunakan scipy.fft.fft(x, workers=p)."""
    x_c = np.ascontiguousarray(x, dtype=np.complex64)
    with threadpool_limits(limits=1, user_api="blas"):
        return np.asarray(sp_fft.fft(x_c, workers=workers), dtype=np.complex64)


def set_numba_threads_safe(p: int) -> int:
    """Atur jumlah thread Numba dan kembalikan jumlah aktual yang aktif."""
    target = max(1, min(p, numba.config.NUMBA_NUM_THREADS))
    numba.set_num_threads(target)
    return int(numba.get_num_threads())


def corr_numba_parallel(x: np.ndarray, h: np.ndarray, workers: int | None = None) -> np.ndarray:
    """Korelasi valid paralel CPU dengan Numba @njit(parallel=True) + prange."""
    if workers is not None:
        set_numba_threads_safe(workers)
    x_c = np.ascontiguousarray(x, dtype=np.complex64)
    h_c = np.ascontiguousarray(h, dtype=np.complex64)
    n = x_c.shape[0]
    m = h_c.shape[0]
    out_len = n - m + 1
    if out_len <= 0:
        raise ValueError(f"Panjang sinyal ({n}) harus >= panjang template ({m}).")
    out_f = np.empty(2 * out_len, dtype=np.float32)
    with threadpool_limits(limits=1, user_api="blas"):
        _correlate_valid_f32_numba(x_c.view(np.float32), h_c.view(np.float32), out_f, out_len, m)
    return out_f.view(np.complex64)
