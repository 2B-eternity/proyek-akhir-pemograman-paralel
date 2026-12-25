"""Uji kriteria kebenaran Topik A: ||a - b||_2 / ||a||_2 < 1e-4 per ukuran N."""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

# Izinkan BLAS tetap 1 thread sementara Numba boleh memakai hingga 8 thread.
for _var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")
os.environ.setdefault("NUMBA_NUM_THREADS", "8")

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import numpy as np
from src.baseline import (
    REL_ERR_THRESHOLD,
    SIZES_DEFAULT,
    corr_seq,
    fft_seq,
    load_topik_a_data,
    normalized_rel_error,
)
from src.cpu_parallel import corr_numba_parallel, fft_scipy_parallel

THREADS = (1, 2, 4, 8)
RESULTS_DIR = ROOT_DIR / "results"


def test_matched_filter_peak(template: np.ndarray) -> None:
    """Sanity check: korelasi template yang ditanam pada offset 250 harus memuncak di 250."""
    rng = np.random.default_rng(2026)
    buf = (rng.normal(0, 0.05, 1024) + 1j * rng.normal(0, 0.05, 1024)).astype(np.complex64)
    target_offset = 250
    buf[target_offset : target_offset + len(template)] += template

    ref_peak = int(np.argmax(np.abs(corr_seq(buf, template))))
    par_peak = int(np.argmax(np.abs(corr_numba_parallel(buf, template, workers=4))))
    assert ref_peak == target_offset, f"Puncak sekuensial salah: {ref_peak} != {target_offset}"
    assert par_peak == target_offset, f"Puncak Numba salah: {par_peak} != {target_offset}"
    print(f"[OK] Matched filter peak check: offset={target_offset}, seq={ref_peak}, numba={par_peak}")


def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stream, template = load_topik_a_data()
    test_matched_filter_peak(template)

    rows = []
    all_ok = True

    for n in SIZES_DEFAULT:
        x = np.ascontiguousarray(stream[:n], dtype=np.complex64)
        ref_fft = fft_seq(x)
        ref_corr = corr_seq(x, template)

        for p in THREADS:
            # FFT paralel (scipy.fft)
            out_fft = fft_scipy_parallel(x, workers=p)
            err_fft = normalized_rel_error(ref_fft, out_fft)
            ok_fft = err_fft < REL_ERR_THRESHOLD
            all_ok = all_ok and ok_fft
            status_fft = "LOLOS" if ok_fft else "GAGAL"
            print(f"[{status_fft}] op=fft  N={n:>10,} p={p} rel_err={err_fft:.3e} (< {REL_ERR_THRESHOLD:.0e})")
            rows.append(
                {
                    "op": "fft",
                    "approach": "scipy_fft",
                    "n_samples": n,
                    "p": p,
                    "rel_err": f"{err_fft:.6e}",
                    "threshold": f"{REL_ERR_THRESHOLD:.1e}",
                    "status": status_fft,
                }
            )

            # Korelasi paralel (Numba prange)
            out_corr = corr_numba_parallel(x, template, workers=p)
            err_corr = normalized_rel_error(ref_corr, out_corr)
            ok_corr = err_corr < REL_ERR_THRESHOLD
            all_ok = all_ok and ok_corr
            status_corr = "LOLOS" if ok_corr else "GAGAL"
            print(f"[{status_corr}] op=corr N={n:>10,} p={p} rel_err={err_corr:.3e} (< {REL_ERR_THRESHOLD:.0e})")
            rows.append(
                {
                    "op": "corr",
                    "approach": "numba_corr",
                    "n_samples": n,
                    "p": p,
                    "rel_err": f"{err_corr:.6e}",
                    "threshold": f"{REL_ERR_THRESHOLD:.1e}",
                    "status": status_corr,
                }
            )

    out_csv = RESULTS_DIR / "cpu_correctness.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nLaporan disimpan di: {out_csv}")
    if not all_ok:
        sys.exit(1)
    print("SEMUA UJI KEBENARAN CPU LOLOS.")


if __name__ == "__main__":
    main()
