"""C12 Viewer (macOS / Windows): live video + gimbal/camera control for the Skydroid C12."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu,
    QMessageBox, QPushButton, QRadioButton, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from c12 import protocol as P
from c12.ai import AiLink
from c12.client import DEFAULT_IP, LOCAL_PORT as P_LOCAL_PORT, CameraClient
from c12.video import RtspStream

APP_NAME = "C12 Viewer"
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
THIS = "this Mac" if IS_MAC else "this PC"
# Files shipped next to app.py; PyInstaller unpacks them under sys._MEIPASS.
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
if IS_MAC:
    NET_ACCESS_HINT = ("C12 Viewer / Python is allowed in System Settings → Privacy & Security → "
                       "Local Network")
    DHCP_HINT = "Set Wi-Fi → Details → TCP/IP back to Using DHCP"
else:
    NET_ACCESS_HINT = ("Windows Firewall allows C12 Viewer / Python on Private networks "
                       "(Windows Security → Firewall → Allow an app through firewall)")
    DHCP_HINT = ("Set the Wi-Fi adapter back to 'Obtain an IP address automatically' "
                 "(Settings → Network → Wi-Fi → Hardware properties → IP assignment: Automatic)")


# --------------------------------------------------------------------------- video
class VideoView(QWidget):
    """Shows frames letterboxed; dragging inside acts as a virtual joystick."""
    clicked = Signal()
    drag = Signal(float, float)       # -1..1 each, (0, 0) on release

    def __init__(self, label: str, joystick: bool, parent=None):
        super().__init__(parent)
        self.label = label
        self.joystick = joystick
        self.image: QImage | None = None
        self.status = "connecting"
        self._press: QPointF | None = None
        self._cur: QPointF | None = None
        self.setMinimumSize(160, 90)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def set_image(self, img: QImage):
        self.image = img
        self.update()

    def set_status(self, s: str):
        self.status = s
        if s != "live":
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(10, 10, 10))
        if self.image is not None and self.status == "live":
            img = self.image.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
            p.drawImage((self.width() - img.width()) // 2, (self.height() - img.height()) // 2, img)
        else:
            p.setPen(QColor(150, 150, 150))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self.label}\n{self.status}")
        if self._press and self._cur:
            p.setPen(QPen(QColor(120, 200, 80, 200), 3))
            p.drawEllipse(self._press, 40, 40)
            p.drawLine(self._press, self._cur)
            p.setBrush(QColor(120, 200, 80, 200))
            p.drawEllipse(self._cur, 10, 10)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = self._cur = e.position()
            if not self.joystick:
                self.clicked.emit()

    def mouseMoveEvent(self, e):
        if self._press and self.joystick:
            self._cur = e.position()
            r = 120.0
            dx = max(-1.0, min(1.0, (self._cur.x() - self._press.x()) / r))
            dy = max(-1.0, min(1.0, (self._press.y() - self._cur.y()) / r))
            self.drag.emit(dx, dy)
            self.update()

    def mouseReleaseEvent(self, _):
        if self._press and self.joystick:
            self.drag.emit(0.0, 0.0)
        self._press = self._cur = None
        self.update()


# --------------------------------------------------------------------------- dialogs
class ImageParamsDialog(QDialog):
    """Same controls as the Android app's Image parameters panel."""
    changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Image parameters")
        self.effect = P.ImageEffect()
        self._loading = False
        lay = QVBoxLayout(self)
        self.status = QLabel("Reading current settings from camera…")
        lay.addWidget(self.status)
        grid = QGridLayout()
        self.sliders: dict[str, tuple[QSlider, QLabel]] = {}
        for row, (key, name) in enumerate([("tone", "Tone"), ("brightness", "Brightness"),
                                           ("saturation", "Saturation"), ("contrast", "Contrast ratio"),
                                           ("sharpness", "Sharpness")]):
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(0, 255)
            s.setMinimumWidth(320)
            v = QLabel("0")
            v.setMinimumWidth(32)
            s.valueChanged.connect(v.setNum)
            s.sliderReleased.connect(self._emit)
            s.valueChanged.connect(lambda _=0, sl=s: (not sl.isSliderDown()) and self._emit())
            grid.addWidget(QLabel(name), row, 0)
            grid.addWidget(s, row, 1)
            grid.addWidget(v, row, 2)
            self.sliders[key] = (s, v)
        lay.addLayout(grid)
        styles = QHBoxLayout()
        self.style_group = QButtonGroup(self)
        for i, name in enumerate(P.STYLES):
            rb = QRadioButton(name)
            self.style_group.addButton(rb, i)
            styles.addWidget(rb)
        self.style_group.idToggled.connect(self._style_toggled)
        lay.addLayout(styles)
        hint = QLabel("Sliders only apply in Custom; the other styles are camera presets.")
        hint.setStyleSheet("color: gray")
        lay.addWidget(hint)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.setEnabled_controls(False)

    def setEnabled_controls(self, on: bool):
        for b in self.style_group.buttons():
            b.setEnabled(on)
        custom = on and self.style_group.checkedId() == 0
        for s, _ in self.sliders.values():
            s.setEnabled(custom)

    def load(self, eff: P.ImageEffect):
        self._loading = True
        self.effect = eff
        for key, (s, _) in self.sliders.items():
            s.setValue(getattr(eff, key))
        btn = self.style_group.button(eff.style)
        if btn:
            btn.setChecked(True)
        self._loading = False
        self.status.setText("Connected — changes are sent to the camera as you make them.")
        self.setEnabled_controls(True)

    def fail(self, msg: str):
        self.status.setText(msg)

    def _style_toggled(self, idx: int, checked: bool):
        if checked:
            self.setEnabled_controls(True)
            self._emit()

    def _emit(self):
        if self._loading:
            return
        e = self.effect
        e.style = max(0, self.style_group.checkedId())
        for key, (s, _) in self.sliders.items():
            setattr(e, key, s.value())
        self.changed.emit(e)


