# CryoSpawn

![CryoSpawn Banner](assets/banner.png)

CryoSpawn is a Linux host for managing Firecracker MicroVMs. A C++ daemon controls Firecracker and per-VM TAP networks; a Flask tenant dashboard provides user and project management; an optional host admin panel manages the daemon and host images. Guests are isolated by default, with consent-based cross-account links available through limited-use peering tokens. Optional Ghost Proxies expose guest services through Unix sockets and can start or resume guests when traffic arrives.

## What runs where

| Component | Default address | Purpose |
| --- | --- | --- |
| Tenant dashboard (`frontend/`) | `0.0.0.0:8080` | Browser login, VM dashboard, user/project APIs, API proxy, and web console. |
| VM daemon (`internal/`) | `127.0.0.1:9090` | Firecracker lifecycle, networking, VM API, Ghost Proxy, and persistent VM state. |
| Host admin (`admin/`) | `0.0.0.0:9091` | Private host control, RootFS/Kernel management, quotas, SQLite tools, and global VM operations. |

Nginx and Cloudflare Tunnel are optional ingress components. Nginx routes the dashboard to `:8080` and VM hostnames to local Ghost Proxy sockets. The daemon itself does not configure DNS or public ingress. Keep the host admin port private.

## Quick start

**Requirements:** Linux with KVM (`/dev/kvm`), a compatible Firecracker executable, C++17 compiler and SQLite development headers, networking/filesystem utilities, and Python 3. See [Setup](public_website/docs/SETUP.md) for the full list and configuration notes.

For an interactive installation that configures Firecracker, assets, secrets, systemd services, and optional Nginx/Cloudflare ingress, see the [installer guide](public_website/docs/SETUP.md#interactive-installer). The installer can optionally remove documentation and benchmark files at the end; choose **No** to keep them.

For a manual setup, prepare a virtual environment and build the daemon:

```bash
# Create an isolated Python environment and install the app dependencies.
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

# Build the C++ daemon and download the default guest assets.
bash utils/cryo_server_compile.sh
bash utils/download_assets.sh
```

The asset downloader currently fetches Firecracker CI kernel and Ubuntu 22.04 rootfs images (with older quickstart fallbacks). It does not install Firecracker itself.

Start the private host admin panel and set a non-default password:

```bash
export CRYOSPAWN_ADMIN_PASSWORD='replace-with-a-long-random-password'
sudo --preserve-env=CRYOSPAWN_ADMIN_PASSWORD .venv/bin/python admin/app.py
```

In another terminal, start the tenant dashboard:

```bash
export CRYOSPAWN_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
.venv/bin/python frontend/app.py
```

Open `http://127.0.0.1:9091`, sign in as `hostadmin`, and start the daemon. Open `http://127.0.0.1:8080` for the tenant dashboard. A fresh tenant database creates `admin` / `admin123`; change that password or create another administrator before exposing the dashboard.

See [Setup & operations](public_website/docs/SETUP.md) for first login, asset compatibility, test commands, and environment variables.

## Documentation

- [Quick system overview](public_website/docs/index.md)
- [Architecture and design](public_website/docs/DESIGN.md)
- [Setup and operations](public_website/docs/SETUP.md)
- [HTTP and WebSocket API](public_website/docs/API.md)
- [Browser SSH console](public_website/docs/CONSOLE.md)
- [Host admin panel](public_website/docs/ADMIN.md)
- [Cloudflare Tunnel and Nginx](public_website/docs/DNS.md)
- [Known issues and operational limits](public_website/docs/KNOWN-ISSUES.md)
- [Roadmap](public_website/docs/ROADMAP.md)
- [Paper figure scripts](paper/figure_scripts/README.md): rebuild the figures in the research paper
- [Interactive architecture flow map](public_website/flow/index.html)

The Pages workflow builds `public_website/docs/` with Zensical and publishes it alongside `public_website/index.html` and the static flow map in `public_website/flow/`.

The installer registers `cryospawn-daemon`, `cryospawn-admin`, and `cryospawn-frontend` systemd services and installs `cryospawn` / `cryospawn-ctl` commands for service control. See [Setup and operations](public_website/docs/SETUP.md) for installer prompts, deployment security, and manual operation.
