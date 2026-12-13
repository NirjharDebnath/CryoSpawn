# HTTP and WebSocket API reference

CryoSpawn has three API surfaces. The tenant frontend owns browser authentication, projects, resource summaries, and the web console. It proxies most other `/api/*` requests to the C++ daemon, which binds to loopback by default. The host admin has its own session-protected routes and can proxy global daemon operations.

## Service addresses and authentication

| Service | Default address | Authentication |
| --- | --- | --- |
| Tenant frontend | `http://127.0.0.1:8080` (listens on `0.0.0.0`) | Flask session cookie. |
| C++ daemon | `http://127.0.0.1:9090` by default | `X-Internal-Secret`, positive `X-User-ID`, and `X-Role` headers. `CRYOSPAWN_BACKEND_HOST` / `--host` can change its bind address. |
| Host admin | `http://127.0.0.1:9091` (listens on `0.0.0.0`) | `cryospawn_admin_session` cookie. |

For browser clients, log in to the frontend and use the session cookie. Do not send trusted daemon identity headers from an untrusted browser. The frontend removes any browser-supplied identity headers and inserts the authenticated user ID, role, and shared secret. The daemon checks the internal secret on every route. If configured to bind beyond loopback, firewall it as a privileged internal API; do not expose it directly to the public internet.

`?all=true` is an admin-only daemon query flag. It requests cross-owner visibility/actions where a route supports them; ordinary tenant sessions cannot gain admin visibility by adding it. The admin's `/api/admin/daemon-api/<path>` proxy adds `all=true` to daemon requests.

## Tenant authentication and account routes (`:8080`)

These routes are implemented by `frontend/app.py` and generally return JSON.

| Method | Path | Body / behavior |
| --- | --- | --- |
| `POST` | `/api/auth/login` | `{"username":"...","password":"..."}`. Sets the tenant session; invalid credentials return `401`. |
| `POST` | `/api/auth/register` | `{"username":"...","password":"..."}`. Creates a `user` account and signs it in; password must be at least 6 characters. |
| `POST` | `/api/auth/change-password` | Authenticated: `{"current_password":"...","new_password":"..."}`. |
| `POST` | `/api/auth/logout` | Clears the session. |
| `GET` | `/api/auth/me` | Returns `user_id`, `username`, `role`, and `public_domain`. |
| `GET` | `/api/config` | Authenticated public configuration, currently `public_domain`. |
| `GET` | `/api/resources/summary` | Authenticated resource/quota summary for the current user. |
| `POST` | `/api/auth/delete-account` | Authenticated: `{"password":"..."}`. Deletes the caller's account and attempts to remove owned resources. |

Registration and password change enforce a six-character minimum in the current code. Use stronger passwords in practice.

## Projects (`:8080`)

| Method | Path | Body / behavior |
| --- | --- | --- |
| `GET` | `/api/projects` | Lists this user's persisted projects and projects represented by existing VMs. |
| `POST` | `/api/projects` | `{"name":"...","description":"..."}`. Names accept letters, numbers, spaces, `.`, `_`, `-`; maximum 64 characters. Description is truncated to 200 characters. |
| `GET` | `/api/projects/<project_name>` | Returns a project summary for this user. |
| `DELETE` | `/api/projects/<project_name>` | Deletes an empty project; returns an error if it still has VMs. |

Create a project before asking the tenant frontend to deploy a VM into it. The default project is `default`.

## MicroVMs (frontend proxy → daemon)

All VM path parameters below use the VM UUID, such as `vm-da05a06c`. The daemon enforces owner checks. Admin operations across owners generally require `?all=true`.

