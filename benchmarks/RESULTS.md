# CryoSpawn Benchmark Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-44-generic`, `ext4`)
**Measured:** 2026-12-09 22:33:56 IST

## 1. MicroVM Lifecycle & Footprint
| Metric | Value |
|---|---|
| Cold Boot (API `InstanceStart`) | 627.19 ms |
| Cold Boot (SSH Ready) | 1805.71 ms |
| Hibernate (`/snapshot/create`) | 582.74 ms |
| Warm Wake (API `/wake`) | 6.31 ms |
| Ghost Proxy Auto-Wake (Hibernated → SSH) | 626.91 ms |
| Sparse RootFS Disk Usage | 1519.44 MB (3 GB logical) |
| RAM Footprint (Running → Hibernated) | 512 MB → 0 MB (100% freed) |

## 2. Ghost Proxy Concurrency (UDS HTTP)
| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 1531.2 | 0.58 | 0.69 | 2.67 |
| 10 | 400 | 400 | 0 | 377.5 | 3.94 | 6.45 | 11.9 |
| 50 | 400 | 400 | 0 | 52.5 | 3.89 | 1842.02 | 4348.72 |
| 100 | 400 | 363 | 37 | 36.2 | 4.01 | 2682.61 | 7604.59 |
| 250 | 400 | 242 | 158 | 24.1 | 5.04 | 4364.97 | 7616.6 |

## 3. Inter-VM L3 Networking & Wake-on-Packet
- **Linked VM Ping Avg RTT:** 0.346 ms
- **Wake-on-Packet (`AF_PACKET`) Recovery:** 5194.7 ms
