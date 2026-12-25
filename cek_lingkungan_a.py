import importlib, json, platform, sys
import psutil

pustaka = ["numpy", "scipy", "numba", "pandas", "psutil", "threadpoolctl", "matplotlib"]
versi = {}
for n in pustaka:
    try:
        versi[n] = importlib.import_module(n).__version__
    except ImportError:
        versi[n] = None

info = {
    "os": platform.platform(),
    "cpu": platform.processor() or platform.machine(),
    "core_fisik": psutil.cpu_count(logical=False),
    "core_logis": psutil.cpu_count(logical=True),
    "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
    "python": platform.python_version(),
    "gil_aktif": getattr(sys, "_is_gil_enabled", lambda: True)(),
    "pustaka": versi,
}
print(json.dumps(info, indent=2))
