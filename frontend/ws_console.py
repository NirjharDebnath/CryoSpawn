"""Zero-dependency RFC 6455 WebSocket + PTY SSH bridge for CryoSpawn xterm.js console."""

import base64
import errno
import fcntl
import hashlib
import json
import os
import pty
import re
import select
import signal
import socket
import struct
import termios
import time

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OPCODE_CONT = 0x0
OPCODE_TEXT = 0x1
OPCODE_BINARY = 0x2
OPCODE_CLOSE = 0x8
OPCODE_PING = 0x9
OPCODE_PONG = 0xA


def build_ws_accept(key: str) -> str:
    """Compute the RFC 6455 Sec-WebSocket-Accept header value."""
    digest = hashlib.sha1((key.strip() + WS_GUID).encode("utf-8")).digest()
    return base64.b64encode(digest).decode("ascii")


def accept_ws_connection(req):
    """Validate and complete a Flask/Werkzeug WebSocket upgrade; returns (sock, None) or (None, (err_dict, code))."""
    upgrade = req.headers.get("Upgrade", "")
    ws_key = req.headers.get("Sec-WebSocket-Key", "")
    if upgrade.lower() != "websocket" or not ws_key:
        return None, ({"error": "WebSocket upgrade required"}, 426)
    sock = req.environ.get("werkzeug.socket") or req.environ.get("gunicorn.socket")
    if sock is None:
        return None, ({"error": "WebSocket transport unavailable"}, 501)
    handshake = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {build_ws_accept(ws_key)}\r\n\r\n"
    ).encode("ascii")
    try:
        sock.sendall(handshake)
    except OSError:
        close_ws_socket(sock)
        return None, (None, 204)
    return sock, None


def close_ws_socket(sock) -> None:
    """Shut down and close a raw WebSocket socket cleanly."""
    if sock is None:
        return
    for fn in (lambda: sock.shutdown(socket.SHUT_RDWR), sock.close):
        try:
            fn()
        except OSError:
            pass


def send_ws_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    sock.sendall(bytes(header) + payload)


def send_ws_text(sock: socket.socket, text: str) -> None:
    send_ws_frame(sock, OPCODE_TEXT, text.encode("utf-8", errors="replace"))


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("WebSocket closed")
        buf.extend(chunk)
    return bytes(buf)


def read_ws_frame(sock: socket.socket):
    """Read a single RFC 6455 frame. Returns (opcode, payload_bytes)."""
    b1, b2 = _recv_exact(sock, 2)
    opcode = b1 & 0x0F
    masked = (b2 & 0x80) != 0
    length = b2 & 0x7F

    if length == 126:
        (length,) = struct.unpack("!H", _recv_exact(sock, 2))
    elif length == 127:
        (length,) = struct.unpack("!Q", _recv_exact(sock, 8))

    if length > 1024 * 1024:
        raise ValueError("WebSocket frame too large")

    mask_key = _recv_exact(sock, 4) if masked else b""
    payload = _recv_exact(sock, length) if length else b""

    if masked and payload:
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

    return opcode, payload


def set_pty_winsize(fd: int, rows: int, cols: int) -> None:
    rows = max(1, min(int(rows), 500))
    cols = max(1, min(int(cols), 500))
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


