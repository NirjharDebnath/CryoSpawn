#!/usr/bin/env python3
"""
CryoSpawn Ghost Proxy Scaling Benchmark (ThreadingHTTPServer Guest)
Imports shared helpers from benchmark_cryospawn.py and uses a multithreaded
HTTP server inside the microVM to measure proxy concurrency scaling.
"""

import argparse
import concurrent.futures
import json
import os
import sys
import time
import requests

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
if BENCH_DIR not in sys.path:
    sys.path.insert(0, BENCH_DIR)

from benchmark_cryospawn import (  # noqa: E402
    ROOT_DIR,
    get_host_specs,
    load_dotenv,
    pct,
    ssh_exec,
    uds_http_get,
    wait_for_ssh,
    wait_for_vm_running,
)

GUEST_CMD = (
    "setsid python3 -c 'from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler; "
    "ThreadingHTTPServer.request_queue_size = 512; ThreadingHTTPServer.daemon_threads = True; "
    "ThreadingHTTPServer((\"\", 80), SimpleHTTPRequestHandler).serve_forever()' "
    "</dev/null >/dev/null 2>&1 & "
    "for i in $(seq 1 30); do ss -tln | grep -q ':80 ' && break; sleep 0.2; done"
)


def main():
    parser = argparse.ArgumentParser(description="CryoSpawn Ghost Proxy Scaling Benchmark")
    parser.add_argument("--requests", type=int, default=400, help="HTTP requests per concurrency tier (default: 400)")
    args = parser.parse_args()

    load_dotenv()
    port = os.environ.get("CRYOSPAWN_BACKEND_PORT", "9090")
    base_url = f"http://127.0.0.1:{port}/api"
    secret = os.environ.get("CRYOSPAWN_INTERNAL_SECRET", "")
    headers = {"X-User-ID": "1", "X-Role": "admin", "Content-Type": "application/json"}
    if secret:
        headers["X-Internal-Secret"] = secret
    key_path = os.path.join(ROOT_DIR, "ubuntu-24.04.id_rsa")

    try:
        requests.get(f"{base_url}/vms?all=true", headers=headers, timeout=3).raise_for_status()
    except Exception as e:
        print(f"[-] Cannot reach CryoSpawn daemon at {base_url}: {e}")
        sys.exit(1)

    specs = get_host_specs()
    print(f"[*] Host: {specs['cpu_model']} ({specs['cpu_cores']} cores, {specs['ram_gb']} GB RAM, {specs['filesystem']})")

    vm_uuid = None
    results = {"specs": specs, "proxy_concurrency": {}}
    try:
        cr = requests.post(f"{base_url}/vms", headers=headers, json={
            "name": f"bench-vm-{int(time.time())}", "vcpus": 1, "mem_mib": 512, "rootfs_gb": 3,
            "expose_ssh": True, "expose_http": True, "project": "benchmark",
        }, timeout=30)
        cr.raise_for_status()
        vm_uuid = cr.json()["uuid"]
        wait_for_vm_running(base_url, headers, vm_uuid, timeout_s=120.0)

        hx = vm_uuid[3:] if vm_uuid.startswith("vm-") else vm_uuid
        uds_22 = f"/tmp/cryo-{hx}_22.sock"
        uds_80 = f"/tmp/cryo-{hx}_80.sock"
        wait_for_ssh(uds_22, key_path)
        ssh_exec(uds_22, key_path, GUEST_CMD, timeout=15)

        for conc in (1, 10, 50, 100, 250, 500, 1000, 2500, 10000):
            latencies = []
            errors = 0
            t_start = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=conc) as pool:
                futs = [pool.submit(uds_http_get, uds_80, 10.0) for _ in range(args.requests)]
                for fut in concurrent.futures.as_completed(futs):
                    try:
                        ok, lat = fut.result()
                        if ok:
                            latencies.append(lat)
                        else:
                            errors += 1
                    except Exception:
                        errors += 1
            elapsed = max(0.001, time.perf_counter() - t_start)
            results["proxy_concurrency"][str(conc)] = {
                "requests": args.requests,
                "succeeded": len(latencies),
                "errors": errors,
                "rps": round(len(latencies) / elapsed, 1),
                "p50_ms": round(pct(latencies, 50), 2),
                "p95_ms": round(pct(latencies, 95), 2),
                "p99_ms": round(pct(latencies, 99), 2),
            }
            print(f"[+] Proxy Concurrency={conc}: {results['proxy_concurrency'][str(conc)]}")
    finally:
        if vm_uuid:
            try:
                requests.delete(f"{base_url}/vms/{vm_uuid}", headers=headers, timeout=15)
            except Exception:
                pass

    with open(os.path.join(BENCH_DIR, "results_scaling.json"), "w", encoding="utf-8") as jf:
        json.dump(results, jf, indent=2)

    md = [
        "# CryoSpawn Ghost Proxy Scaling Results",
        "",
        f"**Host:** {specs['cpu_model']} ({specs['cpu_cores']} cores, {specs['ram_gb']} GB RAM, Linux `{specs['kernel']}`, `{specs['filesystem']}`)",
        f"**Measured:** {specs['timestamp']}",
        "",
        "| Concurrency | Requests | Succeeded | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for conc, d in results["proxy_concurrency"].items():
        md.append(f"| {conc} | {d['requests']} | {d['succeeded']} | {d['errors']} | {d['rps']} | {d['p50_ms']} | {d['p95_ms']} | {d['p99_ms']} |")

    with open(os.path.join(BENCH_DIR, "RESULTS_scaling.md"), "w", encoding="utf-8") as mf:
        mf.write("\n".join(md) + "\n")
    print(f"[+] Saved results to {BENCH_DIR}/results_scaling.json and {BENCH_DIR}/RESULTS_scaling.md")


if __name__ == "__main__":
    main()
