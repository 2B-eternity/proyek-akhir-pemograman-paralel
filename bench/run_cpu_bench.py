"""Harness benchmark CPU Topik A (1 perintah untuk seluruh eksperimen CPU)."""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT_DIR / "results"
DEFAULT_SIZES = [10_000, 100_000, 1_000_000, 10_000_000]
DEFAULT_THREADS = [1, 2, 4, 8]


def _get_mem_mb(proc) -> tuple[float, float]:
    mi = proc.memory_info()
    rss_mb = mi.rss / (1024**2)
    peak_bytes = getattr(mi, "peak_wset", mi.rss)
    return rss_mb, peak_bytes / (1024**2)


def _run_worker(args: argparse.Namespace) -> None:
    """Jalankan satu kombinasi (op, approach, p) dalam proses Python yang bersih."""
    sys.path.insert(0, str(ROOT_DIR))
    import psutil
    import numpy as np
    from src.baseline import corr_seq, fft_seq, load_topik_a_data
    from src.cpu_parallel import corr_numba_parallel, fft_scipy_parallel, set_numba_threads_safe

    sizes = [int(s) for s in args.sizes.split(",")]
    proc = psutil.Process(os.getpid())
    stream, template = load_topik_a_data()

    threading_layer = "n/a"
    actual_threads = args.p
    if args.approach == "numba_corr":
        import numba

        actual_threads = set_numba_threads_safe(args.p)
        # Pemicu JIT agar threading_layer() terisi setelah kompilasi pertama.
        _ = corr_numba_parallel(stream[:256], template, workers=actual_threads)
        # Tidak pakai warm-up 256 di atas untuk waktu cold JIT benchmark ukuran pertama;
        # karena itu kita ukur cold JIT sekali di bawah bila dibutuhkan pada mode khusus.
        threading_layer = numba.threading_layer()

    raw_rows = []
    for n in sizes:
        x = np.ascontiguousarray(stream[:n], dtype=np.complex64)

        def call():
            if args.approach == "numpy_fft":
                return fft_seq(x)
            if args.approach == "numpy_corr":
                return corr_seq(x, template)
            if args.approach == "scipy_fft":
                return fft_scipy_parallel(x, workers=args.p)
            if args.approach == "numba_corr":
                return corr_numba_parallel(x, template, workers=actual_threads)
            raise ValueError(f"Pendekatan tidak dikenal: {args.approach}")

        # Pisahkan warm-up dari run inti
        for w in range(1, args.warmup + 1):
            t0 = time.perf_counter()
            out = call()
            elapsed = time.perf_counter() - t0
            rss_mb, peak_mb = _get_mem_mb(proc)
            raw_rows.append(
                {
                    "op": args.op,
                    "approach": args.approach,
                    "n_samples": n,
                    "template_len": len(template) if args.op == "corr" else 0,
                    "p_requested": args.p,
                    "p_actual": actual_threads,
                    "threading_layer": threading_layer,
                    "phase": "warmup",
                    "run_idx": w,
                    "elapsed_s": f"{elapsed:.9f}",
                    "rss_mb": f"{rss_mb:.2f}",
                    "peak_rss_mb": f"{peak_mb:.2f}",
                    "out_dtype": str(out.dtype),
                }
            )

        # Run inti (>= 5 pengulangan setelah warm-up)
        for r in range(1, args.runs + 1):
            t0 = time.perf_counter()
            out = call()
            elapsed = time.perf_counter() - t0
            rss_mb, peak_mb = _get_mem_mb(proc)
            raw_rows.append(
                {
                    "op": args.op,
                    "approach": args.approach,
                    "n_samples": n,
                    "template_len": len(template) if args.op == "corr" else 0,
                    "p_requested": args.p,
                    "p_actual": actual_threads,
                    "threading_layer": threading_layer,
                    "phase": "core",
                    "run_idx": r,
                    "elapsed_s": f"{elapsed:.9f}",
                    "rss_mb": f"{rss_mb:.2f}",
                    "peak_rss_mb": f"{peak_mb:.2f}",
                    "out_dtype": str(out.dtype),
                }
            )

    Path(args.out_json).write_text(json.dumps(raw_rows), encoding="utf-8")


