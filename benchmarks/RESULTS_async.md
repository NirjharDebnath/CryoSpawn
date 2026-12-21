# CryoSpawn Ghost Proxy Asyncio Scaling Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-48-generic`, `ext4`)
**Measured:** 2026-12-22 01:03:01 IST
**Setup:** 2 vCPU microVM · in-memory `asyncio` guest server (`backlog=2048`) · `asyncio` UDS host client (`requests >= 2 * concurrency`)

| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 2531.4 | 0.35 | 0.43 | 0.5 |
| 10 | 400 | 400 | 0 | 8373.5 | 1.04 | 1.3 | 1.51 |
| 50 | 400 | 400 | 0 | 9011.8 | 4.91 | 6.0 | 6.42 |
| 100 | 400 | 400 | 0 | 8958.2 | 9.03 | 11.56 | 11.81 |
| 250 | 500 | 500 | 0 | 9342.3 | 18.69 | 20.15 | 20.93 |
| 500 | 1000 | 1000 | 0 | 8482.5 | 37.49 | 47.46 | 49.41 |
| 1000 | 2000 | 693 | 1307 | 68.2 | 90.55 | 110.03 | 111.64 |
