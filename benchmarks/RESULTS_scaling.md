# CryoSpawn Benchmark Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-44-generic`, `ext4`)
**Measured:** 2026-12-09 22:41:11 IST

## 1. MicroVM Lifecycle & Footprint
| Metric | Value |
|---|---|
| Cold Boot (API `InstanceStart`) | 624.4 ms |
| Cold Boot (SSH Ready) | 1801.48 ms |
| Hibernate (`/snapshot/create`) | 588.21 ms |
| Warm Wake (API `/wake`) | 6.32 ms |
| Ghost Proxy Auto-Wake (Hibernated → SSH) | 674.15 ms |
| Sparse RootFS Disk Usage | 1519.45 MB (3 GB logical) |
| RAM Footprint (Running → Hibernated) | 512 MB → 0 MB (100% freed) |

## 2. Ghost Proxy Concurrency (UDS HTTP)
| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 1784.5 | 0.54 | 0.58 | 0.64 |
| 10 | 400 | 400 | 0 | 1768.3 | 5.6 | 5.76 | 6.11 |
| 50 | 400 | 400 | 0 | 1799.3 | 27.22 | 28.95 | 29.05 |
| 100 | 400 | 400 | 0 | 1735.4 | 57.29 | 58.87 | 59.13 |
| 250 | 400 | 400 | 0 | 1854.8 | 103.23 | 121.63 | 123.26 |
| 500 | 400 | 400 | 0 | 1885.8 | 98.43 | 154.27 | 159.06 |
| 1000 | 400 | 400 | 0 | 1663.8 | 115.74 | 178.17 | 183.46 |
| 2500 | 400 | 400 | 0 | 1791.4 | 103.98 | 163.0 | 168.83 |
| 10000 | 400 | 400 | 0 | 1894.1 | 98.13 | 154.59 | 159.87 |

## 3. Inter-VM L3 Networking & Wake-on-Packet
- **Linked VM Ping Avg RTT:** 0.498 ms
- **Wake-on-Packet (`AF_PACKET`) Recovery:** 5194.89 ms
