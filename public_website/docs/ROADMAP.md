# CryoSpawn roadmap and implementation status

This roadmap summarizes what the repository currently implements and what remains. For exact runtime behavior, use the linked guides and source files.

## Implemented in this checkout

- C++17 daemon using Firecracker's local API socket to create, cold-start, restart, hibernate, and resume VMs.
- Reusable VM slots, random UUID-based public IDs, SQLite persistence, startup reconciliation, and a child-process reaper.
- Per-VM `/30` TAP addressing, IPv4 forwarding/NAT, baseline isolation rules, same-owner links, and consent-based cross-user peering tokens.
- Unix-socket Ghost Proxies for enabled SSH/HTTP/HTTPS ports, optional TCP host-port forwarding, and connection-triggered wake/start.
- Packet-triggered wake-up for linked VMs and a scheduler for five-field cron wake/sleep and activity-based idle hibernation.
- Per-VM writable ext4 root disks, attachable ext4 data volumes, and hibernation snapshots.
- Flask tenant login/registration/password management, projects, session-scoped APIs, a dashboard, and a PTY-backed browser SSH console.
- Shared resource quotas for root-disk storage, data-volume storage, and per-user VM count.
- Separate host-admin panel for daemon lifecycle/logs, telemetry, emergency operations, global VM actions, RootFS/Kernel selection, chroot, SQL, users, and quota controls.
- Interactive Debian/Ubuntu installer, systemd service registration, and `cryospawn` / `cryospawn-ctl` service-control commands.
- Nginx script for optional dashboard/WebSocket and VM HTTP hostname routing.
- Cloudflare Tunnel deployment guidance and a static interactive architecture flow map.

## Remaining work

### Deployment and security hardening

- Tune and document the Gunicorn deployment for production workload and security requirements; the installer currently configures one `gthread` worker per Flask app.
- Audit host-admin authorization, CSRF/session protections, trusted-header boundaries, and browser-console security.
- Define a supported installation/update/backup process for the daemon, guest images, snapshots, and shared database.
- Add explicit host resource admission/quotas for CPU and RAM; the current quota system covers disk sizes and VM count only.
- Validate the host firewall behavior on supported distributions, including IPv6 and additional private LAN ranges.
- Add durable audit logging for host-admin actions and tenant lifecycle operations.

### VM and networking capabilities

- Define snapshot compatibility/versioning and safe export/restore workflows.
- Add cross-host networking only with an authenticated overlay and explicit tenant boundaries; current peering tokens link guests on the same host only.
- Expand link policy to support per-link ports and review whether subnet NAT is needed for the supported guest images.
- Improve quota reservation/concurrency handling and provide more complete resource accounting.

### Documentation and tests

- Keep the documentation and interactive map synchronized with code changes.
- Add API contract tests for the daemon, admin routes, schedules, and quota boundaries.
- Exercise the complete boot → hibernate → wake → delete lifecycle on supported Firecracker/KVM hosts.

## Guides

- [Setup](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/SETUP.md)
- [Architecture](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/DESIGN.md)
- [API](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/API.md)
- [Known limits](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/KNOWN-ISSUES.md)