def sanitize_tmux_session(session_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", (session_name or "").strip())[:32]
    return cleaned or "main"


def spawn_ssh_pty(uds_path: str, key_path: str = "", rows: int = 24, cols: int = 80, session_name: str = "main"):
    """Spawn an interactive SSH session over the VM's Ghost Proxy Unix socket in a PTY."""
    master_fd, slave_fd = pty.openpty()
    set_pty_winsize(master_fd, rows, cols)
    safe_session = sanitize_tmux_session(session_name)
    remote_cmd = (
        f"if command -v tmux >/dev/null 2>&1; then "
        f"tmux new-session -d -s {safe_session} 2>/dev/null || true; "
        f"tmux set-option -t {safe_session} mouse on 2>/dev/null || true; "
        f"tmux set-option -t {safe_session} history-limit 5000 2>/dev/null || true; "
        f"exec tmux attach-session -t {safe_session}; "
        f"else exec ${{SHELL:-/bin/bash}} -l; fi"
    )

    cmd = [
        "ssh",
        "-tt",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR",
        "-o", "ConnectTimeout=15",
        "-o", "Compression=no",
        "-o", "IPQoS=lowdelay",
        "-o", f"ProxyCommand=nc -U {uds_path}",
    ]
    if key_path and os.path.isfile(key_path):
        cmd.extend(["-i", key_path, "-o", "IdentitiesOnly=no"])
    cmd.extend(["root@localhost", remote_cmd])

    pid = os.fork()
    if pid == 0:
        try:
            os.close(master_fd)
            os.setsid()
            fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
            os.dup2(slave_fd, 0)
            os.dup2(slave_fd, 1)
            os.dup2(slave_fd, 2)
            if slave_fd > 2:
                os.close(slave_fd)
            os.environ["TERM"] = "xterm-256color"
            os.execvp("ssh", cmd)
        except Exception:
            os._exit(127)

    os.close(slave_fd)
    return pid, master_fd


def bridge_websocket_to_pty(sock: socket.socket, uds_path: str, key_path: str = "", session_name: str = "main") -> None:
    """Bridge an accepted RFC 6455 WebSocket connection to an SSH PTY session."""
    for _ in range(30):
        if os.path.exists(uds_path):
            break
        time.sleep(0.1)
    if not os.path.exists(uds_path):
        try:
            send_ws_text(sock, f"\r\n\x1b[31m[-] Console socket unavailable ({os.path.basename(uds_path)}). Ensure SSH (Port 22) is enabled and daemon is running.\x1b[0m\r\n")
            send_ws_frame(sock, OPCODE_CLOSE, b"")
        except OSError:
            pass
        return

    pid, master_fd = spawn_ssh_pty(uds_path, key_path=key_path, session_name=session_name)
    sock.setblocking(True)
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass

    try:
        while True:
            rlist, _, _ = select.select([sock, master_fd], [], [], 30.0)
            if not rlist:
                # Keepalive ping
                send_ws_frame(sock, OPCODE_PING, b"ping")
                continue

            if master_fd in rlist:
                try:
                    data = os.read(master_fd, 16384)
                except OSError as e:
                    if e.errno in (errno.EIO, errno.EBADF):
                        break
                    raise
                if not data:
                    break
                send_ws_text(sock, data.decode("utf-8", errors="replace"))

            if sock in rlist:
                opcode, payload = read_ws_frame(sock)
                if opcode == OPCODE_CLOSE:
                    try:
                        send_ws_frame(sock, OPCODE_CLOSE, b"")
                    except OSError:
                        pass
                    break
                elif opcode == OPCODE_PING:
                    send_ws_frame(sock, OPCODE_PONG, payload)
                elif opcode == OPCODE_PONG:
                    continue
                elif opcode in (OPCODE_TEXT, OPCODE_BINARY, OPCODE_CONT):
                    text = payload.decode("utf-8", errors="replace")
                    if text.startswith("{"):
                        try:
                            msg = json.loads(text)
                            if isinstance(msg, dict) and msg.get("type") == "resize":
                                rows = int(msg.get("rows", 24))
                                cols = int(msg.get("cols", 80))
                                set_pty_winsize(master_fd, rows, cols)
                                try:
                                    os.kill(pid, signal.SIGWINCH)
                                except ProcessLookupError:
                                    pass
                                continue
                            if isinstance(msg, dict) and msg.get("type") == "input":
                                data_str = msg.get("data", "")
                                if isinstance(data_str, str) and data_str:
                                    os.write(master_fd, data_str.encode("utf-8"))
                                continue
                        except (ValueError, TypeError):
                            pass
                    if payload:
                        os.write(master_fd, payload)
    except (EOFError, OSError, ValueError):
        pass
    finally:
        try:
            send_ws_frame(sock, OPCODE_CLOSE, b"")
        except OSError:
            pass
        try:
            os.close(master_fd)
        except OSError:
            pass
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            waited_pid, _ = os.waitpid(pid, os.WNOHANG)
            if waited_pid == 0:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
        except ChildProcessError:
            pass
