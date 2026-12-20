"""UDP link to the C12's AI module (port 1030), used for the serial-port diagnosis."""
from __future__ import annotations

import socket
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from . import protocol as P
from .client import udp_socket

DIAGNOSIS_TIMEOUT_MS = 3000     # same as the Android app


class AiLink(QObject):
    packet = Signal(object)              # protocol.AiPacket
    diagnosis_done = Signal(bool, str)   # ok, message

    def __init__(self, ip: str, port: int = P.AI_PORT, parent=None):
        super().__init__(parent)
        self.ip, self.port = ip, port
        self._sock: socket.socket | None = None
        self._running = False
        self._seq = 0
        self._diag_running = False
        self._diag_timer = QTimer(self)
        self._diag_timer.setSingleShot(True)
        self._diag_timer.timeout.connect(self._diag_timeout)
        self.packet.connect(self._on_packet)

    def set_target(self, ip: str, port: int = P.AI_PORT):
        self.ip, self.port = ip, port
        if self._sock:
            self.stop()
            self._open()

    def _open(self):
        s = udp_socket()
        try:
            s.bind(("", P.AI_PORT))          # the Android app uses 1030 locally too
        except OSError:
            s.bind(("", 0))
        s.settimeout(0.5)
        self._sock = s
        self._running = True
        threading.Thread(target=self._rx_loop, daemon=True).start()

    def stop(self):
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None

    def send(self, data: bytes):
        if not self._sock:
            self._open()
        try:
            self._sock.sendto(data, (self.ip, self.port))
        except OSError:
            pass

    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0xFFFF
        return self._seq

    def _rx_loop(self):
        while self._running and self._sock:
            try:
                data, _ = self._sock.recvfrom(4096)
            except (socket.timeout, ConnectionResetError):
                continue
            except OSError:
                break
            for pkt in P.parse_ai_packets(data):
                self.packet.emit(pkt)          # queued to the GUI thread

    # ------------------------------------------------------------ diagnosis
    @property
    def diagnosing(self) -> bool:
        return self._diag_running

    def start_diagnosis(self):
        """Ask the AI module to forward the flight controller's attitude; any
        attitude packet within 3 s means the AI <-> FC serial link works."""
        if self._diag_running:
            return
        self._diag_running = True
        self.send(P.ai_fc_attitude_enable(True, self._next_seq()))
        self._diag_timer.start(DIAGNOSIS_TIMEOUT_MS)

    def _finish(self, ok: bool, msg: str):
        self._diag_running = False
        self._diag_timer.stop()
        self.send(P.ai_fc_attitude_enable(False, self._next_seq()))
        self.diagnosis_done.emit(ok, msg)

    def _on_packet(self, pkt: P.AiPacket):
        if self._diag_running and pkt.cmd == P.AI_CMD_FC_ATTITUDE and len(pkt.payload) >= 8:
            vals = ", ".join(str(v) for v in P.fc_attitude(pkt.payload))
            self._finish(True, f"AI serial communication OK (flight controller attitude: {vals})")

    def _diag_timeout(self):
        if self._diag_running:
            self._finish(False, "AI serial communication error, please check the cable connection")
