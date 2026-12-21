#!/usr/bin/env python3
"""
CryoSpawn Ghost Proxy Asyncio Scaling Benchmark
Uses an asyncio HTTP server inside the microVM (zero disk I/O, no thread-per-request)
and an asyncio UDS client on the host, scaling total requests >= 2x concurrency
to measure the epoll Ghost Proxy's true high-concurrency ceiling.
"""

import argparse
import asyncio
import base64
import json
import os
import resource
import sys
import time
import requests

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
if BENCH_DIR not in sys.path:
    sys.path.insert(0, BENCH_DIR)

from benchmark_proxy_scaling import (  # noqa: E402
    ROOT_DIR,
    get_host_specs,
    load_dotenv,
    pct,
    ssh_exec,
    wait_for_ssh,
    wait_for_vm_running,
)

GUEST_ASYNC_SERVER = """\
import asyncio

RESP = b"HTTP/1.1 200 OK\\r\\nContent-Length: 2\\r\\nConnection: close\\r\\n\\r\\nok"

async def handle(reader, writer):
    try:
        await asyncio.wait_for(reader.read(1024), timeout=5.0)
        writer.write(RESP)
        await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()

async def main():
    srv = await asyncio.start_server(handle, "0.0.0.0", 80, backlog=2048)
    async with srv:
        await srv.serve_forever()

asyncio.run(main())
"""

GUEST_SERVER_B64 = base64.b64encode(GUEST_ASYNC_SERVER.encode("utf-8")).decode("ascii")
GUEST_SERVER_CMD = (
    f"echo '{GUEST_SERVER_B64}' | base64 -d > /tmp/async_srv.py; "
    "setsid python3 /tmp/async_srv.py </dev/null >/dev/null 2>&1 & "
    "for i in $(seq 1 30); do ss -tln | grep -q ':80 ' && break; sleep 0.2; done"
)


