# Browser SSH console

The tenant dashboard includes an interactive SSH terminal rendered with `xterm.js`. It carries SSH over an authenticated WebSocket and a local PTY; it does not expose a guest's port 22 as a browser TCP connection.

## Connection path

```mermaid
sequenceDiagram
    participant X as Browser xterm.js
    participant N as Optional Nginx
    participant F as Flask frontend
    participant D as C++ daemon
    participant P as Python PTY + ssh
    participant G as Ghost Proxy :22
    participant V as Guest sshd
    X->>N: WebSocket /ws/console/<uuid> (optional proxy)
    N->>F: Upgrade + tenant session cookie
    F->>D: GET /api/vms/<uuid> with server-side identity headers
    D-->>F: VM details or authorization error
    F->>F: Require SSH exposure and complete WebSocket handshake
    F->>P: Spawn ssh -tt in a PTY
    P->>G: nc -U /tmp/cryo-<hex>_22.sock
    G->>V: Start/resume VM if needed, then connect to guest :22
    V-->>X: Terminal output relayed back over the WebSocket
```

Nginx is optional for local use. For HTTPS deployments, Nginx must forward the WebSocket `Upgrade` and `Connection` headers and allow long-lived connections; `nginx/server.sh` configures this for the platform hostnames.

## Authentication and access checks

1. The dashboard route `/console/<uuid>` requires a tenant login session.
2. The WebSocket route `/ws/console/<uuid>` verifies the session again.
3. The frontend asks the daemon for the VM using server-generated `X-User-ID`, `X-Role`, and `X-Internal-Secret` headers. The daemon enforces ownership; an admin can access global VMs according to its API rules.
4. Console access is refused unless `ssh_exposed` is enabled on that VM.

The frontend accepts UUID-like identifiers with or without the `vm-` prefix, then uses the canonical VM UUID returned by the daemon to select `/tmp/cryo-<hex>_22.sock`. A stopped VM can cold-start; a hibernated VM can resume from snapshot when a connection reaches the proxy.

## What the bridge does

`frontend/ws_console.py` implements the WebSocket framing and handshake using Python's standard library. The browser sends terminal input and resize messages. The server:

- Creates a PTY and starts OpenSSH with `-tt`.
- Uses `nc -U` as the SSH `ProxyCommand` to connect to the VM's SSH Unix socket.
- Includes `CRYOSPAWN_SSH_KEY_PATH` (default `ubuntu-24.04.id_rsa`) when that file exists; otherwise OpenSSH can prompt for guest credentials in the terminal.
- Relays PTY output as WebSocket text frames and forwards resize events to the PTY, then signals the SSH child with `SIGWINCH`.
- Sends WebSocket pings during idle periods and enforces a 1 MiB maximum incoming frame size.

The guest needs a working SSH server and matching credentials/key. `ssh` and `nc` must be installed on the host. The bridge disables strict host-key checking and does not persist known host keys, so it does not authenticate the guest host key; treat the connection as a trusted local-lab convenience, not a hardened SSH client configuration.

The admin panel has its own global console at `/ws/admin/console/<uuid>` and its RootFS shell at `/ws/admin/rootfs-shell?image=<name>`. Both require the separate admin session; the chroot shell additionally requires root privileges.

## WebSocket implementation notes

Werkzeug 3 distinguishes HTTP routes from WebSocket routes. The frontend registers both `websocket=True` and `websocket=False` handlers on the same path so upgrades are accepted and ordinary HTTP probes can return JSON errors. On teardown it calls `shutdown(SHUT_RDWR)` before closing the socket; this avoids Werkzeug writing an HTTP response after the WebSocket handshake.

## Related guides

- [HTTP API and endpoint reference](API.md)
- [Host admin consoles](ADMIN.md)
- [Architecture and data flow](DESIGN.md)
