# Setup and operations

This guide covers the requirements and commands present in this repository. CryoSpawn is a Linux/KVM project; the daemon creates TAP devices, changes host iptables rules, and starts Firecracker. A working `firecracker` binary and `/dev/kvm` are required before you can boot a guest.

## 1. Host requirements

| Requirement | Why it is needed |
| --- | --- |
| Linux host with `/dev/kvm` and KVM access | Hardware virtualization for Firecracker. |
| `firecracker` on `PATH` | Runs each MicroVM. `utils/download_assets.sh` does **not** install this executable. |
| `g++` with C++17 support, `libsqlite3-dev` | Builds the C++ daemon and test binary. |
| `iproute2` (`ip`), `iptables`, `iputils` as needed | TAP creation, forwarding, firewall rules, and guest diagnostics. Root privileges are needed for network setup. |
| `e2fsprogs` (`e2fsck`, `resize2fs`, `mkfs.ext4`), `coreutils` (`truncate`, `cp`) | RootFS expansion and volume files. |
| `mount`, `umount`, `chroot` | RootFS Studio DNS edits and interactive chroot. These admin actions require root. |
| Python 3 and pip | Flask tenant frontend and host admin panel. |
| Python packages from `requirements.txt` | Flask, Gunicorn, Requests, and Werkzeug. |
| `openssh-client` and `nc` (`netcat-openbsd`) | SSH transport used by the browser console. |
| Node.js | Runs the dashboard DOM test. |
| Nginx and `cloudflared` (optional) | Hostname ingress and a public Cloudflare Tunnel. |

On Debian/Ubuntu, a starting package set is:

```bash
sudo apt update
sudo apt install -y build-essential g++ libsqlite3-dev iproute2 iptables \
  e2fsprogs util-linux openssh-client netcat-openbsd python3 python3-venv \
  python3-pip nodejs npm
```

Install Firecracker using its official release or your distribution's supported process. Confirm it runs, and check that `/dev/kvm` is available to the account that starts the daemon.

## Interactive installer

The interactive installer supports Debian/Ubuntu hosts on `x86_64` and `aarch64`:

```bash
sudo bash install.sh
```

It installs system dependencies, installs Firecracker v1.10.1 if it is not already on `PATH`, downloads the default kernel/root filesystem, builds the daemon, creates a Python virtual environment and SSH keypair, writes generated secrets and service settings to `.env`, and registers three systemd units. Prompts select local/LAN, Nginx, or Nginx plus Cloudflare Tunnel deployment; configure bind hosts/ports; and choose the non-root Linux account for the tenant frontend. Review bind addresses carefully: the daemon defaults to loopback, while the frontend and host admin default to all interfaces.

The final prompt offers to delete Pages, benchmarks, tests, and selected documentation files. Answer **No** to preserve this documentation and other non-runtime files. The generated host-admin password is saved in `.env` and printed at completion; keep both private.

After installation, manage services with:

```bash
sudo cryospawn-ctl status
sudo cryospawn-ctl start
sudo cryospawn-ctl stop
sudo cryospawn-ctl update
```

`update` reloads `.env`, synchronizes Nginx/Cloudflare origin ports when configured, and restarts the services. `sudo cryospawn` is an alias for the same controller. The installer enables the daemon, admin, and frontend systemd units at boot.

## 2. Manual build and guest assets

From the repository root:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

