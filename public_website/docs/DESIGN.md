# CryoSpawn architecture and design

This guide explains how the code in this repository is split up, how a request reaches a MicroVM, and where each part keeps state. It describes the implementation in this checkout; it is not a claim that CryoSpawn is a production-hardened public cloud.

## At a glance

CryoSpawn has three local services:

| Service | Default address | Main job |
| --- | --- | --- |
| C++ daemon | `127.0.0.1:9090` by default | Owns VM lifecycle, Firecracker processes, virtual networking, Ghost Proxies, and VM/volume/link/token records in SQLite. Bind host is configurable. |
| Tenant frontend | `0.0.0.0:8080` | Authenticates users, serves the dashboard, applies tenant checks and quotas, and forwards API calls to the daemon. |
| Host admin | `0.0.0.0:9091` | Controls the daemon and host files, and provides host-wide administration. Keep this service private. |

The daemon launches one Firecracker process for each running MicroVM. It connects each guest to the host with its own TAP interface and `/30` network. When a VM is hibernated, the guest's memory and device state are saved to disk and its Firecracker process is stopped. A Ghost Proxy accepts traffic on a local Unix socket, starts or resumes the VM when needed, and relays the connection to the guest.

```mermaid
flowchart LR
    Browser["Browser"] -->|session HTTP / WebSocket| Frontend["Tenant frontend :8080"]
    Frontend -->|loopback HTTP + trusted identity| Daemon["C++ daemon :9090"]
    Admin["Host admin :9091"] -->|host control + daemon API| Daemon
    Daemon -->|Firecracker API over Unix socket| FC["Firecracker process"]
    FC --> Guest["Linux guest"]
    Guest <-->|TAP + /30| HostNet["Host Linux networking"]
    Browser -->|optional public ingress| Cloudflare["Cloudflare Tunnel"]
    Cloudflare --> Nginx["Nginx :80"]
    Nginx -->|dashboard host| Frontend
    Nginx -->|VM hostname / local socket| Ghost["Ghost Proxy"]
    Ghost -->|guest TCP port| Guest
    Frontend --> DB[("cryospawn.db")]
    Daemon --> DB
    Admin --> DB
```

The Cloudflare Tunnel and Nginx are optional deployment components; neither is configured by the VM daemon. The admin service is not part of the public ingress route.

## Component responsibilities

### C++ daemon

`internal/main.cpp` reads the selected kernel, root filesystem, project directory, database path, backend host, and port, registers the HTTP routes, and listens on loopback by default. `internal/server.hpp` implements the authenticated JSON API. `internal/orchestrator.hpp` owns the in-memory VM map, starts and stops Firecracker, coordinates hibernation and wake-up, and starts the reaper and schedule workers.

Other daemon modules:

| File | Responsibility |
| --- | --- |
| [`internal/config.hpp`](https://github.com/NirjharDebnath/CryoSpawn/blob/main/internal/config.hpp) | Resolves paths and settings from environment variables, `.env`, or defaults; creates the internal shared secret when one is not configured. |
| [`internal/database.hpp`](https://github.com/NirjharDebnath/CryoSpawn/blob/main/internal/database.hpp) | Creates and migrates daemon tables, persists lifecycle state, and uses SQLite WAL mode. |
| [`internal/network.hpp`](https://github.com/NirjharDebnath/CryoSpawn/blob/main/internal/network.hpp) | Creates TAP devices and installs host forwarding, NAT, isolation, and VM-link rules. |
| [`internal/proxy.hpp`](https://github.com/NirjharDebnath/CryoSpawn/blob/main/internal/proxy.hpp) | Accepts Unix-socket and optional TCP connections, wakes or starts a guest, and relays bytes. |
| [`internal/wake_listener.hpp`](https://github.com/NirjharDebnath/CryoSpawn/blob/main/internal/wake_listener.hpp) | When running with root privileges, observes host IPv4 packets and requests wake-up for traffic to a linked, hibernated VM. |
| [`internal/api.hpp`](https://github.com/NirjharDebnath/CryoSpawn/blob/main/internal/api.hpp) | Sends HTTP requests to a Firecracker API Unix socket. |

The daemon binds to `127.0.0.1` by default; `CRYOSPAWN_BACKEND_HOST` or `--host` can change its bind host. Each API request must include the internal shared secret and a positive `X-User-ID`; the daemon uses `X-Role: admin` to determine administrative visibility. The tenant frontend supplies these headers after validating the browser session. Keep the daemon private, especially if changing its default bind address, and do not treat caller-supplied identity headers as trustworthy outside that local boundary.

### Tenant frontend and dashboard

`frontend/app.py` serves the HTML under `frontend/ui/`, stores password hashes and web sessions, owns user and project routes, enforces resource quotas before VM/volume creation, and proxies the daemon API. User-specific resources are scoped by the signed Flask session. The frontend removes identity headers sent by the browser and inserts its own `X-User-ID`, `X-Role`, and `X-Internal-Secret`.

The dashboard's JavaScript polls VM, link, and volume data every two seconds and the resource summary every five seconds. The web console uses a separate authenticated WebSocket route and a PTY-backed SSH connection; see [Web console](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/CONSOLE.md).

### Host admin

`admin/app.py` and its route modules run separately from the tenant frontend. The panel can start, stop, and restart the daemon; select a kernel and root filesystem; mount and edit images; inspect or execute SQL; manage users and quotas; and open host-wide VM consoles. It binds to all interfaces by default and has host-level control when run as root. Restrict access with a host firewall and never publish port `9091` through Nginx or a tunnel.

### Firecracker and guest processes

For each new VM, the daemon forks and executes `firecracker --api-sock /tmp/cryo-<hex>.socket`. It configures the kernel, a per-VM writable root disk, attached volumes, the TAP NIC, and CPU/memory through Firecracker's local HTTP API. The guest then boots its own Linux kernel and userspace. A hibernated guest has no Firecracker process; its disk and snapshot files remain on the host.

## VM identity, address allocation, and disks

The database `slot_id` is an internal reusable slot, not the public VM identifier. A public identifier is generated as `vm-` plus eight random hexadecimal characters. That identifier determines the TAP name and host-side filenames, for example `vm-da05a06c` → `cryo-da05a06c`.

The network addresses are derived from the slot:

```text
base       = slot_id * 4
subnet     = 172.16.<base / 256>.<base % 256>/30
host/TAP   = subnet + 1
guest      = subnet + 2
broadcast  = subnet + 3
```

| Slot | Subnet | Host TAP address | Guest address | Guest MAC |
| ---: | --- | --- | --- | --- |
| 0 | `172.16.0.0/30` | `172.16.0.1` | `172.16.0.2` | `06:00:AC:10:00:02` |
| 1 | `172.16.0.4/30` | `172.16.0.5` | `172.16.0.6` | `06:00:AC:10:00:06` |
| 64 | `172.16.1.0/30` | `172.16.1.1` | `172.16.1.2` | `06:00:AC:10:01:02` |

The MAC is generated from the same slot arithmetic; it is not derived from the random VM UUID. Slots range from 0 through 16383 in the address calculator and are reused when free.

The daemon copies the selected base `.ext4` image to `instances/cryo-<hex>_rootfs.ext4` on first boot. It uses `cp --reflink=auto --sparse=always` where supported, then expands the image to the VM's requested size with `truncate`, `e2fsck`, and `resize2fs`. The guest disk is a private writable copy; do not assume snapshots are portable across arbitrary host, kernel, or Firecracker versions.

Optional ext4 data volumes live at `volumes/vol_<id>.ext4`. Firecracker receives each attached volume as an additional drive. Attaching or detaching a volume from a running VM restarts its Firecracker process so the updated drive list can be applied. For a hibernated VM, the existing snapshot is invalidated and the VM becomes stopped so its next start can reconfigure the drives.

## Network isolation and VM links

The daemon discovers the host's default network interface and, when run as root, enables IPv4 forwarding. It adds a NAT masquerade rule for guest egress and installs baseline rules that:

1. Allow established/related forwarding and DNAT-marked cryo-to-cryo traffic.
2. Drop other forwarded traffic between `cryo+` interfaces destined for `172.16.0.0/16`.
3. Reject guest forwarding to the configured private address ranges `192.168.0.0/16` and `10.0.0.0/8`.
4. Reject new inbound host traffic from cryo TAPs while allowing established/related replies.

Each TAP also gets an outbound forwarding allow rule. The system's firewall changes are host-wide iptables rules; they are not a separate network namespace or a substitute for reviewing the host's existing firewall policy. The code only names the two private LAN ranges above, so do not interpret this as a complete RFC 1918 or IPv6 firewall.

Creating a direct link between two VMs adds reciprocal forwarding rules and masquerade rules for the two TAPs. Direct links are limited to VMs with the same owner. VMs in different projects can be directly linked only if both opt in to inter-project routing. For cross-account links, a VM owner can issue a limited-use peering token; another user redeems it for one of their VMs. Tokens are stored as hashes and can expire, be use-limited, or be revoked. Redeeming a token is explicit consent to bridge those guests. This creates a network path between the linked guests; only link VMs you trust.

When the daemon starts as root, its packet listener can wake a hibernated destination when it sees IPv4 traffic from a VM with a persisted link to that destination. The listener does not wake arbitrary unrelated VMs. It requires the destination's hibernated status and both VMs to be known to the daemon.

## Ghost Proxy, Unix sockets, and Nginx

For each enabled standard service, the daemon creates a local stream socket:

| Guest port | Host Unix socket |
| ---: | --- |
| 22 (SSH) | `/tmp/cryo-<hex>_22.sock` |
| 80 (HTTP) | `/tmp/cryo-<hex>_80.sock` |
| 443 (HTTPS) | `/tmp/cryo-<hex>_443.sock` |

The listener is a bridge, not an HTTP server or TLS terminator. It accepts a local connection, checks whether the VM is hibernated or stopped, asks the VM manager to resume or cold-start it, waits briefly, and retries a TCP connection to the guest address and requested port. Two relay directions copy the connection data and propagate half-closes. A listener is started only for an enabled service; the Unix socket is created with mode `0666`, so local host access to exposed sockets is intentionally broad.

When SSH exposure is enabled, the daemon also opens a TCP Ghost Proxy on `0.0.0.0:2200+slot_id`. This host port is separate from the Unix socket and may be reachable from the LAN depending on host firewall rules. Arbitrary custom ports can be requested through the proxy API; an optional `host_port` starts an additional TCP listener on all interfaces. Custom proxy listeners are held in memory and do not persist across daemon restarts.

Nginx is an optional HTTP-facing router in front of these Unix sockets:

```mermaid
sequenceDiagram
    participant Client
    participant CF as Optional Cloudflare Tunnel
    participant N as Nginx :80
    participant F as Flask :8080
    participant S as VM Unix socket
    participant G as Ghost Proxy
    participant V as Guest :80
    Client->>CF: HTTPS request (if public ingress is configured)
    CF->>N: HTTP to 127.0.0.1:80
    alt platform hostname (cryospawn.* / app.* / admin.*)
        N->>F: Proxy HTTP and WebSocket upgrade
    else VM hostname with an 8-hex identifier
        N->>S: /tmp/cryo-<hex>_80.sock
        S->>G: Accepted stream
        G->>V: Wake/start if needed, connect to guest port :80 
        V->>Client: Response relayed back through Ghost Proxy and Nginx
    end
```

The current Nginx script sends `cryospawn.*`, `app.*`, and `admin.*` hostnames to the tenant frontend on port `8080`; it does **not** send them to the host admin panel on `9091`. Its VM server block accepts an optional `cryo-` prefix before an eight-character lowercase hex VM ID, followed by a domain. It also retains the legacy `vm<number>.cryo` form via a compatibility symlink. The Nginx script listens on port `80` only; Cloudflare can terminate browser TLS at its edge and forward tunnel traffic to this local HTTP listener.

`nginx/server.sh` writes `/etc/nginx/conf.d/cryospawn.conf`, tests and reloads Nginx, and, when a systemd unit is present, disables Nginx's `PrivateTmp` so the service can see Ghost Proxy sockets in the host's `/tmp`. Review the generated config and host firewall before deployment. See [Cloudflare and Nginx ingress](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/DNS.md).

## Lifecycle and recovery

```mermaid
stateDiagram-v2
    [*] --> booting: create VM
    booting --> running: Firecracker InstanceStart succeeds
    running --> hibernated: pause + write snapshot + stop process
    hibernated --> waking: traffic / API wake
    waking --> running: snapshot loaded and resumed
    stopped --> booting: cold start
    running --> restarting: restart or running-volume change
    restarting --> booting: replace Firecracker process
    running --> terminating: delete
    hibernated --> terminating: delete
    terminating --> [*]: remove resources
```

The API persists status in SQLite and the daemon keeps the active VM objects in memory. Hibernation pauses Firecracker, writes a full state snapshot and RAM file under `instances/`, marks the VM hibernated, registers its IP for packet wake-up, and kills the Firecracker process. The TAP, writable root disk, volume associations, and Ghost Proxy listeners remain.

The daemon's reaper checks child-process exits about once per second. It preserves resources for expected hibernation/restart/stop transitions; for unexpected exits it removes the VM's TAP, proxy sockets, instance disk, snapshots, database row, and links. On daemon startup, `reconcile_state()` checks stored PIDs and files, adopts surviving processes, retains hibernated/stopped VMs with a valid root disk, marks incomplete hibernation snapshots stopped, and cleans stale records. The daemon then restores proxy listeners for currently exposed ports.

The scheduler checks about every 15 seconds. It supports five-field local-time cron expressions for wake and sleep, per-VM idle timeouts, an admin-configurable global idle timeout, and an admin-controlled `prevent_hibernation` flag. Idle detection considers proxy connections/activity, TAP byte counts, and Firecracker CPU ticks; scheduled sleep waits until there are no active proxy connections. This is best-effort host-side scheduling, not a durable external scheduler.

## State and files

`cryospawn.db` is shared by the daemon, frontend, and admin panel. The daemon creates `vms`, `network_links`, `volumes`, peering-token records, and `settings`; the frontend creates `users`, `projects`, and `quotas`. The database uses SQLite WAL mode. Password hashes are owned by the frontend and are not read by the daemon.

| Path | Purpose |
| --- | --- |
| `vmlinux/` | Kernel files selectable by the host admin panel. The daemon default is `vmlinux/ubuntu-vmlinux.bin`. |
| `rootfs/` | Base ext4 guest images; the daemon default is `rootfs/ubuntu-rootfs.ext4`. |
| `instances/` | Per-VM root disks and hibernation `.snap` / `.ram` files. |
| `volumes/` | Additional ext4 volumes. |
| `cryospawn.db`, `-wal`, `-shm` | Shared database and SQLite sidecar files. |
| `/tmp/cryo-<hex>.socket` | Firecracker API socket. |
| `/tmp/cryo-<hex>_<port>.sock` | Ghost Proxy Unix listener for an exposed guest service. |
| `logs/cryospawn.log` | Daemon output when launched by the admin panel. |

## Source map and further reading

- [Installer, systemd services, and controller CLI](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/SETUP.md#interactive-installer)
- [Setup and asset requirements](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/SETUP.md)
- [HTTP and WebSocket API](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/API.md)
- [Tenant web console](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/CONSOLE.md)
- [Host administration](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/ADMIN.md)
- [Cloudflare Tunnel and Nginx](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/DNS.md)
- [Operational limits](https://github.com/NirjharDebnath/CryoSpawn/blob/main/public_website/docs/KNOWN-ISSUES.md)