| Method | Path | Body / behavior |
| --- | --- | --- |
| `GET` | `/api/vms` | Lists VMs owned by the caller; an admin may use `?all=true`. |
| `GET` | `/api/vms/<uuid>` | Returns one VM if caller owns it or is an admin. |
| `POST` | `/api/vms` | Creates a VM. Fields: `name`, `vcpus` (1–32), `mem_mib` (128–65536), `rootfs_gb` (minimum 3), `project`, `expose_ssh`, `expose_http`, `expose_https`, `allow_interproject_routing`. Admins can set `owner_id` when using `?all=true`. A successful response initially reports `booting`. When SSH exposure is enabled, the response includes the assigned host TCP port (`2200 + slot`). |
| `DELETE` | `/api/vms/<uuid>` | Terminates the VM and removes its TAP, proxy sockets, instance root disk, snapshots, database row, and links. |
| `POST` | `/api/vms/<uuid>/hibernate` | Pauses a running guest, writes snapshot state, and stops its Firecracker process. |
| `POST` | `/api/vms/<uuid>/wake` | Resumes a valid hibernation snapshot, or cold-starts a stopped VM. |
| `POST` | `/api/vms/<uuid>/start` | Alias for `/wake`. |
| `POST` | `/api/vms/<uuid>/restart` | Replaces the Firecracker process while retaining the VM disk and TAP. |
| `PATCH` | `/api/vms/<uuid>/ports` | `{"ssh_exposed":true,"http_exposed":false,"https_exposed":false}`; omitted fields retain their current values. |
| `PATCH`, `POST` | `/api/vms/<uuid>/routing` | `{"allow_interproject_routing":true}`. |
| `POST` | `/api/vms/<uuid>/schedule` | `{"idle_timeout_mins":0,"wake_cron":"...","sleep_cron":"...","prevent_hibernation":false}`. Five-field cron uses local host time. Non-admin users cannot change the idle timeout or `prevent_hibernation`; empty cron strings disable those schedules. |
| `POST` | `/api/vms/<uuid>/proxy` | `{"vm_port":<1-65535>,"host_port":<optional 1-65535>}`. Starts an arbitrary-port Ghost Proxy over a Unix socket and, if `host_port` is supplied, a TCP listener bound to all interfaces. Custom listeners are in-memory only and do not persist across daemon restarts. |

VM creation is also checked by the frontend against project membership and configured resource quotas. The daemon itself validates vCPU, memory, and minimum root-disk sizes.

### Global idle setting (daemon)

| Method | Path | Access / body |
| --- | --- | --- |
| `GET` | `/api/settings/idle` | Admin only; returns `global_idle_timeout_mins`. |
| `POST` | `/api/settings/idle` | Admin only; `{"global_idle_timeout_mins":<non-negative integer>}`. `0` disables the global idle timeout. |

The schedule worker checks periodically (about every 15 seconds). Idle hibernation uses CPU/TAP activity and proxy activity, so it is a best-effort heuristic rather than a precise timer.

## Links and routing (`:9090`)

| Method | Path | Body / behavior |
| --- | --- | --- |
| `GET` | `/api/links` | Lists links visible to the caller; an admin may use `?all=true`. |
| `POST` | `/api/links` | `{"vm1_id":"<uuid>","vm2_id":"<uuid>"}`. For direct links, VMs must have the same owner. Different projects additionally require both VMs to opt into inter-project routing. Cross-user links use the token routes below. |
| `DELETE` | `/api/links/<uuid1>/<uuid2>` | Removes the link. |
| `DELETE` | `/api/links` | Same action with `{"vm1_id":"<uuid>","vm2_id":"<uuid>"}`. |
| `POST` | `/api/vms/<uuid>/peering-token` | Owner (or admin with `?all=true`) creates a token for the VM. Optional body: `{"expires_in_mins":60,"max_uses":1}`. Defaults are 60 minutes and one use; `expires_in_mins:0` means no expiry. `max_uses` is clamped to 1–100. The raw token is returned only when created; share it securely. |
| `GET` | `/api/vms/<uuid>/peering-tokens` | Lists unexpired tokens for the VM, without revealing token values. |
| `DELETE` | `/api/peering-tokens/<token_id>` | Owner or admin revokes a token. |
| `POST` | `/api/links/redeem` | `{"source_vm_uuid":"<your-vm-uuid>","token":"cryo_peer_..."}`. Consumes an available token and links the caller's VM to the token owner's VM. |

