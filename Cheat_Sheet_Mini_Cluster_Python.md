# CHEAT SHEET: MERAKIT MINI-CLUSTER PYTHON

**Lampiran Proyek Akhir Mata Kuliah Sistem Paralel & Komputasi Terdistribusi**
**Target:** 2–5 laptop (BYOD) atau PC lab / Raspberry Pi dalam satu jaringan lokal privat milik kelompok.
**Batas waktu:** klaster stabil paling lambat **Hari ke-4**. Bila belum, pindah ke jalur cadangan (Fase 6).

Contoh IP di seluruh dokumen: subnet `192.168.1.0/24`, head node `192.168.1.10`, worker `.11`, `.12`, `.13`. Ganti dengan IP kalian.

---

## FASE 0: Aturan Dasar (Baca Dulu)

1. **Satu sistem operasi untuk semua node:** semua Linux (Ubuntu/Debian/Raspberry Pi OS) **atau** semua WSL2. Jangan campur Windows native dengan Linux. Ray multi-node tidak didukung di Windows native, dan `mpi4py` jauh lebih mudah di Linux.
2. **Username, versi Python, dan path folder proyek sama** di semua node, misalnya `/home/mhs/proyek` dan venv di `/home/mhs/proyek/.venv`. MPI mengandalkan path yang identik.
3. **Jangan pernah mematikan firewall sepenuhnya.** Buka akses hanya untuk subnet kelompok (Fase 2).
4. **Jangan bind layanan ke `0.0.0.0` di jaringan kampus/publik.** Dashboard Ray/Dask tidak berautentikasi.

### Khusus WSL2: aktifkan *mirrored networking*

Secara bawaan WSL2 berada di balik NAT, sehingga laptop lain **tidak bisa** menghubunginya. Di Windows 11 22H2+:

1. Buat/edit file `C:\Users\<nama>\.wslconfig`:
   ```ini
   [wsl2]
   networkingMode=mirrored
   ```
2. Di PowerShell: `wsl --shutdown`, lalu buka lagi Ubuntu. Cek `ip a`: IP WSL sekarang sama dengan IP Windows.
3. Izinkan koneksi masuk ke WSL **hanya dari subnet kelompok** (PowerShell sebagai Administrator):
   ```powershell
   New-NetFirewallHyperVRule -Name "WSL-Klaster" -DisplayName "WSL Klaster Proyek" `
     -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' `
     -RemoteAddresses 192.168.1.0/24 -Action Allow
   ```
   Hapus setelah proyek selesai: `Remove-NetFirewallHyperVRule -Name "WSL-Klaster"`.

Windows 10 tidak mendukung mode mirrored; gunakan Linux live USB/dual boot atau PC lab.

---

## FASE 1: Jaringan

### 1. Sambungkan semua node ke jaringan milik kelompok

* **Disarankan:** router atau switch milik kelompok (kabel LAN untuk eksperimen pembanding Wi-Fi vs. LAN).
* **Cadangan:** hotspot ponsel 5 GHz.
* **Hindari Wi-Fi kampus:** umumnya memakai *client/AP isolation*, sehingga laptop terhubung internet tetapi tidak bisa saling menghubungi.

### 2. Catat IP dan antarmuka jaringan setiap node

```bash
ip -brief addr          # contoh: wlp2s0  UP  192.168.1.11/24
```

Catat nama antarmuka (`wlp2s0`, `eth0`, `enp3s0`); dibutuhkan untuk MPI dan `tc netem`.

### 3. Uji konektivitas dan catat statistik latensi

Dari head node ke setiap worker:

```bash
ping -c 50 192.168.1.11 | tail -2      # catat min/avg/max/mdev untuk diagram topologi
```

* Ping gagal padahal semua terhubung ke Wi-Fi yang sama → hampir pasti AP isolation. Ganti jaringan.
* Patokan kasar: kabel < 1–2 ms, Wi-Fi 2–30 ms dengan sebaran besar.
* Opsional, ukur bandwidth: `sudo apt install iperf3`, lalu `iperf3 -s` di satu node dan `iperf3 -c 192.168.1.10` di node lain.

---

## FASE 2: Firewall per Subnet (Bukan Dimatikan)

**Ubuntu / Debian / Raspberry Pi OS / WSL2:**

```bash
sudo ufw allow from 192.168.1.0/24 comment 'klaster-proyek'
sudo ufw status numbered
```

Aturan ini mengizinkan semua port **hanya** dari anggota subnet kelompok. Setelah proyek selesai:

```bash
sudo ufw delete allow from 192.168.1.0/24
```

Bila `ufw` tidak aktif (`Status: inactive`), tidak perlu diubah. Jangan menjalankan `ufw disable`.

---

## FASE 3: Lingkungan Python yang Benar-Benar Identik

### 1. Di head node: buat venv dan kunci versi

```bash
mkdir -p ~/proyek && cd ~/proyek
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install numpy pandas pyarrow psutil threadpoolctl aiohttp "dask[distributed]" "ray[default]"
pip freeze > requirements.lock
```

Untuk MPI, lihat Fase 4C (`mpi4py` butuh pustaka MPI sistem lebih dulu).

### 2. Di setiap worker: instal dari file kunci yang sama

```bash
mkdir -p ~/proyek && cd ~/proyek
scp mhs@192.168.1.10:~/proyek/requirements.lock .
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.lock
```

Versi Python harus sama persis (misalnya semua 3.11.x). Cek dengan `python3 --version`. Untuk Raspberry Pi, pastikan setiap paket tersedia untuk ARM sebelum membuat file kunci.

### 3. Sinkronkan kode ke semua node

Jalankan dari head node setiap kali kode berubah:

```bash
for ip in 192.168.1.11 192.168.1.12 192.168.1.13; do
  rsync -az --delete --exclude .venv --exclude 'data/verified' ~/proyek/ mhs@$ip:~/proyek/
