# CryoSpawn roadmap and implementation status

This roadmap summarizes what the repository currently implements and what remains. The core single-host hypervisor, tenant/admin web apps, networking, benchmarks, and paper are feature-complete; remaining items are optional future scaling and hardening enhancements.

## Implemented in this checkout

- **C++17 Hypervisor Daemon**: Firecracker local API socket lifecycle (`create`, `cold-start`, `restart`, `hibernate`, `resume`), reusable VM slots, random UUID-based public IDs, SQLite persistence, PID persistence across wake/restart, startup reconciliation, and a child-process reaper.
- **Networking & Zero-Trust Isolation**: Per-VM `/30` TAP addressing, IPv4 forwarding/NAT, baseline isolation rules, same-owner links, and consent-based cross-user peering tokens.
- **Ghost Proxies & Wake-on-Packet**: Unix-socket Ghost Proxies for enabled SSH/HTTP/HTTPS ports, optional TCP host-port forwarding, connection-triggered wake/start, packet-triggered wake-up for linked VMs, and a scheduler for five-field cron wake/sleep and idle hibernation.
- **Storage & Snapshots**: Per-VM writable ext4 root disks, attachable ext4 data volumes, and sparse hibernation memory snapshots (`fallocate` hole punching).
- **Tenant Web Frontend (Flask + Gunicorn)**: Login/registration/password management, project scoping, session-scoped APIs, server-side session invalidation for deleted users, `Cache-Control: no-store` logout protection, PTY-backed WebSocket SSH console (`ws_console`) with low-latency tuning, Alpine Moonlight/Daylight themes, Crystal Crane branding, pre-compiled Tailwind CSS, and a local `/home` landing page.
- **Host Admin Panel**: Separate root panel for daemon lifecycle/logs, telemetry, emergency operations, global VM actions, RootFS/Kernel selection, chroot, SQL explorer, user management, and quota controls.
- **Resource Quotas**: Shared quotas for root-disk storage, data-volume storage, and per-user VM count.
- **Deployment & Ingress**: Interactive Debian/Ubuntu installer, systemd service registration, `cryospawn` / `cryospawn-ctl` CLI, Nginx reverse proxy with WebSocket support, wildcard VM HTTP hostname routing, and LAN path-based `/vm/<hex>/` HTTP proxy routing, plus Cloudflare Tunnel guidance.
- **Public Site, Benchmarks, Paper & CI**: GitHub Pages landing site and interactive architecture flow map (`public_website/`), Python/C++ benchmark suite (`benchmarks/`), IEEE-format paper (`paper/`), C++/Python/DOM test suites (`tests/`), and GitHub Actions CI & Pages workflows (`.github/workflows/`).

## Remaining work (optional / future)

### Deployment and security hardening

- Scale Gunicorn beyond the single `gthread` worker per Flask app if high-concurrency multi-tenant traffic requires it (moving in-memory state/locks to shared storage).
- Audit host-admin authorization, CSRF/session protections, and trusted-header boundaries for multi-admin environments.
- Define a formal backup/upgrade workflow for guest images, snapshots, and `cryospawn.db`.
- Add explicit host admission quotas for CPU and RAM (current quotas cover disk sizes and VM count).
- Validate host firewall behavior across additional Linux distributions, IPv6, and custom LAN ranges.
- Add durable audit logging for host-admin actions and tenant lifecycle operations.

### VM and networking capabilities

- Define snapshot compatibility/versioning and safe export/restore workflows across kernel/Firecracker upgrades.
- Add cross-host networking with an authenticated overlay and explicit tenant boundaries (current peering tokens link guests on the same host only).
- Expand link policy to support per-link ports and review whether subnet NAT is needed for supported guest images.
- Improve quota reservation/concurrency handling and per-VM resource accounting.

### Documentation and tests

- Add end-to-end API contract tests for admin routes, cron schedules, and quota edge cases on live Firecracker/KVM hosts.

## Guides

- [Setup](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/SETUP.md)
- [Architecture](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/DESIGN.md)
- [API](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/API.md)
- [Known limits](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/KNOWN-ISSUES.md)