async def async_uds_http_get(uds_path, sem, timeout=10.0):
    async with sem:
        t0 = time.perf_counter()
        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(uds_path), timeout=timeout
            )
            writer.write(b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            await writer.drain()
            resp = await asyncio.wait_for(reader.read(4096), timeout=timeout)
            ok = b"200 OK" in resp
            return ok, (time.perf_counter() - t0) * 1000.0, ("" if ok else "non_200")
        except Exception as e:
            return False, 0.0, type(e).__name__
        finally:
            if writer is not None:
                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:
                    pass


async def run_tier(uds_path, conc, total_requests, timeout=10.0):
    sem = asyncio.Semaphore(conc)
    t_start = time.perf_counter()
    tasks = [async_uds_http_get(uds_path, sem, timeout=timeout) for _ in range(total_requests)]
    outcomes = await asyncio.gather(*tasks)
    elapsed = max(0.001, time.perf_counter() - t_start)

    latencies = [lat for ok, lat, _ in outcomes if ok]
    error_types = {}
    for ok, _, err_name in outcomes:
        if not ok:
            key = err_name or "unknown"
            error_types[key] = error_types.get(key, 0) + 1
    errors = len(outcomes) - len(latencies)
    return {
        "requests": total_requests,
        "succeeded": len(latencies),
        "errors": errors,
        "error_types": error_types,
        "rps": round(len(latencies) / elapsed, 1),
        "p50_ms": round(pct(latencies, 50), 2),
        "p95_ms": round(pct(latencies, 95), 2),
        "p99_ms": round(pct(latencies, 99), 2),
    }


def raise_nofile_limit(target=8192):
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        new_soft = min(max(soft, target), hard)
        if new_soft > soft:
            resource.setrlimit(resource.RLIMIT_NOFILE, (new_soft, hard))
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="CryoSpawn Ghost Proxy Asyncio Scaling Benchmark")
    parser.add_argument("--requests", type=int, default=400, help="Minimum requests per tier (default: 400)")
    args = parser.parse_args()

    raise_nofile_limit(8192)
    load_dotenv()
    port = os.environ.get("CRYOSPAWN_BACKEND_PORT", "9090")
    base_url = f"http://127.0.0.1:{port}/api"
    secret = os.environ.get("CRYOSPAWN_INTERNAL_SECRET", "")
    headers = {"X-User-ID": "1", "X-Role": "admin", "Content-Type": "application/json"}
    if secret:
        headers["X-Internal-Secret"] = secret
    key_path = os.path.join(ROOT_DIR, "ubuntu-24.04.id_rsa")

    try:
        r = requests.get(f"{base_url}/vms?all=true", headers=headers, timeout=3)
        r.raise_for_status()
    except Exception as e:
        print(f"[-] Cannot reach CryoSpawn daemon at {base_url}: {e}")
        sys.exit(1)

    specs = get_host_specs()
    print(f"[*] Host: {specs['cpu_model']} ({specs['cpu_cores']} cores, {specs['ram_gb']} GB RAM, {specs['filesystem']})")

    vm_uuid = None
    results = {"specs": specs, "proxy_concurrency": {}}
    try:
        cr = requests.post(f"{base_url}/vms", headers=headers, json={
            "name": f"bench-async-{int(time.time())}",
            "vcpus": 2,
            "mem_mib": 512,
            "rootfs_gb": 3,
            "expose_ssh": True,
            "expose_http": True,
            "project": "benchmark",
        }, timeout=30)
        cr.raise_for_status()
        vm_uuid = cr.json()["uuid"]
        wait_for_vm_running(base_url, headers, vm_uuid, timeout_s=120.0)

        hx = vm_uuid[3:] if vm_uuid.startswith("vm-") else vm_uuid
        uds_22 = f"/tmp/cryo-{hx}_22.sock"
        uds_80 = f"/tmp/cryo-{hx}_80.sock"
        wait_for_ssh(uds_22, key_path)

        print("[*] Starting asyncio HTTP server inside microVM...")
        res = ssh_exec(uds_22, key_path, GUEST_SERVER_CMD, timeout=15)
        if res.returncode != 0:
            raise RuntimeError(f"Guest asyncio server failed to start: {res.stderr.strip()}")

        for conc in (1, 10, 50, 100, 250, 500, 1000):
            total_reqs = max(args.requests, conc * 2)
            tier = asyncio.run(run_tier(uds_80, conc, total_reqs, timeout=10.0))
            results["proxy_concurrency"][str(conc)] = tier
            print(f"[+] Proxy Async Concurrency={conc} (n={total_reqs}): {tier}")
    finally:
        if vm_uuid:
            try:
                requests.delete(f"{base_url}/vms/{vm_uuid}", headers=headers, timeout=15)
            except Exception:
                pass

    json_path = os.path.join(BENCH_DIR, "results_async.json")
    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(results, jf, indent=2)

    md = [
        "# CryoSpawn Ghost Proxy Asyncio Scaling Results",
        "",
        f"**Host:** {specs['cpu_model']} ({specs['cpu_cores']} cores, {specs['ram_gb']} GB RAM, Linux `{specs['kernel']}`, `{specs['filesystem']}`)",
        f"**Measured:** {specs['timestamp']}",
        "**Setup:** 2 vCPU microVM · in-memory `asyncio` guest server (`backlog=2048`) · `asyncio` UDS host client (`requests >= 2 * concurrency`)",
        "",
        "| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for conc, d in results["proxy_concurrency"].items():
        md.append(f"| {conc} | {d['requests']} | {d['succeeded']} | {d['errors']} | {d['rps']} | {d['p50_ms']} | {d['p95_ms']} | {d['p99_ms']} |")

    md_path = os.path.join(BENCH_DIR, "RESULTS_async.md")
    with open(md_path, "w", encoding="utf-8") as mf:
        mf.write("\n".join(md) + "\n")
    print(f"[+] Saved results to {json_path} and {md_path}")


if __name__ == "__main__":
    main()
