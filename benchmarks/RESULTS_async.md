# CryoSpawn Ghost Proxy Asyncio Scaling Results

**Host:** AMD Ryzen 7 5800HS with Radeon Graphics (16 cores, 14.52 GB RAM, Linux `7.0.0-48-generic`, `ext4`)
**Measured:** 2026-12-14 23:52:24 IST
**Setup:** 2 vCPU microVM · in-memory `asyncio` guest server (`backlog=2048`) · `asyncio` UDS host client (`requests >= 2 * concurrency`)

| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 400 | 400 | 0 | 2272.2 | 0.4 | 0.5 | 0.6 |
| 10 | 400 | 400 | 0 | 7975.5 | 1.08 | 1.47 | 1.71 |
| 50 | 400 | 400 | 0 | 10263.0 | 3.8 | 4.85 | 5.08 |
| 100 | 400 | 400 | 0 | 8523.3 | 9.25 | 12.58 | 12.84 |
| 250 | 500 | 500 | 0 | 7224.7 | 27.15 | 33.62 | 33.78 |
| 500 | 1000 | 1000 | 0 | 903.5 | 40.78 | 1026.27 | 1030.42 |
| 1000 | 2000 | 788 | 1212 | 77.6 | 78.75 | 102.23 | 108.85 |
