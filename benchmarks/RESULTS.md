# CryoSpawn Benchmark Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-48-generic`, `ext4`)
**Measured:** 2026-12-15 00:04:57 IST

## 1. MicroVM Lifecycle & Footprint
| Metric | Value |
|---|---|
| Cold Boot (API `InstanceStart`) | 693.51 ms |
| Cold Boot (SSH Ready) | 1824.93 ms |
| Hibernate (`/snapshot/create`) | 878.91 ms |
| Warm Wake (API `/wake`) | 7.67 ms |
| Ghost Proxy Auto-Wake (Hibernated → Banner, no SSH) | 150.52 ms |
| Ghost Proxy Auto-Wake (Hibernated → SSH) | 634.8 ms |
| Sparse RootFS Disk Usage | 1519.45 MB (3 GB logical) |
| RAM Footprint (Running → Hibernated) | 512 MB → 0 MB (100% freed) |

## 2. Ghost Proxy Concurrency (UDS HTTP)
| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 1649.0 | 0.56 | 0.66 | 0.79 |
| 10 | 400 | 400 | 0 | 317.4 | 3.84 | 9.79 | 208.39 |
| 50 | 400 | 400 | 0 | 139.2 | 3.91 | 2045.1 | 2461.01 |
| 100 | 400 | 368 | 32 | 36.7 | 3.98 | 2684.11 | 7613.35 |
| 250 | 400 | 289 | 111 | 28.8 | 6.48 | 5395.51 | 8661.8 |

## 3. Inter-VM L3 Networking & Wake-on-Packet
- **Linked VM Ping Avg RTT:** 0.308 ms
- **Wake-on-Packet (`AF_PACKET`) Recovery:** 5202.54 ms
