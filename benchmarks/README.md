# CryoSpawn Benchmark Suite

Reproducible performance and concurrency benchmarks for CryoSpawn's Firecracker lifecycle, Ghost Proxy, and inter-VM networking.

The included result files are measurements from specific hosts and software configurations, not performance guarantees. See [Setup](../public_website/docs/SETUP.md) for host prerequisites and service installation.

## Prerequisites
1. CryoSpawn C++ daemon running as `root` on `127.0.0.1:9090` (with `.env` configured).
2. Python `.venv` with `requests` installed.

## How to Run
```bash
PYTHONPATH=.venv/lib/python3.12/site-packages python3 benchmarks/benchmark_cryospawn.py --iterations 3 --requests 400
```

## Methodology

### 1. MicroVM Lifecycle & Footprint
- **Cold Boot (API)**: Wall-clock time for `POST /api/vms` (sparse rootfs clone + Firecracker spawn + 2 ms API socket poll + `InstanceStart`).
- **Cold Boot (SSH Ready)**: Time from `POST /api/vms` until `ssh root@localhost true` succeeds over the VM's Ghost Proxy UDS (`/tmp/cryo-<hex>_22.sock`).
- **Hibernate**: Wall-clock time for `POST /api/vms/:uuid/hibernate` (`/vm` `Paused` + `/snapshot/create` + `SIGKILL`).
- **Warm Wake (API)**: Wall-clock time for `POST /api/vms/:uuid/wake` (Firecracker spawn + 2 ms socket poll + `/snapshot/load` + `Resumed`).
- **Ghost Proxy Auto-Wake**: Time from opening a connection on a hibernated VM's UDS socket until SSH completes inside the woken guest.
- **Sparse RootFS Usage**: Actual allocated host blocks (`st_blocks * 512`) vs the 3 GB logical ext4 size.

### 2. Ghost Proxy Concurrency & Throughput
- Starts `python3 -m http.server 80` inside a benchmark VM.
- Fires `--requests` (default `400`) HTTP `GET /` requests over `/tmp/cryo-<hex>_80.sock` using `ThreadPoolExecutor` at concurrency levels `1, 10, 50, 100, 250`.
- Records **requests/sec**, **p50 / p95 / p99** latency (ms), and error count.

### 3. Inter-VM L3 Networking & Wake-on-Packet
- Links two benchmark VMs (`POST /api/links`), measures 10-packet `ping` average RTT across their `/30` TAP interfaces.
- Hibernates the peer VM, triggers traffic from the alive VM, and measures `AF_PACKET` wake-on-packet recovery time.

## Output Artifacts
- `benchmarks/results.json`: Raw structured metrics + host hardware/OS metadata.
- `benchmarks/RESULTS.md`: Formatted Markdown tables ready for documentation and showcase pages.
- All temporary benchmark VMs are automatically deleted on completion or error.
