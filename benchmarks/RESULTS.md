# CryoSpawn Benchmark Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-44-generic`, `ext4`)
**Measured:** 2026-12-04 00:56:39 IST

## 1. MicroVM Lifecycle & Footprint
| Metric | Value |
|---|---|
| Cold Boot (API `InstanceStart`) | 693.32 ms |
| Cold Boot (SSH Ready) | 1859.02 ms |
| Hibernate (`/snapshot/create`) | 1010.49 ms |
| Warm Wake (API `/wake`) | 6.65 ms |
| Ghost Proxy Auto-Wake (Hibernated → SSH) | 162.96 ms |
| Sparse RootFS Disk Usage | 1519.44 MB (3 GB logical) |
| RAM Footprint (Running → Hibernated) | 512 MB → 0 MB (100% freed) |

## 2. Ghost Proxy Concurrency (UDS HTTP)
| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 200 | 200 | 0 | 1272.9 | 0.58 | 1.03 | 5.2 |
| 10 | 200 | 200 | 0 | 193.3 | 4.17 | 4.51 | 206.46 |
| 50 | 200 | 200 | 0 | 45.9 | 4.11 | 1845.17 | 4346.54 |
| 100 | 200 | 181 | 19 | 18.1 | 4.28 | 4343.15 | 7608.29 |
| 250 | 200 | 138 | 62 | 13.7 | 1440.41 | 4370.13 | 7626.25 |

## 3. Inter-VM L3 Networking & Wake-on-Packet
- **Linked VM Ping Avg RTT:** 0.526 ms
- **Wake-on-Packet (`AF_PACKET`) Recovery:** 5206.13 ms
