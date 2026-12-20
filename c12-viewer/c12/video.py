"""Low-latency RTSP reader (PyAV/FFmpeg) that hands frames to Qt."""
from __future__ import annotations

import threading
import time

import av
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

VISIBLE_URL = "rtsp://192.168.144.108:554/stream=1"
THERMAL_URL = "rtsp://192.168.144.108:555/stream=2"


class RtspStream(QObject):
    frame = Signal(QImage)
    status = Signal(str)

    def __init__(self, url: str, transport: str = "udp", parent=None):
        super().__init__(parent)
        self.url = url
        self.transport = transport
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_image: QImage | None = None
        self._no_nobuffer = False

    def start(self):
        self.stop()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        self._thread = None

    def set_url(self, url: str, transport: str | None = None):
        self.url = url
        if transport:
            self.transport = transport
        self.start()

    def _options(self):
        opts = {
            "flags": "low_delay",
            "max_delay": "0",
            "analyzeduration": "500000",
            "probesize": "65536",
            "timeout": "3000000",      # socket timeout, microseconds
        }
        if self.url.startswith("rtsp"):
            opts["rtsp_transport"] = self.transport
            if not self._no_nobuffer:
                opts["fflags"] = "nobuffer"   # lowest latency; dropped if it yields no frames
        return opts

    def _run(self):
        while not self._stop.is_set():
            self.status.emit("connecting")
            try:
                container = av.open(self.url, options=self._options(), timeout=(5, 3))
            except Exception as e:  # noqa: BLE001 - any open failure means retry
                self.status.emit(f"no signal ({type(e).__name__})")
                self._stop.wait(2)
                continue
            frames = packets = 0
            try:
                vs = container.streams.video[0]
                vs.thread_type = "AUTO"
                vs.codec_context.flags |= av.codec.context.Flags.low_delay
                self.status.emit("live")
                for packet in container.demux(vs):
                    if self._stop.is_set():
                        break
                    packets += 1
                    if packets > 150 and frames == 0 and not self._no_nobuffer:
                        break      # packets but nothing decodes: retry without nobuffer
                    for f in packet.decode():
                        frames += 1
                        rgb = f.to_ndarray(format="rgb24")
                        h, w, _ = rgb.shape
                        img = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
                        self.last_image = img
                        self.frame.emit(img)
            except Exception as e:  # noqa: BLE001
                self.status.emit(f"stream lost ({type(e).__name__})")
            finally:
                try:
                    container.close()
                except Exception:  # noqa: BLE001
                    pass
            if packets and not frames and not self._no_nobuffer and "fflags" in self._options():
                self._no_nobuffer = True
                self.status.emit("retrying without nobuffer")
            if not self._stop.is_set():
                time.sleep(1)
        self.status.emit("stopped")
