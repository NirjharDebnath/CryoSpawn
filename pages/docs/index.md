# CryoSpawn documentation

CryoSpawn runs Linux Firecracker MicroVMs on a Linux host. The C++ daemon manages guest processes, disks, and networking. A Flask application provides tenant login and the dashboard. A separate host-admin application controls the daemon and host files.

> **In one request:** A browser reaches the Flask dashboard. Flask checks the user's session and forwards VM API calls to the C++ daemon, which binds to loopback by default. The daemon configures Firecracker, attaches a private TAP interface and disk, and starts the guest. When enabled, a Ghost Proxy exposes guest ports through local Unix sockets and can resume a hibernated guest when a connection arrives.

[Open the Animated Flow Map →](../flow/){ .md-button .md-button--primary }
[← Back to Landing Page](../){ .md-button }
[Open Users Dashboard ↗](https://cryospawn.zibai.space/dashboard){ .md-button }

## Quick service map

| Service | Default address | What it does |
| --- | --- | --- |
| Tenant dashboard | `0.0.0.0:8080` | Login, projects, VM/volume/network UI, web console, and tenant API proxy. |
| C++ daemon | `127.0.0.1:9090` | VM and volume API, Firecracker lifecycle, TAP/firewall setup, Ghost Proxies, and scheduler. |
| Host admin | `0.0.0.0:9091` | Host-level daemon control, images, database, quotas, and cross-tenant operations. Do not expose publicly. |
| Nginx (optional) | `:80` | Routes platform hostnames to the tenant dashboard and VM hostnames to VM HTTP sockets. |
| Cloudflare Tunnel (optional) | outbound tunnel | Can route public HTTPS hostnames to local Nginx without router port forwarding. |

The daemon binds to loopback by default, but `CRYOSPAWN_BACKEND_HOST` (or `--host`) can change that; keep it private unless you have deliberately secured direct daemon access. The frontend and admin Flask servers bind to all interfaces by default; use host firewall rules to control who can reach them. The Nginx script's `admin.*` hostname goes to the **tenant** frontend, not to the host admin on port `9091`.

## How traffic reaches a guest

```mermaid
sequenceDiagram
    participant B as Browser or client
    participant CF as Optional Cloudflare Tunnel
    participant N as Optional Nginx :80
    participant F as Tenant frontend :8080
    participant D as C++ daemon :9090
    participant G as Ghost Proxy
    participant V as Firecracker guest
    B->>CF: HTTPS (only when public ingress is configured)
    CF->>N: HTTP on the host's local port 80
    alt Dashboard API or web console
        N->>F: Forward request / WebSocket upgrade
        F->>D: Authenticated API request with trusted headers
    else VM HTTP hostname
        N->>G: Unix socket /tmp/cryo-<hex>_80.sock
        G->>D: Resume hibernated VM or start stopped VM
        G->>V: Relay TCP stream to guest port 80
    end
```

Cloudflare and Nginx are optional. The VM service route uses Nginx only when that host-side ingress is installed; the API, frontend, and admin processes do not configure DNS records.

## Read the guides in this order

1. [Setup & operations](SETUP.md) — prerequisites, actual guest assets, build steps, service startup, first login, and tests.
2. [Architecture & design](DESIGN.md) — component boundaries, identity/addressing, network rules, Ghost Proxy, lifecycle, persistence, and recovery.
3. [HTTP & WebSocket API](API.md) — routes, authentication, request shapes, and admin API groups.
4. [Browser SSH console](CONSOLE.md) — ownership checks and the WebSocket-to-PTY-to-SSH path.
5. [Host admin panel](ADMIN.md) — daemon controls, image management, quotas, SQL, and host-level safety.
6. [Cloudflare & Nginx ingress](DNS.md) — optional hostname routing and public access.
7. [Known issues & status](KNOWN-ISSUES.md) — behavior and limits to consider before deployment.
8. [Roadmap](ROADMAP.md) — implemented capabilities and work that remains.

## Useful quick facts

- VM IDs look like `vm-` plus eight random hexadecimal characters. Slot numbers are internal and can be reused.
- Every VM receives an isolated `172.16.x.x/30` subnet and a `cryo-<hex>` TAP device.
- Standard guest service sockets are created only when the corresponding SSH/HTTP/HTTPS exposure flag is enabled.
- Network links between tenants can be explicitly shared by issuing and redeeming a limited-use peering token.
- Hibernation preserves the guest disk and snapshot files but stops the Firecracker process. Wake-up can also be requested by API or linked VM traffic.
- VM, link, and volume state is stored in `cryospawn.db`; users, projects, and quota settings share that database.
- The default first tenant account is `admin` / `admin123`. Replace it before exposing the dashboard.
- The sample asset script downloads a kernel/rootfs pair; manually supplied assets must also be compatible with each other and the host's Firecracker version.
