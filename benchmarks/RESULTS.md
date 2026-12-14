# CryoSpawn Benchmark Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-48-generic`, `ext4`)
**Measured:** 2026-12-14 23:27:12 IST

## 1. MicroVM Lifecycle & Footprint
| Metric | Value |
|---|---|
| Cold Boot (API `InstanceStart`) | 1500.06 ms |
| Cold Boot (SSH Ready) | 2677.95 ms |
| Hibernate (`/snapshot/create`) | 1135.41 ms |
| Warm Wake (API `/wake`) | 7.41 ms |
| Ghost Proxy Auto-Wake (Hibernated → SSH) | 278.55 ms |
| Sparse RootFS Disk Usage | 1519.45 MB (3 GB logical) |
| RAM Footprint (Running → Hibernated) | 512 MB → 0 MB (100% freed) |

## 2. Ghost Proxy Concurrency (UDS HTTP)
| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 1737.0 | 0.55 | 0.6 | 0.64 |
| 10 | 400 | 400 | 0 | 390.6 | 3.91 | 4.11 | 4.33 |
| 50 | 400 | 400 | 0 | 91.8 | 3.44 | 1437.42 | 4350.66 |
| 100 | 400 | 368 | 32 | 36.7 | 3.87 | 2676.06 | 7604.2 |
| 250 | 400 | 296 | 104 | 29.4 | 12.9 | 5379.82 | 8648.32 |

## 3. Inter-VM L3 Networking & Wake-on-Packet
- **Linked VM Ping Avg RTT:** 0.314 ms
- **Wake-on-Packet (`AF_PACKET`) Recovery:** 5215.81 ms
