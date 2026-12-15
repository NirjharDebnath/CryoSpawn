# CryoSpawn Benchmark Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-48-generic`, `ext4`)
**Measured:** 2026-12-16 01:17:34 IST

## 1. MicroVM Lifecycle & Footprint
| Metric | Value |
|---|---|
| Cold Boot (API `InstanceStart`) | 682.16 ms |
| Cold Boot (SSH Ready) | 1812.59 ms |
| Hibernate (`/snapshot/create`) | 977.53 ms |
| Warm Wake (API `/wake`) | 7.36 ms |
| Ghost Proxy Auto-Wake (Hibernated → Banner, no SSH) | 128.14 ms |
| Ghost Proxy Auto-Wake (Hibernated → SSH) | 285.94 ms |
| Sparse RootFS Disk Usage | 1519.45 MB (3 GB logical) |
| RAM Footprint (Running → Hibernated) | 512 MB → 0 MB (100% freed) |

## 2. Ghost Proxy Concurrency (UDS HTTP)
| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 1420.0 | 0.55 | 0.97 | 4.4 |
| 10 | 400 | 400 | 0 | 393.0 | 3.94 | 10.62 | 11.12 |
| 50 | 400 | 400 | 0 | 148.7 | 3.99 | 1437.64 | 2681.19 |
| 100 | 400 | 374 | 26 | 37.3 | 4.04 | 2676.45 | 7605.19 |
| 250 | 400 | 256 | 144 | 25.5 | 5.67 | 7618.45 | 7692.58 |

## 3. Inter-VM L3 Networking & Wake-on-Packet
- **Linked VM Ping Avg RTT:** 0.363 ms
- **Wake-on-Packet (`AF_PACKET`) Recovery:** 204.0 ms
