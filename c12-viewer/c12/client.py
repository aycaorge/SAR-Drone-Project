"""UDP link to the C12, with request/reply matching and a heartbeat."""
from __future__ import annotations

import socket
import sys
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from . import protocol as P

DEFAULT_IP = "192.168.144.108"
DEFAULT_PORT = 5000
LOCAL_PORT = 5000


def udp_socket() -> socket.socket:
    """A UDP socket that keeps working on Windows when the far end isn't listening.

    Windows reports an ICMP "port unreachable" as ConnectionResetError on the
    next recvfrom(); SIO_UDP_CONNRESET turns that off. Other systems ignore this.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if sys.platform == "win32":
        try:
            s.ioctl(socket.SIO_UDP_CONNRESET, False)
        except (AttributeError, OSError, ValueError):
            pass
    return s


class CameraClient(QObject):
    reply = Signal(object)            # protocol.Reply, for every frame received
    connected_changed = Signal(bool)
    log = Signal(str)
    ip_conflict = Signal(bool)        # True when this computer itself holds the camera's IP

    def __init__(self, ip: str = DEFAULT_IP, port: int = DEFAULT_PORT, parent=None):
        super().__init__(parent)
        self.ip, self.port = ip, port
        self._sock: socket.socket | None = None
        self._rx: threading.Thread | None = None
        self._running = False
        self._last_rx = 0.0
        self._connected = False
        # cmd -> list of (deadline, on_ok, on_timeout)
        self._pending: dict[str, list[tuple[float, Callable, Callable | None]]] = {}
        self._lock = threading.Lock()
        self.reply.connect(self._dispatch)

        self._tick = QTimer(self)
        self._tick.timeout.connect(self._on_tick)
        self._hb_counter = 0
        self._conflict = False
        self.local_port: int | None = None     # the UDP port replies must reach
        self.last_send_error: str | None = None
        self.ever_replied = False              # any reply since start()

    # ------------------------------------------------------------ lifecycle
    def start(self):
        self.stop()
        s = udp_socket()
        try:
            s.bind(("", LOCAL_PORT))          # the Android app listens on 5000 too
        except OSError:
            s.bind(("", 0))
            self.log.emit(f"Local UDP port {LOCAL_PORT} busy, using {s.getsockname()[1]}")
        s.settimeout(0.5)
        self.local_port = s.getsockname()[1]
        self.last_send_error = None
        self.ever_replied = False
        self._sock = s
        self._running = True
        self._rx = threading.Thread(target=self._rx_loop, daemon=True)
        self._rx.start()
        self._tick.start(200)
        self._check_conflict()
        self.send(P.read_version())

    def stop(self):
        self._running = False
        self._tick.stop()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None
        self._set_connected(False)

    def set_target(self, ip: str, port: int = DEFAULT_PORT):
        self.ip, self.port = ip, port
        self.start()

    # ------------------------------------------------------------ sending
    def send(self, frame: str):
        if not self._sock:
            return
        try:
            self._sock.sendto(frame.encode("ascii"), (self.ip, self.port))
            self.last_send_error = None
        except OSError as e:
            self.last_send_error = str(e)
            self.log.emit(f"Send failed: {e}")

    def request(self, frame: str, on_ok: Callable[[P.Reply], None],
                on_timeout: Callable[[], None] | None = None, timeout: float = 3.0):
        """Send a frame and call on_ok with the first reply carrying the same command."""
        cmd = frame[7:10]
        with self._lock:
            self._pending.setdefault(cmd, []).append((time.monotonic() + timeout, on_ok, on_timeout))
        self.send(frame)

    # ------------------------------------------------------------ receiving
    def _rx_loop(self):
        while self._running and self._sock:
            try:
                data, _ = self._sock.recvfrom(4096)
            except (socket.timeout, ConnectionResetError):
                continue
            except OSError:
                break
            text = data.decode("ascii", errors="replace")
            for f in P.split_frames(text):
                r = P.parse(f)
                if r:
                    self.reply.emit(r)     # queued to the GUI thread

    def _dispatch(self, r: P.Reply):
        if r.src == "U":
            return      # our own request echoed back (e.g. this computer holds the camera's IP)
        self._last_rx = time.monotonic()
        self.ever_replied = True
        self._set_connected(True)
        if not r.checksum_ok:
            self.log.emit(f"Checksum mismatch: {r.raw}")
        with self._lock:
            waiters = self._pending.pop(r.cmd, [])
        for _, ok, _ in waiters:
            ok(r)

    def _on_tick(self):
        now = time.monotonic()
        expired = []
        with self._lock:
            for cmd, lst in list(self._pending.items()):
                keep = [w for w in lst if w[0] > now]
                expired += [w for w in lst if w[0] <= now]
                if keep:
                    self._pending[cmd] = keep
                else:
                    del self._pending[cmd]
        for _, _, on_timeout in expired:
            if on_timeout:
                on_timeout()
        self._hb_counter += 1
        if self._hb_counter % 10 == 0:                # every 2 s
            self._check_conflict()
            self.send(P.read_version())
        if self._connected and now - self._last_rx > 5:
            self._set_connected(False)

    def _check_conflict(self):
        conflict = ip_is_local(self.ip) and not self.ip.startswith("127.")
        if conflict != self._conflict:
            self._conflict = conflict
            self.ip_conflict.emit(conflict)

    def _set_connected(self, value: bool):
        if value != self._connected:
            self._connected = value
            self.connected_changed.emit(value)

    @property
    def connected(self) -> bool:
        return self._connected


def ip_is_local(ip: str) -> bool:
    """True if one of this computer's own network interfaces has this address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as t:
            t.bind((ip, 0))
        return True
    except OSError:
        return False