def bool_setting(s: QSettings, key: str, default: bool) -> bool:
    return str(s.value(key, "true" if default else "false")) == "true"


def speed_setting(s: QSettings) -> tuple[str, int]:
    """("uniform" | "variable", gear). Migrates the old 'Gimbal max speed' value."""
    mode = s.value("speed_mode", "variable")
    if s.contains("speed_gear"):
        gear = int(s.value("speed_gear"))
    elif s.contains("speed"):                      # pre-PTZ-menu settings: max speed in deg/s
        gear = round(int(s.value("speed")) / P.SPEED_GEAR_DPS)
    else:
        gear = 4                                   # the Android app's default
    top = P.SPEED_UNIFORM_GEARS if mode == "uniform" else P.SPEED_VARIABLE_GEARS
    return mode, max(1, min(top, gear))


class PanTiltControlDialog(QDialog):
    """'Pan tilt control': which inputs may move the gimbal (stored in the app,
    like the Android app's checkboxes; nothing is sent to the camera)."""

    def __init__(self, s: QSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Pan tilt control")
        lay = QVBoxLayout(self)
        self.gesture = QCheckBox("Enable gesture (drag on the video)")
        self.gesture.setChecked(bool_setting(s, "enable_gesture", True))
        self.keyboard = QCheckBox("Enable keyboard (arrow keys / W A D)")
        self.keyboard.setChecked(bool_setting(s, "enable_keyboard", True))
        lay.addWidget(self.gesture)
        lay.addWidget(self.keyboard)
        note = QLabel("AI follow and Tracker need the AI tracking feature, which isn't ported yet.")
        note.setStyleSheet("color: gray"); note.setWordWrap(True)
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def save(self, s: QSettings):
        s.setValue("enable_gesture", "true" if self.gesture.isChecked() else "false")
        s.setValue("enable_keyboard", "true" if self.keyboard.isChecked() else "false")


class SpeedDialog(QDialog):
    """'Speed': uniform speed mode (gears 1-3) or variable speed mode (gears 1-6), 10 deg/s per gear."""

    def __init__(self, s: QSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Speed")
        mode, gear = speed_setting(s)
        lay = QVBoxLayout(self)
        self.uniform = QRadioButton("Uniform speed mode")
        self.variable = QRadioButton("Variable speed mode")
        row = QHBoxLayout(); row.addWidget(self.uniform); row.addWidget(self.variable)
        lay.addLayout(row)
        hint = QLabel()
        hint.setStyleSheet("color: gray"); hint.setWordWrap(True)
        lay.addWidget(hint)
        g = QHBoxLayout()
        g.addWidget(QLabel("Speed set"))
        self.slider = QSlider(Qt.Orientation.Horizontal); self.slider.setMinimumWidth(220)
        self.value = QLabel(); self.value.setMinimumWidth(70)
        g.addWidget(self.slider); g.addWidget(self.value)
        lay.addLayout(g)
        self._gear = {"uniform": gear if mode == "uniform" else 1,
                      "variable": gear if mode == "variable" else 4}

        def show_mode():
            m = self.mode()
            self.slider.blockSignals(True)
            self.slider.setRange(1, P.SPEED_UNIFORM_GEARS if m == "uniform" else P.SPEED_VARIABLE_GEARS)
            self.slider.setValue(self._gear[m])
            self.slider.blockSignals(False)
            self.value.setText(f"{self.slider.value() * P.SPEED_GEAR_DPS} deg/s")
            hint.setText("The gimbal always moves at the set speed." if m == "uniform"
                         else "The further you drag, the faster it moves, up to the set speed.")

        def gear_changed(v):
            self._gear[self.mode()] = v
            self.value.setText(f"{v * P.SPEED_GEAR_DPS} deg/s")

        (self.uniform if mode == "uniform" else self.variable).setChecked(True)
        self.uniform.toggled.connect(lambda _: show_mode())
        self.slider.valueChanged.connect(gear_changed)
        show_mode()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def mode(self) -> str:
        return "uniform" if self.uniform.isChecked() else "variable"

    def save(self, s: QSettings):
        s.setValue("speed_mode", self.mode())
        s.setValue("speed_gear", self.slider.value())


class FineAdjustDialog(QDialog):
    """'Pan tilt fine adjustment': each click nudges the gimbal's level trim one step."""
    send = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Pan tilt fine adjustment")
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        for row, axis in enumerate("XYZ"):
            grid.addWidget(QLabel(f"{axis} axis"), row, 0)
            for col, (txt, step) in enumerate((("－", f"{axis}_SUBTRACT"), ("＋", f"{axis}_ADD")), 1):
                b = QPushButton(txt); b.setFixedWidth(60)
                b.setAutoRepeat(True); b.setAutoRepeatDelay(500); b.setAutoRepeatInterval(250)
                b.clicked.connect(lambda _=False, st=step: self.send.emit(st))
                grid.addWidget(b, row, col)
        lay.addLayout(grid)
        clear = QPushButton("Clear adjustment")
        clear.clicked.connect(lambda: self.send.emit("CLEAR"))
        lay.addWidget(clear)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class CalibrationDialog(QDialog):
    """'PTZ calibration' menu (shown after the app's password, 999)."""
    send = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PTZ calibration")
        lay = QVBoxLayout(self)
        note = QLabel("Put the camera on a level, still surface before calibrating.")
        note.setWordWrap(True)
        lay.addWidget(note)
        for txt, frame, question in [
            ("Horizontal calibration", P.gimbal_calibrate_horizontal(), "Whether to calibrate PTZ?"),
            ("Vertical calibration", P.gimbal_calibrate_vertical(), "Whether to calibrate PTZ?"),
            ("Correction of pot lid effect (thermal)", P.thermal_pot_lid_correction(),
             "Before running this, point the thermal lens at ONE even-temperature surface that "
             "fills the whole view (e.g. a piece of cardboard held just in front of the lens) and "
             "keep it still.\n\nWhatever the thermal camera sees right now becomes its reference: "
             "anything else in view will show up afterwards as a shadow over the image. If that "
             "happens, run this again with the lens covered evenly.\n\nRun the correction now?"),
        ]:
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, f=frame, q=question, t=txt: self._confirm(t, q, f))
            lay.addWidget(b)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _confirm(self, title: str, question: str, frame: str):
        if QMessageBox.question(self, title, question) == QMessageBox.StandardButton.Yes:
            self.send.emit(frame)


class SettingsDialog(QDialog):
    def __init__(self, s: QSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        f = QFormLayout(self)
        self.ip = QLineEdit(s.value("ip", DEFAULT_IP))
        self.port = QSpinBox(); self.port.setRange(1, 65535); self.port.setValue(int(s.value("port", 5000)))
        self.vis = QLineEdit(s.value("visible_url", f"rtsp://{DEFAULT_IP}:554/stream=1"))
        self.thr = QLineEdit(s.value("thermal_url", f"rtsp://{DEFAULT_IP}:555/stream=2"))
        self.transport = QComboBox(); self.transport.addItems(["udp", "tcp"])
        self.transport.setCurrentText(s.value("transport", "udp"))
        self.inv_pitch = QCheckBox("Invert pitch"); self.inv_pitch.setChecked(s.value("invert_pitch", "false") == "true")
        self.inv_yaw = QCheckBox("Invert yaw"); self.inv_yaw.setChecked(s.value("invert_yaw", "false") == "true")
        f.addRow("Camera IP", self.ip)
        f.addRow("Control UDP port", self.port)
        f.addRow("Visible stream", self.vis)
        f.addRow("Thermal stream", self.thr)
        f.addRow("RTSP transport", self.transport)
        f.addRow("", self.inv_pitch)
        f.addRow("", self.inv_yaw)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        f.addRow(bb)

    def save(self, s: QSettings):
        old_ip = s.value("ip", DEFAULT_IP)
        ip = self.ip.text().strip()
        vis, thr = self.vis.text().strip(), self.thr.text().strip()
        if ip != old_ip:   # keep stream URLs in step with a changed IP
            vis, thr = vis.replace(old_ip, ip), thr.replace(old_ip, ip)
        s.setValue("ip", ip); s.setValue("port", self.port.value())
        s.setValue("visible_url", vis); s.setValue("thermal_url", thr)
        s.setValue("transport", self.transport.currentText())
        s.setValue("invert_pitch", "true" if self.inv_pitch.isChecked() else "false")
        s.setValue("invert_yaw", "true" if self.inv_yaw.isChecked() else "false")


# --------------------------------------------------------------------------- main window
def round_button(text: str, tip: str) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setFixedSize(52, 52)
    b.setStyleSheet("QToolButton{background:rgba(60,45,40,200);color:white;border-radius:26px;font-size:20px}"
                    "QToolButton:hover{background:rgba(110,80,60,230)}"
                    "QToolButton:checked{background:rgba(200,40,40,230)}")
    return b


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 760)
        ini = os.environ.get("C12_SETTINGS_INI")   # used by tests; normal runs use the system settings store
        self.settings = QSettings(ini, QSettings.Format.IniFormat) if ini else QSettings("C12Viewer", "C12Viewer")
        s = self.settings

        self.client = CameraClient(s.value("ip", DEFAULT_IP), int(s.value("port", 5000)), self)
        self.client.connected_changed.connect(self._on_connected)
        self.client.ip_conflict.connect(self._on_ip_conflict)
        self.client.log.connect(lambda m: self.statusBar().showMessage(m, 5000))
        self.ai = AiLink(s.value("ip", DEFAULT_IP), parent=self)
        self.ai.diagnosis_done.connect(self._diagnosis_done)

        tr = s.value("transport", "udp")
        self.vis_stream = RtspStream(s.value("visible_url", f"rtsp://{DEFAULT_IP}:554/stream=1"), tr, self)
        self.thr_stream = RtspStream(s.value("thermal_url", f"rtsp://{DEFAULT_IP}:555/stream=2"), tr, self)

        # Views: big one is a joystick, small one swaps on click.
        self.main_view = VideoView("Visible", joystick=True)
        self.pip_view = VideoView("Thermal", joystick=False)
        self.pip_view.setParent(self.main_view)
        self.pip_view.clicked.connect(self.swap_views)
        self.main_view.drag.connect(self._joystick)
        self._swapped = False
        self._wire_streams()

        self.setCentralWidget(self.main_view)
        self._build_overlay()
        self._build_status()
        self._build_keys()

        # Gimbal: send speed at 10 Hz while moving, then a couple of stops.
        self._move = [0.0, 0.0]
        self._keys: set[int] = set()
        self._drag = (0.0, 0.0)
        self._stop_sends = 0
        self._gimbal_timer = QTimer(self)
        self._gimbal_timer.timeout.connect(self._gimbal_tick)
        self._gimbal_timer.start(100)

        self.recording = False
        self.client.start()
        self.vis_stream.start()
        self.thr_stream.start()
        self.image_dialog: ImageParamsDialog | None = None

    # ---------------------------------------------------------------- layout
    def _wire_streams(self):
        for conn in getattr(self, "_conns", []):
            QObject.disconnect(conn)
        big, small = (self.thr_stream, self.vis_stream) if self._swapped else (self.vis_stream, self.thr_stream)
        self.main_view.label = "Thermal" if self._swapped else "Visible"
        self.pip_view.label = "Visible" if self._swapped else "Thermal"
        self._conns = [big.frame.connect(self.main_view.set_image), big.status.connect(self.main_view.set_status),
                       small.frame.connect(self.pip_view.set_image), small.status.connect(self.pip_view.set_status)]
        for view, st in ((self.main_view, big), (self.pip_view, small)):
            view.image = st.last_image
            view.status = "live" if st.last_image is not None else "connecting"
            view.update()

    def swap_views(self):
        self._swapped = not self._swapped
        self._wire_streams()

    def _build_overlay(self):
        mv = self.main_view
        # right column
        self.right = QWidget(mv)
        col = QVBoxLayout(self.right); col.setSpacing(10)
        for text, tip, fn in [("⇤⇥", "Yaw return to center", lambda: self.client.send(P.gimbal_yaw_center())),
                              ("◎", "Overall return to center (C)", lambda: self.client.send(P.gimbal_center())),
                              ("⤓", "One click down (V)", lambda: self.client.send(P.gimbal_look_down())),
                              ("＋", "Zoom in (+)", lambda: self.client.send(P.zoom_in())),
                              ("－", "Zoom out (-)", lambda: self.client.send(P.zoom_out()))]:
            b = round_button(text, tip); b.clicked.connect(fn); col.addWidget(b)
        # bottom toolbar
        self.bottom = QWidget(mv)
        row = QHBoxLayout(self.bottom); row.setSpacing(14)
        self.rec_btn = round_button("●", "Record on camera SD card (R)")
        self.rec_btn.setCheckable(True)
        self.rec_btn.clicked.connect(self.toggle_record)
        photo = round_button("📷", "Take photo on camera (P)"); photo.clicked.connect(self.take_photo)
        snap = round_button("🖼", f"Save snapshot to {THIS.split()[-1]} (S)"); snap.clicked.connect(self.save_snapshot)
        swap = round_button("⇄", "Swap visible / thermal (Tab)"); swap.clicked.connect(self.swap_views)
        pal = round_button("🎨", "Thermal palette"); pal.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(pal)
        for name, code in P.PALETTES:
            menu.addAction(name, lambda c=code: self.client.send(P.set_palette(c)))
        pal.setMenu(menu)
        img = round_button("◐", "Image parameters (I)"); img.clicked.connect(self.open_image_params)
        ptz = round_button("✥", "Pan tilt (PTZ) settings"); ptz.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        ptz.setMenu(self._build_ptz_menu(ptz))
        gear = round_button("⚙", "Settings"); gear.clicked.connect(self.open_settings)
        for b in (self.rec_btn, photo, snap, swap, pal, img, ptz, gear):
            row.addWidget(b)
        self._place_overlay()

    def _build_ptz_menu(self, parent) -> QMenu:
        """Same entries as the Android app's C12 menu."""
        m = QMenu(parent)
        m.addAction("Pan tilt control…", self.open_pan_tilt_control)
        m.addAction("AI serial port diagnosis", self.run_ai_diagnosis)
        m.addAction("PTZ calibration…", self.open_calibration)
        m.addAction("Pan tilt fine adjustment…", self.open_fine_adjust)
        work = m.addMenu("Operating mode")
        work.addAction("Hoisting mode", lambda: self.set_operating_mode("Hoisting mode", P.gimbal_mode_hoisting()))
        work.addAction("Flip mode", lambda: self.set_operating_mode("Flip mode", P.gimbal_mode_flip()))
        m.addAction("Speed…", self.open_speed)
        return m

    def _build_status(self):
        self.link_label = QLabel()
        self.statusBar().addPermanentWidget(self.link_label)
        self._on_connected(False)
        self.statusBar().showMessage("Drag on the video or use arrow keys / WASD to move the gimbal")

    def _build_keys(self):
        for seq, fn in [("C", lambda: self.client.send(P.gimbal_center())),
                        ("V", lambda: self.client.send(P.gimbal_look_down())),
                        ("+", lambda: self.client.send(P.zoom_in())), ("=", lambda: self.client.send(P.zoom_in())),
                        ("-", lambda: self.client.send(P.zoom_out())),
                        ("P", self.take_photo), ("R", lambda: (self.rec_btn.toggle(), self.toggle_record())),
                        ("S", self.save_snapshot), ("Tab", self.swap_views), ("I", self.open_image_params)]:
            a = QAction(self); a.setShortcut(QKeySequence(seq)); a.triggered.connect(fn); self.addAction(a)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_overlay()

    def _place_overlay(self):
        mv = self.main_view
        w, h = mv.width(), mv.height()
        pw = max(200, int(w * 0.28)); ph = int(pw * 9 / 16)
        self.pip_view.setGeometry(0, h - ph, pw, ph)
        self.right.adjustSize()
        self.right.move(w - self.right.width() - 12, max(12, (h - self.right.height()) // 2))
        self.bottom.adjustSize()
        self.bottom.move((w - self.bottom.width()) // 2 + pw // 4, h - self.bottom.height() - 8)
        self.pip_view.raise_(); self.right.raise_(); self.bottom.raise_()

    # ---------------------------------------------------------------- actions
    def _on_connected(self, ok: bool):
        if self.client._conflict:
            return
        self.link_label.setText(f"Camera control: {'connected' if ok else 'no reply'}  ({self.client.ip}:{self.client.port})")
        self.link_label.setStyleSheet(f"color: {'#6c6' if ok else '#d88'}")
        if ok:
            self.client.request(P.read_record_state(), self._got_record_state)
            d = self.image_dialog
            if d is not None and d.isVisible() and not d.style_group.buttons()[0].isEnabled():
                d.status.setText("Camera connected, reading current settings…")
                self._read_image_effect(d, attempt=1)

    def _on_ip_conflict(self, conflict: bool):
        if conflict:
            self.link_label.setText(f"⚠ {THIS.capitalize()} is using the camera's IP {self.client.ip}. "
                                    + DHCP_HINT)
            self.link_label.setStyleSheet("color: #fb4; font-weight: bold")
        else:
            self._on_connected(self.client.connected)

    def _got_record_state(self, r):
        self.recording = r.data.endswith("1")
        self.rec_btn.setChecked(self.recording)

    def toggle_record(self):
        self.recording = self.rec_btn.isChecked()
        self.client.send(P.start_record() if self.recording else P.stop_record())
        self.statusBar().showMessage("Recording started on camera" if self.recording else "Recording stopped", 3000)

    def take_photo(self):
        self.client.send(P.take_picture())
        self.statusBar().showMessage("Photo taken on camera SD card", 3000)

    def save_snapshot(self):
        st = self.thr_stream if self._swapped else self.vis_stream
        if st.last_image is None:
            self.statusBar().showMessage("No video frame to save yet", 3000)
            return
        folder = Path.home() / "Pictures" / "C12 Viewer"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / time.strftime("C12_%Y%m%d_%H%M%S.png")
        st.last_image.save(str(path))
        self.statusBar().showMessage(f"Saved {path}", 5000)

    def open_image_params(self):
        if self.image_dialog is None:
            self.image_dialog = ImageParamsDialog(self)
            self.image_dialog.changed.connect(lambda e: self.client.send(e.to_command()))
        d = self.image_dialog
        d.setEnabled_controls(False)
        d.status.setText("Reading current settings from camera…")
        d.show(); d.raise_()
        self._read_image_effect(d, attempt=1)

    def _read_image_effect(self, d: "ImageParamsDialog", attempt: int, attempts: int = 3):
        """Ask for the current image settings; a UDP request or reply can get lost, so
        try a few times (1.5 s each) before reporting why nothing came back."""
        def ok(r):
            if len(r.data) >= 12:
                d.load(P.ImageEffect.from_data(r.data))
            else:
                d.fail(f"Unexpected reply from the camera: {r.raw}")

        def timeout():
            if not d.isVisible():
                return
            if attempt < attempts:
                d.status.setText(f"No answer yet, retrying ({attempt + 1}/{attempts})…")
                self._read_image_effect(d, attempt + 1, attempts)
            else:
                d.fail(self._no_reply_reason("the image parameters request"))

        self.client.request(P.read_image_effect(), ok, timeout, timeout=1.5)

    def _no_reply_reason(self, what: str) -> str:
        c = self.client
        if c._conflict:
            return (f"No reply to {what}: {THIS} is using the camera's own IP {c.ip}. "
                    "Set its network back to DHCP or another address such as 192.168.144.50.")
        if c.last_send_error:
            return (f"No reply to {what}: the system refused to send to {c.ip} ({c.last_send_error}). "
                    f"Check {THIS} can reach the camera's network (192.168.144.x, directly or through "
                    f"the Jetson's SkydroidLink Wi-Fi) and that {NET_ACCESS_HINT}.")
        if c.local_port != P_LOCAL_PORT:
            return (f"No reply to {what}: UDP port {P_LOCAL_PORT} on {THIS} is used by another program, "
                    f"so replies from the camera can't reach C12 Viewer (it is listening on {c.local_port}). "
                    "Quit the other camera app / second C12 Viewer window and reopen this one.")
        if not c.ever_replied:
            return (f"No reply to {what}: the camera at {c.ip}:{c.port} hasn't answered anything since the app "
                    f"started. Check it is powered, {THIS} can reach the camera's network (192.168.144.x), "
                    f"and that {NET_ACCESS_HINT}.")
        if not c.connected:
            return (f"No reply to {what}: the camera stopped answering a moment ago. "
                    "Check the cable / radio link and try again.")
        return (f"No reply to {what}, although the camera answers other commands. "
                "Its firmware may not support image parameters on this channel; try again, "
                "or check the Android app shows them for this camera.")

    # ---------------------------------------------------------------- PTZ menu
    def open_pan_tilt_control(self):
        dlg = PanTiltControlDialog(self.settings, self)
        if dlg.exec():
            dlg.save(self.settings)
            if not bool_setting(self.settings, "enable_keyboard", True):
                self._keys.clear()
            if not bool_setting(self.settings, "enable_gesture", True):
                self._drag = (0.0, 0.0)

    def run_ai_diagnosis(self):
        if self.ai.diagnosing:
            return
        self.statusBar().showMessage("Diagnosis in progress, please wait…", 4000)
        self.ai.start_diagnosis()

    def _diagnosis_done(self, ok: bool, msg: str):
        self.statusBar().showMessage(msg, 8000)
        (QMessageBox.information if ok else QMessageBox.warning)(self, "AI serial port diagnosis", msg)

    def open_calibration(self):
        pw, ok = QInputDialog.getText(self, "PTZ calibration", "Password:", QLineEdit.EchoMode.Password)
        if not ok:
            return
        if pw.strip().lower() != "999":           # same gate as the Android app
            QMessageBox.warning(self, "PTZ calibration", "Wrong password")
            return
        dlg = CalibrationDialog(self)
        dlg.send.connect(lambda f: (self.client.send(f),
                                    self.statusBar().showMessage("Calibration command sent", 4000)))
        dlg.exec()

    def open_fine_adjust(self):
        if getattr(self, "fine_dialog", None) is None:
            self.fine_dialog = FineAdjustDialog(self)
            self.fine_dialog.send.connect(lambda st: self.client.send(P.gimbal_fine_tune(st)))
        self.fine_dialog.show(); self.fine_dialog.raise_()

    def set_operating_mode(self, name: str, frame: str):
        if QMessageBox.question(self, "Operating mode",
                                f"Switch the gimbal to {name}?\n\nThe camera may restart after the change.") \
                == QMessageBox.StandardButton.Yes:
            self.client.send(frame)
            self.statusBar().showMessage(f"{name} sent", 4000)

    def open_speed(self):
        dlg = SpeedDialog(self.settings, self)
        if dlg.exec():
            dlg.save(self.settings)
            mode, gear = speed_setting(self.settings)
            self.statusBar().showMessage(
                f"{'Uniform' if mode == 'uniform' else 'Variable'} speed, {gear * P.SPEED_GEAR_DPS} deg/s", 4000)

    def open_settings(self):
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec():
            dlg.save(self.settings)
            s = self.settings
            self.client.set_target(s.value("ip"), int(s.value("port")))
            self.ai.set_target(s.value("ip"))
            tr = s.value("transport")
            self.vis_stream.set_url(s.value("visible_url"), tr)
            self.thr_stream.set_url(s.value("thermal_url"), tr)

    # ---------------------------------------------------------------- gimbal
    _KEYMAP = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_A: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_D: (1, 0),
               Qt.Key.Key_Up: (0, 1), Qt.Key.Key_W: (0, 1), Qt.Key.Key_Down: (0, -1)}

    def keyPressEvent(self, e):
        if e.key() in self._KEYMAP:
            if not e.isAutoRepeat() and bool_setting(self.settings, "enable_keyboard", True):
                self._keys.add(e.key())
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if not e.isAutoRepeat():
            self._keys.discard(e.key())
        super().keyReleaseEvent(e)

    def _joystick(self, dx: float, dy: float):
        if bool_setting(self.settings, "enable_gesture", True) or (dx, dy) == (0.0, 0.0):
            self._drag = (dx, dy)

    def _gimbal_tick(self):
        yaw = sum(self._KEYMAP[k][0] for k in self._keys if k in self._KEYMAP) + self._drag[0]
        pitch = sum(self._KEYMAP[k][1] for k in self._keys if k in self._KEYMAP) + self._drag[1]
        yaw, pitch = max(-1, min(1, yaw)), max(-1, min(1, pitch))
        s = self.settings
        mode, gear = speed_setting(s)
        vmax = float(gear * P.SPEED_GEAR_DPS)
        if mode == "uniform":       # any deflection moves at the set speed
            yaw = 0.0 if abs(yaw) <= 0.02 else (1.0 if yaw > 0 else -1.0)
            pitch = 0.0 if abs(pitch) <= 0.02 else (1.0 if pitch > 0 else -1.0)
        if s.value("invert_pitch", "false") == "true":
            pitch = -pitch
        if s.value("invert_yaw", "false") == "true":
            yaw = -yaw
        if abs(yaw) > 0.02 or abs(pitch) > 0.02:
            self.client.send(P.gimbal_speed(yaw * vmax, pitch * vmax))
            self._stop_sends = 3
        elif self._stop_sends > 0:
            self.client.send(P.gimbal_speed(0, 0))
            self._stop_sends -= 1

    def closeEvent(self, e):
        self.client.send(P.gimbal_speed(0, 0))
        self.vis_stream.stop(); self.thr_stream.stop(); self.client.stop(); self.ai.stop()
        super().closeEvent(e)


def main():
    if IS_WIN:   # own taskbar icon instead of Python's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("C12Viewer.App")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    icon = BASE_DIR / "assets" / "icon.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