done
```

### 4. Cek sidik jari lingkungan di setiap node

Simpan sebagai `~/proyek/cek_lingkungan.py` lalu jalankan di semua node. **Baris `SIDIK_JARI` harus identik** di semua node.

```python
import hashlib, importlib, json, os, platform, sys
import psutil

PUSTAKA = ["numpy", "pandas", "pyarrow", "dask", "distributed", "ray", "mpi4py", "aiohttp"]
versi = {}
for n in PUSTAKA:
    try:
        versi[n] = importlib.import_module(n).__version__
    except ImportError:
        versi[n] = None
gil = getattr(sys, "_is_gil_enabled", lambda: True)()
info = {
    "python": platform.python_version(),
    "gil_aktif": gil,
    "pustaka": versi,
}
print(json.dumps({
    **info,
    "host": platform.node(),
    "os": platform.platform(),
    "cpu": platform.processor() or platform.machine(),
    "core_fisik": psutil.cpu_count(logical=False),
    "core_logis": psutil.cpu_count(logical=True),
    "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
}, indent=2))
print("SIDIK_JARI", hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()[:16])
```

Data `core_fisik`, `core_logis`, dan `ram_gb` juga dipakai untuk diagram topologi dan README.

---

## FASE 4: Menjalankan Klaster (Pilih Sesuai Framework)

### Opsi A: Dask Distributed (disarankan untuk ETL/DataFrame dan laptop heterogen)

Dask Distributed punya mekanisme **work stealing**: task yang menumpuk di worker lambat dipindahkan ke worker yang menganggur. Cocok untuk mengamati efek *straggler*.

**1. Head node** (scheduler; dashboard hanya di localhost):

```bash
cd ~/proyek && source .venv/bin/activate
dask scheduler --host 192.168.1.10 --port 8786 --dashboard-address 127.0.0.1:8787
```

**2. Setiap worker** (`--host` = IP node itu sendiri, supaya tidak mengiklankan antarmuka yang salah):

```bash
cd ~/proyek && source .venv/bin/activate
dask worker tcp://192.168.1.10:8786 --host 192.168.1.11 \
  --nworkers 2 --nthreads 1 --memory-limit 3GiB --name laptop-b
```

Head node boleh ikut menjadi worker dari terminal lain. `--nworkers × --memory-limit` jangan melebihi ±75% RAM.

**3. Lihat dashboard dari laptop lain** lewat tunnel SSH: `ssh -L 8787:127.0.0.1:8787 mhs@192.168.1.10`, lalu buka `http://localhost:8787`.

**4. Skrip verifikasi** (`cek_dask.py`, jalankan di head node):

```python
import socket
import sys

import dask.array as da
from dask.distributed import Client

alamat = sys.argv[1] if len(sys.argv) > 1 else "tcp://192.168.1.10:8786"
client = Client(alamat, timeout="10s")
client.get_versions(check=True)          # error bila versi pustaka antar-node berbeda
worker = client.scheduler_info()["workers"]
print(f"{len(worker)} worker terhubung:")
for host in sorted(client.run(socket.gethostname).values()):
    print("  -", host)
x = da.random.random((8000, 8000), chunks=(1000, 1000))
print("Rata-rata (harus ~0.5):", round(float(x.mean().compute()), 4))
client.close()
```

