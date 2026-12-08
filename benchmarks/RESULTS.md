# CryoSpawn Benchmark Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-44-generic`, `ext4`)
**Measured:** 2026-12-09 01:07:11 IST

## 1. MicroVM Lifecycle & Footprint
| Metric | Value |
|---|---|
| Cold Boot (API `InstanceStart`) | 703.49 ms |
| Cold Boot (SSH Ready) | 1892.5 ms |
| Hibernate (`/snapshot/create`) | 734.26 ms |
| Warm Wake (API `/wake`) | 6.53 ms |
| Ghost Proxy Auto-Wake (Hibernated → SSH) | 185.73 ms |
| Sparse RootFS Disk Usage | 1519.45 MB (3 GB logical) |
| RAM Footprint (Running → Hibernated) | 512 MB → 0 MB (100% freed) |

## 2. Ghost Proxy Concurrency (UDS HTTP)
| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 200 | 200 | 0 | 1739.1 | 0.54 | 0.6 | 0.69 |
| 10 | 200 | 200 | 0 | 198.4 | 3.94 | 4.67 | 204.27 |
| 50 | 200 | 200 | 0 | 45.9 | 4.27 | 1844.26 | 2686.07 |
| 100 | 200 | 170 | 30 | 17.0 | 3.97 | 4345.29 | 7607.4 |
| 250 | 200 | 128 | 72 | 12.8 | 1447.62 | 7616.75 | 7637.42 |

## 3. Inter-VM L3 Networking & Wake-on-Packet
- **Linked VM Ping Avg RTT:** 0.431 ms
- **Wake-on-Packet (`AF_PACKET`) Recovery:** 5211.29 ms
