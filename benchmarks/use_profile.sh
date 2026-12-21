#!/usr/bin/env bash
# Capture Linux USE-method (Utilization, Saturation, Errors) metrics while running a workload.
# Usage: bash benchmarks/use_profile.sh [command ...]
# Example:
#   bash benchmarks/use_profile.sh .venv/bin/python benchmarks/benchmark_proxy_async.py

set -euo pipefail

STAMP="$(date +%Y%m%d-%H%M%S)"
OUT_DIR="/tmp/cryospawn-use-${STAMP}"
mkdir -p "${OUT_DIR}"

echo "[*] USE profile logs: ${OUT_DIR}"
echo "[*] Baseline snapshot:"
uptime | tee "${OUT_DIR}/uptime_before.txt"
free -h | tee "${OUT_DIR}/free_before.txt"

PIDS=()
cleanup() {
    for pid in "${PIDS[@]:-}"; do
        kill "${pid}" 2>/dev/null || true
    done
    wait 2>/dev/null || true
}
trap cleanup EXIT

# CPU: per-core utilization & per-process CPU
mpstat -P ALL 1 > "${OUT_DIR}/mpstat.log" 2>&1 &
PIDS+=($!)
pidstat -u -p ALL 1 > "${OUT_DIR}/pidstat.log" 2>&1 &
PIDS+=($!)

# Disk: blocked threads (b column) & device utilization
vmstat 1 > "${OUT_DIR}/vmstat.log" 2>&1 &
PIDS+=($!)
iostat -xz 1 > "${OUT_DIR}/iostat.log" 2>&1 &
PIDS+=($!)

# Network: per-interface throughput & utilization
sar -n DEV 1 > "${OUT_DIR}/sar_net.log" 2>&1 &
PIDS+=($!)

# Memory: periodic free -h snapshots
(
    while true; do
        date +"--- %H:%M:%S ---"
        free -h
        sleep 2
    done
) > "${OUT_DIR}/free_timeline.log" 2>&1 &
PIDS+=($!)

# Give collectors a moment to emit their first header/line
sleep 1

echo ""
if [ "$#" -gt 0 ]; then
    echo "[*] Running workload: $*"
    set +e
    "$@" 2>&1 | tee "${OUT_DIR}/workload.log"
    WL_RC=${PIPESTATUS[0]}
    set -e
    echo "[*] Workload exited with status ${WL_RC}"
else
    echo "[*] No workload command given; collecting idle baseline for 10 seconds..."
    sleep 10
    WL_RC=0
fi

# One extra tick to capture recovery/cache state
sleep 1
cleanup
trap - EXIT

echo ""
echo "[*] Post-run snapshot:"
uptime | tee "${OUT_DIR}/uptime_after.txt"
free -h | tee "${OUT_DIR}/free_after.txt"

echo ""
echo "[*] Logs saved under ${OUT_DIR}:"
ls -lh "${OUT_DIR}"
exit "${WL_RC}"