**Menghentikan:** `Ctrl+C` di terminal scheduler dan setiap worker.

---

### Opsi B: Ray (penjadwalan task dinamis berbasis *resource*)

Ray menjadwalkan task ke node yang punya resource bebas (jumlah CPU/GPU yang diumumkan node). Ray **tidak** mengenal kecepatan CPU, jadi pada laptop heterogen batasi `--num-cpus` sesuai core fisik masing-masing.

**0. Token autentikasi (Ray versi baru).** Ray versi terbaru mengaktifkan autentikasi token secara bawaan; tanpa token, `ray start` berhenti dengan pesan *Token authentication is enabled but no authentication token was found*. Buat sekali di head node, lalu salin ke semua worker:

```bash
cd ~/proyek && source .venv/bin/activate
ray get-auth-token --generate            # tersimpan di ~/.ray/auth_token
for ip in 192.168.1.11 192.168.1.12 192.168.1.13; do
  ssh mhs@$ip 'mkdir -p ~/.ray && chmod 700 ~/.ray'
  scp -p ~/.ray/auth_token mhs@$ip:~/.ray/auth_token
done
```

Bila perintah `get-auth-token` tidak dikenal, versi Ray kalian belum memakai token; lewati langkah ini. Jangan membagikan token di grup chat atau repositori.

**1. Head node** (dashboard hanya di localhost):

```bash
cd ~/proyek && source .venv/bin/activate
ray start --head --node-ip-address=192.168.1.10 --port=6379 \
  --dashboard-host=127.0.0.1 --num-cpus=4
```

**2. Setiap worker:**

```bash
cd ~/proyek && source .venv/bin/activate
ray start --address=192.168.1.10:6379 --node-ip-address=192.168.1.11 --num-cpus=4
```

Versi Python dan Ray harus sama persis; bila berbeda, worker akan menolak bergabung.

**3. Cek status:** `ray status` di head node (semua node harus terlihat).

**4. Skrip verifikasi** (`cek_ray.py`, jalankan di head node):

```python
import collections
import socket
import time

import ray

ray.init(address="auto")
print("Node aktif:", sum(n["Alive"] for n in ray.nodes()), "| Resource:", ray.cluster_resources())


@ray.remote(num_cpus=1)
def kerja(i):
    t = time.perf_counter()
    while time.perf_counter() - t < 0.5:   # beban CPU 0,5 detik
        pass
    return socket.gethostname()


hasil = ray.get([kerja.remote(i) for i in range(32)])
for host, n in collections.Counter(hasil).most_common():
    print(f"  {host}: {n} task")
ray.shutdown()
```

**Menghentikan:** `ray stop` di **setiap** node.

---

### Opsi C: mpi4py (disarankan untuk PC lab / Raspberry Pi homogen)

**1. Instal Open MPI di semua node** (versi harus sama; paling mudah bila semua node memakai rilis OS yang sama):

```bash
sudo apt update && sudo apt install -y openmpi-bin libopenmpi-dev python3-dev build-essential
mpirun --version                         # harus sama di semua node
cd ~/proyek && source .venv/bin/activate
pip install mpi4py
```

Alternatif tanpa `sudo`: `pip install openmpi mpi4py` di venv (paket biner Open MPI dari PyPI). Pilih **satu** cara dan pakai di semua node; jangan campur Open MPI dengan MPICH.

**2. SSH tanpa password dengan kunci khusus proyek** (dari head node; tidak menimpa kunci pribadi):

```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_klaster -C "klaster-proyek"
for ip in 192.168.1.11 192.168.1.12 192.168.1.13; do ssh-copy-id -i ~/.ssh/id_klaster.pub mhs@$ip; done
cat >> ~/.ssh/config <<'EOF'
Host 192.168.1.*
    User mhs
    IdentityFile ~/.ssh/id_klaster
    IdentitiesOnly yes
EOF
chmod 600 ~/.ssh/config
ssh 192.168.1.11 hostname                # harus langsung masuk tanpa password
```

**3. Hostfile** `~/proyek/hosts.txt` (`slots` = jumlah **core fisik**, lihat `core_fisik` di Fase 3):