bash utils/cryo_server_compile.sh
bash utils/download_assets.sh
```

The compile helper writes `internal/cryospawn`. The asset helper creates:

```text
vmlinux/ubuntu-vmlinux.bin
rootfs/ubuntu-rootfs.ext4
```

The script downloads the Firecracker CI `vmlinux-5.10.223` kernel and Ubuntu 22.04 ext4 rootfs for the detected `x86_64` or `aarch64` architecture; its fallbacks are a Firecracker quickstart kernel and Bionic rootfs. These are the defaults consumed by the daemon. They are fetched from upstream at run time, are not checked into this repository, and the script does not verify a pinned checksum.

You may place other kernel and `.ext4` images in `vmlinux/` and `rootfs/`, then select them in the host admin panel. The program does not automatically verify kernel/rootfs ABI compatibility. The guest kernel, userspace, Firecracker release, and snapshot compatibility must be checked together. The script `utils/setup_guest_devtools.sh` installs tools inside an already bootable Ubuntu-style guest; it does not download the separate Ubuntu 24.04 image sometimes used for manual testing.

## 3. Start the host admin and tenant dashboard

### Start the host admin

The host admin controls the daemon and can mount or modify root filesystems. Restrict its port (`9091`) to trusted host/LAN users with firewall rules. It listens on `0.0.0.0` by default.

Set a strong admin password before launch. The username defaults to `hostadmin`. If no `CRYOSPAWN_ADMIN_PASSWORD` is set, the process generates a random password for that process and prints it at startup; set a password explicitly so restarting the app does not change it.

```bash
export CRYOSPAWN_ADMIN_PASSWORD='use-a-long-random-password'
sudo --preserve-env=CRYOSPAWN_ADMIN_PASSWORD .venv/bin/python admin/app.py
```

Optionally set `CRYOSPAWN_ADMIN_SECRET_KEY` as well. If it is unset, the admin app generates a new session secret on every start, invalidating existing admin sessions.

Open `http://127.0.0.1:9091`, sign in as `hostadmin`, open **RootFS Studio** to review/select the kernel and root filesystem, then use **Start** to launch the daemon. Running the admin process as root is necessary for TAP/firewall creation and image mounting. When launched directly with Python, the admin uses Flask's threaded development server. The installed systemd service uses Gunicorn from `requirements.txt`; neither configuration makes the highly privileged admin safe to expose publicly.

### Start the tenant frontend

In another terminal, from the repository root:

```bash
export CRYOSPAWN_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
.venv/bin/python frontend/app.py
```

Set `CRYOSPAWN_SECRET_KEY` to a stable, private value in a real deployment; a random key generated at every startup invalidates user sessions after restarts. The frontend listens on `0.0.0.0:8080` by default. Direct Python launch uses Flask's threaded development server; the installed systemd service uses Gunicorn.

Open `http://127.0.0.1:8080`. When the users table is empty, the frontend creates the first account `admin` with password `admin123`. Change this password or create a separate admin account before allowing untrusted access. New registrations receive the `user` role.

### Run the daemon without the host admin

The C++ daemon can also be launched directly:

```bash
sudo ./internal/cryospawn
```

The daemon reads `CRYOSPAWN_KERNEL_PATH`, `CRYOSPAWN_ROOTFS_PATH`, `CRYOSPAWN_DB_PATH`, `CRYOSPAWN_BASE_PATH`, `CRYOSPAWN_BACKEND_HOST`, and `CRYOSPAWN_BACKEND_PORT`; command-line options `--kernel`, `--rootfs`, `--host`, and `--port` override the relevant settings. It binds to `127.0.0.1` by default. Start the frontend separately.

## 4. Shared state and secrets

The C++ daemon and Python services use the same `cryospawn.db` by default. Keep the services pointed at the same path if `CRYOSPAWN_DB_PATH` is customized. SQLite WAL sidecar files are created alongside the database.

The daemon requires `X-Internal-Secret` for its API. If `CRYOSPAWN_INTERNAL_SECRET` is absent, the daemon generates a secret and appends it to the repository-root `.env` file. The frontend and admin read that file when forwarding daemon requests. Make sure both processes can read the file; the daemon may start it with owner/group permissions `0640`. Do not publish `.env` or its value.

Key optional settings:

| Setting | Default / effect |
| --- | --- |
| `CRYOSPAWN_BASE_PATH` | Daemon project base; otherwise inferred from executable location. |
| `CRYOSPAWN_KERNEL_PATH`, `CRYOSPAWN_ROOTFS_PATH` | Kernel and base root filesystem selected for new/cold-started VMs. |
| `CRYOSPAWN_DB_PATH` | Shared database path; defaults to repository-root `cryospawn.db`. |
| `CRYOSPAWN_BACKEND_HOST`, `CRYOSPAWN_BACKEND_PORT` | Daemon bind address and port; default `127.0.0.1:9090`. Avoid exposing the daemon directly to untrusted networks. |
| `CRYOSPAWN_BACKEND_URL` | Python service URL for the daemon; defaults to `http://127.0.0.1:<backend port>`. |
| `CRYOSPAWN_FRONTEND_HOST`, `CRYOSPAWN_FRONTEND_PORT` | Tenant frontend bind address and port; defaults to `0.0.0.0:8080`. |
| `CRYOSPAWN_ADMIN_HOST`, `CRYOSPAWN_ADMIN_PORT` | Host admin bind address and port; defaults to `0.0.0.0:9091`. Restrict access to trusted management clients. |
| `CRYOSPAWN_NGINX_PORT` | Nginx HTTP listener configured by `nginx/server.sh` and the installer; default `80`. |
| `CRYOSPAWN_ADMIN_USER`, `CRYOSPAWN_ADMIN_PASSWORD` | Host admin credentials; username defaults to `hostadmin`; a random one-time password is generated if unset. |
| `CRYOSPAWN_SECRET_KEY`, `CRYOSPAWN_ADMIN_SECRET_KEY` | Flask session signing keys for the tenant frontend and host admin respectively. |
| `CRYOSPAWN_PUBLIC_DOMAIN` | Domain shown in VM links; code default is `zibai.space`. |
| `CRYOSPAWN_SSH_KEY_PATH` | Optional SSH private key used by web consoles; defaults to `ubuntu-24.04.id_rsa` at repository root. |
| `CRYOSPAWN_SECURE_COOKIES` | Set to `1` for the tenant session cookie's Secure attribute when served through HTTPS. |
| `CRYOSPAWN_CORS_ORIGIN` | Optional explicit CORS origin for daemon/frontend API handling. |

## 5. First VM and guest setup

Create a project in the dashboard before deploying a VM into it. A VM receives a writable copy of the selected base image, an isolated `/30` TAP subnet, and the chosen vCPU/memory allocation. Enable SSH, HTTP, or HTTPS only for the guest services you intend to expose. The VM's default root disk is 3 GB.

To install developer tools in a compatible Ubuntu guest, copy `utils/setup_guest_devtools.sh` into the guest, then open its web console or connect over SSH and run:

```bash
sudo bash setup_guest_devtools.sh
```

The script configures basic DNS if the guest has no `nameserver`, adjusts temporary-directory permissions, updates apt, installs compilers/Python/networking tools, and prefers `ssh.service` over socket activation when available. It expects apt repositories and DNS to work from the guest. It is not a substitute for selecting a kernel compatible with the guest image.

For a quick HTTP test, start a server inside the guest, for example `python3 -m http.server 80`, and enable HTTP exposure for that VM. The repository does not include a `utils/start_vm_server.sh` helper. A test server is not a production web server.

## 6. Tests

Install the requirements and create the `.venv` as above, then run:

```bash
bash tests/run_tests.sh
```

The script compiles/runs the C++ tests, invokes the Python frontend/admin tests with Python 3.12 from `.venv`, and runs the JavaScript DOM tests with Node.js. The Python step currently assumes `.venv/lib/python3.12/site-packages`; use a Python 3.12 virtual environment for this exact helper.

## Related guides

- [Architecture and design](DESIGN.md)
- [Host admin panel](ADMIN.md)
- [Cloudflare Tunnel and Nginx](DNS.md)
- [Known issues and operational limits](KNOWN-ISSUES.md)
