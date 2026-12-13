# Host admin panel

The host admin is a separate Flask application (`admin/app.py`) for the operator of the machine running CryoSpawn. It can start/stop the C++ daemon and manage host files and all tenants' VMs. It is not a tenant dashboard role or an isolated container.

## Safety first

The application binds to `0.0.0.0:9091` by default and uses Flask's threaded development server. When run as root, its actions can mount/resize/delete filesystem images, operate host processes, and edit the shared SQLite database. Restrict port `9091` with a host firewall to a trusted management network. Do not publish it through Cloudflare or Nginx. The current Nginx script routes `admin.*` to the tenant frontend on port `8080`; it does not route to `9091`.

Set `CRYOSPAWN_ADMIN_PASSWORD` before starting the process. The login name defaults to `hostadmin`; if the password variable is missing, a random process-local password is generated and printed in the process output. Set `CRYOSPAWN_ADMIN_SECRET_KEY` to a stable random secret if admin sessions should survive application restarts.

```bash
export CRYOSPAWN_ADMIN_PASSWORD='replace-with-a-long-random-password'
export CRYOSPAWN_ADMIN_SECRET_KEY='replace-with-a-separate-random-secret'
sudo --preserve-env=CRYOSPAWN_ADMIN_PASSWORD,CRYOSPAWN_ADMIN_SECRET_KEY \
  .venv/bin/python admin/app.py
```

Open `http://127.0.0.1:9091/login`. Admin login can also accept a database user whose role is `admin`; the host-admin credentials are separate from the tenant account by default. The admin app uses its own `cryospawn_admin_session` cookie.

## Pages and capabilities

| Page | Route | What it can do |
| --- | --- | --- |
| Overview | `/` | Start/stop/restart daemon; inspect status and bounded logs; view host load, memory, disk, TAPs, sockets, and live VM metrics; run emergency actions. |
| Global VMs | `/vms` | View/manage VMs across owners via the admin daemon proxy, toggle exposed services, start/stop/hibernate/delete, and open the admin console. |
| RootFS Studio | `/rootfs` | Choose kernels and base images, clone/delete/resize images, repair DNS, use the chroot shell, and select the image for the next daemon start. |
| Database | `/database` | Browse table data, run SQL statements/scripts, create/delete tenant accounts, and inspect/update resource quotas. |

The daemon is started with the selected kernel and RootFS. The admin writes the selected names to `.active_kernel` and `.active_rootfs` marker files in their respective directories. Changing the selection affects a later daemon start/restart; it does not replace the kernel or disk inside already-running VMs.

The admin API can also inspect and start, stop, or restart the tenant frontend process. The systemd service controller is the preferred way to manage installed services; see [Setup](SETUP.md#interactive-installer).

### Daemon and emergency controls

The daemon controls launch the built binary (`CRYOSPAWN_DAEMON_BIN`, default `internal/cryospawn`) with the selected image paths. Logs are written to `logs/cryospawn.log` and trimmed when they exceed 10 MiB, keeping approximately the newest 8 MiB. The status/telemetry view reads host procfs, disk usage, interface data, process metrics, and SQLite state.

Emergency hibernate-all asks the daemon to hibernate each running VM. Delete-all VMs terminates all registered VMs. Cleanup-orphans removes `cryo-*` sockets that do not match a VM UUID in the database and, when run as root, removes orphaned `cryo-*` TAP devices. These are destructive host operations; verify the selected host and database before using them.

## RootFS and kernel management

- **Kernel selection:** lists regular files under `vmlinux/` (or the directory containing `CRYOSPAWN_KERNEL_PATH`). The default is `ubuntu-vmlinux.bin` if it exists, otherwise the first available file.
- **RootFS selection:** lists `.ext4` files under `rootfs/` (or the directory containing `CRYOSPAWN_ROOTFS_PATH`). The default is `ubuntu-rootfs.ext4` if present, otherwise the first matching image.
- **Clone:** copies an image to a new `.ext4` file. It does not inspect or convert the guest OS.
- **Resize:** accepts 1–50 GB and runs `truncate`, `e2fsck`, and `resize2fs`. Back up valuable images first.
- **Fix DNS:** root-mounts the selected image and writes `1.1.1.1` and `8.8.8.8` into its `etc/resolv.conf`.
- **Chroot shell:** loop-mounts the image, bind-mounts host `/proc`, `/sys`, and `/dev`, then starts the guest shell inside a chroot. This gives commands in that shell access to mounted guest files; it is not a VM boot.
- **Legacy image actions:** info, stage, promote, and rollback endpoints remain in the code for a staging/backup flow.

The code does not test kernel-to-rootfs compatibility. Select a pair known to boot together and validate snapshots against the host Firecracker version. The default asset downloader supplies a Firecracker 5.10.223 kernel with an Ubuntu 22.04 rootfs; other image pairs may need separate setup.

## Database, users, and quotas

The database browser returns up to 200 rows per table and redacts `password_hash`. The Custom SQL Console accepts a single SQL statement or a semicolon-separated script; it can modify or delete data and run DDL, so use it only with a backup and an understanding of the statement. A `SELECT` returns at most 500 rows.

User creation accepts `user` or `admin` role. Deleting a user cascades through owned VMs, volumes, links, projects, and the user record. If the daemon is offline, some cleanup falls back to direct database/file removal; it cannot ask the daemon to clean up live processes or TAP rules in that case.

The quota page exposes:

| Quota | Default | Enforcement |
| --- | ---: | --- |
| Aggregate root-disk soft threshold | 20 GB | Display/summary warning; not a hard creation block. |
| Aggregate root-disk hard limit | 40 GB | Blocks a VM create that would exceed the total. |
| Maximum root disk per VM | 15 GB | Blocks a VM create above the limit. |
| Aggregate volume limit | 30 GB | Blocks a volume create that would exceed the total. |
| VMs per user | 10 | Blocks VM creation when the user's count is at the limit. |

These are disk/count quotas. The app does not enforce per-user CPU or RAM quotas. The settings can be changed through the quota page; each value must be between 1 and 10000 and the soft root-disk threshold cannot exceed the hard limit.

## Admin API groups

Admin operations require the admin session cookie; login and logout are the session-management exceptions. See [API reference](API.md) for the complete route list. The admin-only WebSockets are `/ws/admin/console/<uuid>` and `/ws/admin/rootfs-shell?image=<name>`.

## Source map

- `admin/app.py` — login, session, and page registration.
- `admin/config.py` — admin authentication helpers, marker files, database/image paths.
- `admin/daemon_routes.py` — daemon process lifecycle, logs, metrics, emergency operations, and global VM proxy.
- `admin/rootfs_routes.py` — kernel/image operations and chroot WebSocket.
- `admin/sqlite_routes.py` — SQL browser/console, user operations, and quota API.

Continue with [Setup](SETUP.md) or [Cloudflare & Nginx ingress](DNS.md).