```text
192.168.1.10 slots=4
192.168.1.11 slots=4
192.168.1.12 slots=2
```

**4. Skrip verifikasi** `~/proyek/cek_mpi.py` (sinkronkan ke semua node, Fase 3 langkah 3):

```python
import socket
import time

import numpy as np
from mpi4py import MPI

comm = MPI.COMM_WORLD
rank, size = comm.Get_rank(), comm.Get_size()
host = socket.gethostname()

total = comm.allreduce(rank + 1, op=MPI.SUM)
semua_host = comm.gather(host, root=0)

# Ping-pong rank 0 <-> rank terakhir: latensi & bandwidth antar-proses
lawan = size - 1
for nbytes in (8, 8_000_000):
    buf = np.zeros(nbytes, dtype=np.uint8)
    comm.Barrier()
    if rank in (0, lawan) and size > 1:
        t = MPI.Wtime()
        for _ in range(20):
            if rank == 0:
                comm.Send(buf, dest=lawan); comm.Recv(buf, source=lawan)
            else:
                comm.Recv(buf, source=0); comm.Send(buf, dest=0)
        rtt = (MPI.Wtime() - t) / 20
        if rank == 0 and nbytes == 8:
            print(f"latensi (RTT pesan 8 B)  : {rtt * 1e3:.3f} ms")
        elif rank == 0:
            print(f"bandwidth (pesan 8 MB)   : {2 * nbytes / rtt / 1e6:.1f} MB/s")

if rank == 0:
    assert total == size * (size + 1) // 2, "allreduce salah!"
    print(f"{size} proses OK, allreduce = {total}")
    for h in sorted(set(semua_host)):
        print(f"  {h}: {semua_host.count(h)} proses")
```

**5. Jalankan dari head node** (pakai Python venv dengan **path absolut**, karena sesi SSH non-interaktif tidak mengaktifkan venv):

```bash
cd ~/proyek
mpirun --hostfile hosts.txt -np 10 \
  --mca btl_tcp_if_include 192.168.1.0/24 \
  -x OMP_NUM_THREADS=1 -x OPENBLAS_NUM_THREADS=1 -x MKL_NUM_THREADS=1 \
  /home/mhs/proyek/.venv/bin/python cek_mpi.py
```

* `--mca btl_tcp_if_include` memaksa MPI memakai antarmuka subnet kelompok (isi subnet LAN, bukan `127.0.0.0/8`). Tanpa ini, `mpirun` bisa *hang* bila ada antarmuka lain (Docker, VPN, Wi-Fi + LAN).
* Bila masih *hang* saat start: Open MPI 4.x tambahkan `--mca oob_tcp_if_include 192.168.1.0/24`; Open MPI 5.x tambahkan `--prtemca oob_tcp_if_include 192.168.1.0/24`.
* Uji di satu laptop dengan proses melebihi core: tambahkan `--oversubscribe`. Hasil ini **tidak** mencerminkan performa klaster.

---

## FASE 5: Pengukuran Pendukung (Untuk Laporan)

| Yang dicatat | Perintah |
| :--- | :--- |
| Core fisik vs. logis, RAM | `cek_lingkungan.py` (Fase 3) atau `lscpu` |
| Frekuensi CPU selama run (wajib untuk uji Iso-Core) | `watch -n1 "grep MHz /proc/cpuinfo"` atau `sudo turbostat --quiet --show Busy%,Bzy_MHz` |
| Latensi antar-node | `ping -c 50 <ip> \| tail -2` |
| Latensi & bandwidth antar-proses MPI | output ping-pong `cek_mpi.py` |
| Mode daya & charger | Pastikan semua laptop tersambung charger dan mode *performance*; matikan *sleep* otomatis |

**Kunci thread pustaka numerik** di setiap proses worker (letakkan di awal skrip, sebelum `import numpy`):

```python
import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(v, "1")
```

---

## FASE 6: Jalur Cadangan (Klaster Tidak Stabil pada Hari ke-4)

Pindah ke single-node tanpa penalti nilai (lihat TOR Bagian 3), dan ganti uji Iso-Core dengan salah satu eksperimen berikut.

**(a) Simulasi latensi/bandwidth dengan `tc netem`** (Linux). Contoh pada loopback (semua komunikasi lokal ikut terkena):

```bash
sudo tc qdisc add dev lo root netem delay 2ms 0.5ms rate 1gbit   # pasang
tc qdisc show dev lo                                             # cek
sudo tc qdisc del dev lo root                                    # WAJIB dilepas setelah eksperimen
```

