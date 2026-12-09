# CryoSpawn Ghost Proxy Asyncio Scaling Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-44-generic`, `ext4`)
**Measured:** 2026-12-09 22:45:53 IST
**Setup:** 2 vCPU microVM · in-memory `asyncio` guest server (`backlog=2048`) · `asyncio` UDS host client (`requests >= 2 * concurrency`)

| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 2315.7 | 0.39 | 0.44 | 0.52 |
| 10 | 400 | 400 | 0 | 3219.4 | 3.12 | 3.36 | 3.42 |
| 50 | 400 | 400 | 0 | 3830.3 | 12.97 | 14.85 | 15.06 |
| 100 | 400 | 400 | 0 | 3833.8 | 25.86 | 28.75 | 29.22 |
| 250 | 500 | 500 | 0 | 8241.5 | 23.77 | 26.3 | 26.71 |
| 500 | 1000 | 1000 | 0 | 900.7 | 31.16 | 34.28 | 1052.43 |
| 1000 | 2000 | 684 | 1316 | 67.5 | 58.5 | 72.76 | 73.55 |