def _measure_numba_cold_jit(p: int, n: int) -> dict:
    """Ukur cold-start kompilasi JIT Numba di subprocess segar (terpisah dari waktu inti)."""
    code = (
        f"import json, os, sys, time; "
        f"sys.path.insert(0, {str(ROOT_DIR)!r}); "
        f"from src.baseline import load_topik_a_data; "
        f"from src.cpu_parallel import corr_numba_parallel, set_numba_threads_safe; "
        f"import numba; "
        f"s, h = load_topik_a_data(); "
        f"pa = set_numba_threads_safe({p}); "
        f"t0 = time.perf_counter(); "
        f"out = corr_numba_parallel(s[:{n}], h, workers=pa); "
        f"dt = time.perf_counter() - t0; "
        f"print('__JIT__' + json.dumps({{'elapsed_s': dt, 'p_actual': pa, 'layer': numba.threading_layer(), 'dtype': str(out.dtype)}}))"
    )
    env = os.environ.copy()
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    env["VECLIB_MAXIMUM_THREADS"] = "1"
    env["OMP_NUM_THREADS"] = str(p)
    env["NUMBA_NUM_THREADS"] = str(p)

    res = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    line = next(ln for ln in res.stdout.splitlines() if ln.startswith("__JIT__"))
    info = json.loads(line[len("__JIT__") :])
    return {
        "op": "corr",
        "approach": "numba_corr",
        "n_samples": n,
        "template_len": 128,
        "p_requested": p,
        "p_actual": info["p_actual"],
        "threading_layer": info["layer"],
        "phase": "cold_jit",
        "run_idx": 1,
        "elapsed_s": f"{info['elapsed_s']:.9f}",
        "rss_mb": "",
        "peak_rss_mb": "",
        "out_dtype": info["dtype"],
    }


def _collect_env() -> dict:
    import psutil

    pkgs = ["numpy", "scipy", "numba", "pandas", "psutil", "threadpoolctl", "matplotlib"]
    versions = {}
    for name in pkgs:
        try:
            versions[name] = importlib.import_module(name).__version__
        except ImportError:
            versions[name] = None
    return {
        "os": platform.platform(),
        "cpu_raw": platform.processor() or platform.machine(),
        "core_fisik": psutil.cpu_count(logical=False),
        "core_logis": psutil.cpu_count(logical=True),
        "ram_gb": round(psutil.virtual_memory().total / (1024**3), 2),
        "python": platform.python_version(),
        "gil_aktif": getattr(sys, "_is_gil_enabled", lambda: True)(),
        "pustaka": versions,
    }


def _karp_flatt(speedup: float, p: int) -> str:
    if p <= 1 or speedup <= 0.0:
        return ""
    e = (1.0 / speedup - 1.0 / p) / (1.0 - 1.0 / p)
    return f"{e:.6f}"


def _build_summary(raw_rows: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str, int, int], list[dict]] = {}
    for row in raw_rows:
        if row["phase"] != "core":
            continue
        key = (row["op"], row["approach"], int(row["n_samples"]), int(row["p_requested"]))
        groups.setdefault(key, []).append(row)

    medians: dict[tuple[str, str, int, int], float] = {}
    for key, rows in groups.items():
        times = [float(r["elapsed_s"]) for r in rows]
        medians[key] = statistics.median(times)

    summary_rows = []
    for key in sorted(groups.keys(), key=lambda k: (k[0], k[1], k[2], k[3])):
        op, approach, n, p = key
        rows = groups[key]
        times = [float(r["elapsed_s"]) for r in rows]
        med = statistics.median(times)
        mean = statistics.mean(times)
        std = statistics.stdev(times) if len(times) > 1 else 0.0
        peak_ram = max(float(r["peak_rss_mb"]) for r in rows if r["peak_rss_mb"])
        p_actual = int(rows[0]["p_actual"])

        abs_app = "numpy_fft" if op == "fft" else "numpy_corr"
        rel_app = "scipy_fft" if op == "fft" else "numba_corr"
        t1_abs = medians.get((op, abs_app, n, 1))
        t1_rel = medians.get((op, rel_app, n, 1))

        s_abs = (t1_abs / med) if (t1_abs and med > 0) else None
        s_rel = (t1_rel / med) if (t1_rel and med > 0) else None
        e_abs = (s_abs / p) if (s_abs is not None) else None
        e_rel = (s_rel / p) if (s_rel is not None) else None

        summary_rows.append(
            {
                "op": op,
                "approach": approach,
                "n_samples": n,
                "p_requested": p,
                "p_actual": p_actual,
                "n_runs": len(times),
                "median_s": f"{med:.9f}",
                "mean_s": f"{mean:.9f}",
                "std_s": f"{std:.9f}",
                "throughput_msps": f"{(n / med) / 1e6:.4f}",
                "peak_rss_mb": f"{peak_ram:.2f}",
                "speedup_abs": f"{s_abs:.4f}" if s_abs is not None else "",
                "eff_abs": f"{e_abs:.4f}" if e_abs is not None else "",
                "karp_flatt_abs": _karp_flatt(s_abs, p) if (s_abs is not None and approach == rel_app) else "",
                "speedup_rel": f"{s_rel:.4f}" if s_rel is not None else "",
                "eff_rel": f"{e_rel:.4f}" if e_rel is not None else "",
                "karp_flatt_rel": _karp_flatt(s_rel, p) if (s_rel is not None and approach == rel_app) else "",
            }
        )
    return summary_rows