Jalankan Dask Distributed lokal (`dask scheduler --host 127.0.0.1` + beberapa `dask worker`) sambil memvariasikan `delay`. Bila muncul error `Specified qdisc kind is unknown`, kernel tidak punya modul netem (umum di WSL2); pakai opsi (b).

**(b) Perbandingan scheduler lokal** untuk mengukur biaya serialisasi: jalankan beban yang sama dengan `scheduler="threads"`, `scheduler="processes"`, dan `Client(LocalCluster(n_workers=4, threads_per_worker=1))`.

---

## FASE 7: Selesai Sesi (Setiap Kali)

```bash
ray stop                                   # di setiap node (bila memakai Ray)
# Ctrl+C scheduler & worker Dask
sudo tc qdisc del dev lo root 2>/dev/null  # bila memakai netem
```

Setelah proyek selesai:

```bash
sudo ufw delete allow from 192.168.1.0/24  # di setiap node
# di setiap worker: hapus baris "klaster-proyek" dari ~/.ssh/authorized_keys
sed -i '/klaster-proyek/d' ~/.ssh/authorized_keys
rm -f ~/.ray/auth_token                     # di setiap node (bila memakai Ray)
# di head node:
rm ~/.ssh/id_klaster ~/.ssh/id_klaster.pub   # lalu hapus blok "Host 192.168.1.*" di ~/.ssh/config
```

WSL2: `Remove-NetFirewallHyperVRule -Name "WSL-Klaster"` di PowerShell Administrator.

---

## FASE 8: Pemecahan Masalah

| Gejala | Penyebab paling mungkin | Solusi |
| :--- | :--- | :--- |
| `ping` antar-laptop gagal padahal satu Wi-Fi | AP/client isolation di jaringan | Pakai router/switch sendiri atau hotspot ponsel |
| Laptop lain tidak bisa menghubungi WSL2 | WSL2 masih mode NAT, atau Hyper-V firewall | Aktifkan `networkingMode=mirrored` dan aturan `New-NetFirewallHyperVRule` (Fase 0) |
| `Connection refused` / timeout saat worker bergabung | Firewall memblokir, atau layanan bind ke `127.0.0.1` | Aturan `ufw allow from <subnet>`; isi `--host` / `--node-ip-address` dengan IP LAN |
| Worker Dask terdaftar dengan IP aneh (mis. `172.17.x.x`) | Worker mengiklankan antarmuka Docker/VPN | Tambahkan `--host <ip-lan-node>` pada `dask worker` |
| `client.get_versions(check=True)` error | Versi pustaka antar-node berbeda | Instal ulang dari `requirements.lock` (Fase 3) |
| Ray: worker gagal bergabung, pesan *version mismatch* | Versi Python/Ray berbeda | Samakan versi Python dan instal dari `requirements.lock` |
| Ray: *Token authentication is enabled but no authentication token was found* | Token belum dibuat/disalin ke node itu | `ray get-auth-token --generate` di head, salin `~/.ray/auth_token` ke semua node (Opsi B langkah 0) |
| `mpirun` diam/hang tanpa pesan | MPI memilih antarmuka jaringan yang salah | `--mca btl_tcp_if_include <subnet>` + opsi `oob_tcp_if_include` (Fase 4C) |
| `ModuleNotFoundError: mpi4py` di node lain | `mpirun` memakai Python sistem, bukan venv | Pakai path absolut `/home/mhs/proyek/.venv/bin/python` |
| `Host key verification failed` | Belum pernah SSH ke node itu | Jalankan `ssh <ip> hostname` sekali dari head node untuk tiap node |
| `PickleError` / `ModuleNotFoundError` modul lokal | Kode belum tersinkron ke worker | `rsync` ulang (Fase 3 langkah 3) |
| Worker mati di tengah beban berat | RAM habis, laptop *sleep*, atau baterai hemat daya | Turunkan `--memory-limit`/ukuran chunk, pasang charger, matikan *sleep* |
| Klaster lebih lambat daripada 1 laptop | Komunikasi mendominasi (Wi-Fi, data besar berulang) | Pakai kabel LAN, perbesar *granularity* task, kirim data sekali (`scatter`/`ray.put`). Ini temuan yang sah untuk dianalisis |
| Speedup "1 core" tidak masuk akal | Thread BLAS tidak dikunci | Set `OMP_NUM_THREADS=1` dkk. (Fase 5) |
