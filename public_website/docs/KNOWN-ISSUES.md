# Known issues and operational limits

This page records behavior visible in the current source, not a promise that every upstream environment has been tested. Review the repository's tests and deployment environment before exposing CryoSpawn to other users.

## Important limits

1. **Web server configuration:** Directly launching either Flask app uses its threaded development server. The installer installs Gunicorn from `requirements.txt`, and its service controller runs one Gunicorn `gthread` worker per app (16 admin threads, 24 frontend threads). This is more suitable than the development server but still needs deployment-specific concurrency, TLS, and hardening review before public use.
2. **Host admin is highly privileged:** `admin/app.py` binds to `0.0.0.0:9091`. When run as root, it can control the daemon, mount/resize images, execute SQL, and manage users/VMs. Restrict it at the host firewall; do not publish it through the supplied Nginx or Cloudflare setup.
3. **Default tenant credentials:** An empty users table automatically creates `admin` / `admin123`. Change it before any external access. If the last tenant user is deleted, the default account is recreated on the next frontend initialization.
4. **Session secrets need stable configuration:** Tenant and admin Flask keys are randomly generated at startup if their environment variables are unset. Sessions then become invalid after an application restart. Configure `CRYOSPAWN_SECRET_KEY` and `CRYOSPAWN_ADMIN_SECRET_KEY`.
5. **Proxy exposure is broad on the host:** Standard Ghost Proxy Unix sockets are created with mode `0666`. SSH exposure also starts a TCP listener on `0.0.0.0:2200+slot_id`; optional custom `host_port` listeners also bind to all interfaces. Apply host firewall rules and account for LAN reachability.
6. **Public HTTPS ends at Cloudflare:** The example tunnel forwards HTTP to Nginx on `127.0.0.1:80`. Nginx itself is configured for port 80, not TLS. Protect any non-loopback origin hop if your deployment differs.
7. **Network rules are host-wide and IPv4-focused:** The daemon changes global `iptables` forwarding/NAT rules. The explicit guest-to-LAN REJECT rules cover `192.168.0.0/16` and `10.0.0.0/8`, not every private range or IPv6. Review existing host firewall policy.
8. **Snapshot compatibility is not validated:** CryoSpawn saves Firecracker state and guest memory to local files. It does not verify portability across Firecracker versions, host kernel versions, or different kernel/rootfs pairs.
9. **Asset downloader is not a Firecracker installer:** It downloads a 5.10.223 kernel and Ubuntu 22.04 rootfs, with older quickstart fallbacks. Firecracker itself must already be installed. No pinned checksum validation is performed.

## Implementation constraints

- Custom Ghost Proxy listeners created by `POST /api/vms/<uuid>/proxy` are in-memory only and do not persist across daemon restarts. The endpoint can start arbitrary guest ports; a separately supplied `host_port` is a host-wide TCP listener.
- `proxy.hpp` has a global connection cap (`MAX_PROXY_CONNECTIONS` = 2048), but rejected connections are closed without an application-level explanation to the client.
- Ghost Proxy listener sockets are not created with `SOCK_CLOEXEC`. A Firecracker process forked after a listener exists may inherit file descriptors; abrupt daemon/process failures can therefore leave socket/listener behavior that needs manual recovery.
- If an attached volume is changed while a VM is hibernated, the snapshot and memory files are removed and the VM is marked stopped. The next start is a cold boot, not a transparent resume.
- Volume, VM, link, and quota aggregate checks use shared SQLite state. They are not a host-wide reservation mechanism for CPU or memory, and concurrent requests can race a preflight quota check.
- `utils/download_assets.sh` and `utils/setup_guest_devtools.sh` fetch/install different things: the former prepares the default host-side kernel/rootfs files; the latter runs inside a guest and uses apt.
- The RootFS Studio does not detect or enforce kernel/guest compatibility. Image selection is the operator's responsibility.
- The WebSocket SSH bridge disables strict SSH host-key checking and does not persist a known-hosts file. A successful connection does not verify guest identity.
- The `/30` firewall path is IPv4. There is no cross-host overlay or cryptographically authenticated VM mesh.
- Peering tokens grant the holder permission to bridge their selected VM to the issuing VM's network. Treat them as bearer secrets; the raw token is returned only at creation.

## Reported earlier fixes that are still relevant

The code contains mitigations for daemon path discovery, secret-protected daemon requests, WebSocket upgrade handling, Nginx `PrivateTmp`, buffered admin logs, and orphan TAP cleanup. These fixes reduce known failure modes; they do not replace secure deployment configuration or host-level testing.

## Before a public deployment

- Replace all default passwords and set stable random session keys.
- Keep `:9090` loopback-only (the default) and restrict `:9091` to an isolated management network.
- Review every host firewall rule and every service enabled for a VM.
- Review the installed Gunicorn worker/thread settings, configure HTTPS/session handling, and test backup/restore before public deployment.
- Verify Firecracker/kernel/rootfs compatibility, resource limits, and cleanup behavior on the target Linux host.
- Treat host admin SQL, image chroot, and all-tenant actions as root-equivalent.