def _run_all(args: argparse.Namespace) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    sizes = [int(s) for s in args.sizes.split(",")]
    threads = [int(p) for p in args.threads.split(",")]

    env_info = _collect_env()
    env_path = RESULTS_DIR / "cpu_env.json"
    env_path.write_text(json.dumps(env_info, indent=2), encoding="utf-8")
    print(f"Spesifikasi disimpan: {env_path}")

    tasks = [("fft", "numpy_fft", 1), ("corr", "numpy_corr", 1)]
    for p in threads:
        tasks.append(("fft", "scipy_fft", p))
    for p in threads:
        tasks.append(("corr", "numba_corr", p))

    all_raw: list[dict] = []
    # Rekam cold-start JIT Numba sekali per jumlah thread pada N terkecil
    for p in threads:
        print(f"[cold_jit] numba_corr p={p} N={sizes[0]:,} ...")
        all_raw.append(_measure_numba_cold_jit(p, sizes[0]))

    with tempfile.TemporaryDirectory() as tmp_dir:
        for op, approach, p in tasks:
            print(f"[bench] op={op} approach={approach} p={p} (warmup={args.warmup}, runs={args.runs}) ...")
            out_json = Path(tmp_dir) / f"{op}_{approach}_p{p}.json"
            env = os.environ.copy()
            env["OPENBLAS_NUM_THREADS"] = "1"
            env["MKL_NUM_THREADS"] = "1"
            env["NUMEXPR_NUM_THREADS"] = "1"
            env["VECLIB_MAXIMUM_THREADS"] = "1"
            if approach == "numba_corr":
                env["OMP_NUM_THREADS"] = str(p)
                env["NUMBA_NUM_THREADS"] = str(p)
            else:
                env["OMP_NUM_THREADS"] = "1"
                env["NUMBA_NUM_THREADS"] = "1"

            cmd = [
                sys.executable,
                __file__,
                "--worker",
                "--op",
                op,
                "--approach",
                approach,
                "--p",
                str(p),
                "--sizes",
                args.sizes,
                "--warmup",
                str(args.warmup),
                "--runs",
                str(args.runs),
                "--out-json",
                str(out_json),
            ]
            subprocess.run(cmd, env=env, check=True)
            all_raw.extend(json.loads(out_json.read_text(encoding="utf-8")))

    raw_csv = RESULTS_DIR / "cpu_runs_raw.csv"
    with raw_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_raw[0].keys()))
        writer.writeheader()
        writer.writerows(all_raw)

    summary = _build_summary(all_raw)
    sum_csv = RESULTS_DIR / "cpu_summary.csv"
    with sum_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)

    print(f"\nSelesai!\n- Raw CSV     : {raw_csv}\n- Summary CSV : {sum_csv}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark CPU Topik A")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--op", choices=("fft", "corr"))
    parser.add_argument("--approach", choices=("numpy_fft", "numpy_corr", "scipy_fft", "numba_corr"))
    parser.add_argument("--p", type=int, default=1)
    parser.add_argument("--sizes", default=",".join(str(x) for x in DEFAULT_SIZES))
    parser.add_argument("--threads", default=",".join(str(x) for x in DEFAULT_THREADS))
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--out-json")
    args = parser.parse_args()

    if args.worker:
        _run_worker(args)
    else:
        _run_all(args)


if __name__ == "__main__":
    main()