Redeeming a peering token is the explicit cross-account consent path; the token holder's source VM must belong to that user. A token is stored as a hash, can be limited by expiry and use count, and can be revoked. Linking changes host iptables rules and permits traffic between the two guests. This does not provide encrypted overlay networking or cross-host peering.

## Volumes (`:9090`)

| Method | Path | Body / behavior |
| --- | --- | --- |
| `GET` | `/api/volumes` | Lists caller-owned volumes; admin may use `?all=true`. |
| `GET` | `/api/volumes/<id>` | Returns one volume subject to owner/admin access. |
| `POST` | `/api/volumes` | `{"name":"data","size_gb":2}`. Size must be 1–1000 GB at daemon level; the frontend additionally enforces configured volume quota. |
| `DELETE` | `/api/volumes/<id>` | Deletes only an unattached volume. |
| `POST` | `/api/volumes/<id>/attach` | `{"vm_id":"<uuid>"}`. Volume and VM must share an owner. A running VM is restarted; a hibernated VM's snapshot is invalidated and it becomes stopped. |
| `POST` | `/api/volumes/<id>/detach` | Detaches the volume. A running VM is restarted; a hibernated VM's snapshot is invalidated. |

Volumes are ext4 files under `volumes/`. Attached volumes are added as additional Firecracker drives.

## Web console (`:8080`)

| Method / protocol | Path | Behavior |
| --- | --- | --- |
| `GET` | `/console/<uuid>` | Session-protected standalone xterm page. |
| `GET` (WebSocket upgrade) | `/ws/console/<uuid>` | Verifies session, VM ownership, and SSH exposure, then bridges a PTY-backed SSH connection to `/tmp/cryo-<hex>_22.sock`. |

See [Browser SSH console](CONSOLE.md) for the connection flow and host requirements.

## Host admin routes (`:9091`)

Admin operations below require a valid admin session; login and logout are session-management exceptions. The admin UI can use these routes to control the machine and access all tenants.

| Group | Method and paths |
| --- | --- |
| Login/session | `POST /api/admin/login`, `POST /api/admin/logout`, `GET /api/admin/me` |
| Daemon | `GET /api/admin/daemon/status`; `POST /api/admin/daemon/start`, `/stop`, `/restart`; `GET /api/admin/daemon/logs`; `POST /api/admin/daemon/logs/clear` |
| Tenant frontend process | `GET /api/admin/frontend/status`; `POST /api/admin/frontend/start`, `/stop`, `/restart` |
| Host/VM telemetry | `GET /api/admin/telemetry`, `GET /api/admin/vms/metrics` |
| Emergency actions | `POST /api/admin/emergency/hibernate-all`, `/delete-all-vms`, `/cleanup-orphans` |
| Global daemon proxy | `GET`, `POST`, `PUT`, `PATCH`, `DELETE /api/admin/daemon-api/<path>`; adds `all=true` and admin identity headers |
| Kernel | `GET /api/admin/kernel/list`, `POST /api/admin/kernel/select` |
| RootFS | `GET /api/admin/rootfs/list`, `/info`; `POST /api/admin/rootfs/select`, `/clone`, `/delete`, `/fix-dns`, `/resize`, `/stage`, `/promote`, `/rollback` |
| SQLite and users | `GET /api/admin/sqlite/tables`; `POST /api/admin/sqlite/query`; `POST /api/admin/users`; `DELETE /api/admin/users/<id>` |
| Quotas | `GET`, `PUT /api/admin/quotas` |
| Admin WebSockets | `/ws/admin/console/<uuid>`; `/ws/admin/rootfs-shell?image=<filename>` |

The SQLite query route can execute writes and scripts. Treat it as privileged host administration, not a read-only reporting API.

## Quota defaults

The tenant frontend creates a quota row if none exists. Defaults are 20 GB aggregate root-disk soft threshold, 40 GB aggregate root-disk hard limit, 15 GB maximum root disk per VM, 30 GB aggregate volume limit, and 10 VMs per user. The soft threshold is reported but is not itself a hard creation block. There are no CPU or RAM quotas in the current quota implementation.
