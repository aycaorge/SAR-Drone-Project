"""Skydroid C12 control protocol, reverse-engineered from SkydroidCameraFPV.apk.

Commands are ASCII text frames sent over UDP to the camera (default
192.168.144.108:5000). A frame looks like:

    #TP U D 2 r IQE 00 <cs> \r\n
    |   | | | | |   |  |
    |   | | | | |   |  +-- checksum: sum of all preceding bytes & 0xFF, 2 upper-case hex
    |   | | | | |   +----- data (hex text)
    |   | | | | +--------- 3-letter command
    |   | | | +----------- 'r' read / 'w' write
    |   | | +------------- data length, one hex digit
    |   | +--------------- destination: D = camera, G = gimbal, M = lens
    |   +----------------- source: U = user / app
    +--------------------- fixed header

Replies come back with source and destination swapped (e.g. "#TPDU2rIQE...").
"""
from __future__ import annotations

from dataclasses import dataclass

HEADER = "#TP"
TERMINATOR = "\r\n"


def checksum(body: str) -> str:
    return "%02X" % (sum(body.encode("ascii")) & 0xFF)


def build(dst: str, rw: str, cmd: str, data: str = "") -> str:
    """Return a full frame (with checksum and CRLF) ready to send."""
    if len(data) > 15:
        raise ValueError("data too long for one-digit length field")
    body = f"{HEADER}U{dst}{len(data):X}{rw}{cmd}{data}"
    return body + checksum(body) + TERMINATOR


def s8hex(value: int) -> str:
    """Signed byte as two hex digits (two's complement), like the app's byte2Hex."""
    return "%02X" % (int(value) & 0xFF)


def u8hex(value: int) -> str:
    value = max(0, min(255, int(value)))
    return "%02X" % value


@dataclass
class Reply:
    src: str
    dst: str
    rw: str
    cmd: str
    data: str
    checksum_ok: bool
    raw: str


def parse(frame: str) -> Reply | None:
    """Parse one reply frame. Returns None if it doesn't look like a #TP frame."""
    frame = frame.strip()
    if not frame.startswith(HEADER) or len(frame) < 12:
        return None
    try:
        src, dst = frame[3], frame[4]
        length = int(frame[5], 16)
        rw = frame[6]
        cmd = frame[7:10]
        data = frame[10:10 + length]
        cs = frame[10 + length:12 + length]
    except (IndexError, ValueError):
        return None
    body = frame[:10 + length]
    return Reply(src, dst, rw, cmd, data, cs.upper() == checksum(body), frame)


def split_frames(text: str) -> list[str]:
    """A datagram may hold several frames; split on the header."""
    parts = text.split(HEADER)
    return [HEADER + p for p in parts[1:] if p.strip()]


# --------------------------------------------------------------------------
# Command builders (names follow the Android SDK's TopCameraCore /
# SkydroidGimbalControlCore methods they were taken from).
# --------------------------------------------------------------------------

# Camera ("D")
def read_version() -> str: return build("D", "r", "VER", "00")
def read_model() -> str: return build("D", "r", "MOD", "00")
def read_record_state() -> str: return build("D", "r", "REC", "00")
def take_picture() -> str: return build("D", "w", "CAP", "01")
def start_record() -> str: return build("D", "w", "REC", "01")
def stop_record() -> str: return build("D", "w", "REC", "00")
def zoom_in() -> str: return build("D", "w", "DZM", "0A")
def zoom_out() -> str: return build("D", "w", "DZM", "0B")
def read_zoom() -> str: return build("D", "r", "DZM", "00")
def read_palette() -> str: return build("D", "r", "IMG", "00")
def read_image_effect() -> str: return build("D", "r", "IQE", "00")


def set_palette(code: str) -> str:
    return build("D", "w", "IMG", code)


# Thermal palette codes (ThermalPalette enum in the SDK).
PALETTES = [
    ("White hot", "01"),
    ("Black hot", "0B"),
    ("Sepia", "03"),
    ("Ironbow", "04"),
    ("Rainbow", "05"),
    ("Night", "06"),
    ("Aurora", "07"),
    ("Red hot", "08"),
    ("Jungle", "09"),
    ("Medical", "0A"),
]

# Image-effect styles (radio buttons in the app's Image parameters panel).
STYLES = ["Custom", "Standard", "Bright", "Flamboyant"]


@dataclass
class ImageEffect:
    id: int = 0
    style: int = 0          # index into STYLES
    tone: int = 0
    brightness: int = 128
    saturation: int = 128
    contrast: int = 128
    sharpness: int = 128

    @classmethod
    def from_data(cls, data: str) -> "ImageEffect":
        # Layout from TopCameraCore$u: id(1) style(1) then five 2-digit hex bytes.
        h = lambda s: int(s, 16)
        return cls(h(data[0]), h(data[1]), h(data[2:4]), h(data[4:6]),
                   h(data[6:8]), h(data[8:10]), h(data[10:12]))

    def to_command(self) -> str:
        data = (f"{self.id:X}{self.style:X}" + u8hex(self.tone) + u8hex(self.brightness)
                + u8hex(self.saturation) + u8hex(self.contrast) + u8hex(self.sharpness))
        return build("D", "w", "IQE", data)


# Gimbal ("G")
SPEED_UNIT = 0.5   # deg/s per step (SDK constant)
SPEED_MAX = 127


def _speed(deg_per_s: float) -> int:
    return max(-SPEED_MAX, min(SPEED_MAX, int(deg_per_s / SPEED_UNIT)))


def gimbal_speed(yaw_dps: float, pitch_dps: float) -> str:
    """Move yaw and pitch at the given rates (0, 0 = stop)."""
    return build("G", "w", "GSM", s8hex(_speed(yaw_dps)) + s8hex(_speed(pitch_dps)))


def gimbal_center() -> str: return build("G", "w", "PTZ", "05")      # AKey.MID
def gimbal_look_up() -> str: return build("G", "w", "PTZ", "01")     # AKey.TOP
def gimbal_look_down() -> str: return build("G", "w", "PTZ", "02")   # AKey.DOWN
def gimbal_yaw_center() -> str: return build("G", "w", "GAY", "000063")


# Operating mode (SkydroidGimbalControlCore.setGimbalAssemblyMode). The camera
# may restart after this changes.
def gimbal_mode_hoisting() -> str: return build("G", "w", "PTZ", "0A")   # HOISTING
def gimbal_mode_flip() -> str: return build("G", "w", "PTZ", "0B")       # INVERSION ("Flip mode")


# PTZ calibration (setGimbalCalibration). The app hides it behind password "999".
def gimbal_calibrate_horizontal() -> str: return build("G", "w", "PTZ", "0C")   # H_CALIBRATION
def gimbal_calibrate_vertical() -> str: return build("G", "w", "PTZ", "0D")     # V_CALIBRATION


def thermal_pot_lid_correction() -> str:
    """'Correction of Pot Lid Effect' in the calibration menu: C12.setCorrectionOfPotLidEffect
    -> TopCameraCore.setExtConfig(ExtConfig(led=False, osd=False, calibrationThermal=True)).
    Note this frame uses a lower-case "#tp" header in the SDK."""
    body = "#tpUD4wEXT0" + "1" + "0" + "0"     # "0" + calibrationThermal + osd + led
    return body + checksum(body) + TERMINATOR


# Pan tilt fine adjustment (setGimbalFineTuning), one step per click.
FINE_TUNING = {
    "X_ADD": "0E", "X_SUBTRACT": "0F",
    "Y_ADD": "10", "Y_SUBTRACT": "11",
    "Z_ADD": "12", "Z_SUBTRACT": "13",
    "CLEAR": "14",
}


def gimbal_fine_tune(step: str) -> str:
    return build("G", "w", "PTZ", FINE_TUNING[step])


# Speed (GimbalSpeedDialog): stored by the app, not sent to the camera. A gear
# is 10 deg/s; uniform mode has gears 1-3, variable mode 1-6 (default 4).
SPEED_GEAR_DPS = 10
SPEED_UNIFORM_GEARS = 3
SPEED_VARIABLE_GEARS = 6


# --------------------------------------------------------------------------
# AI module ("SkyAiCam", rcsdk.g.d): a separate binary protocol on UDP 1030
# (same IP as the camera, local port 1030 too). Used by "AI serial port
# diagnosis", which checks the AI board can hear the flight controller.
#
#   AA A5 | len (u16 LE) | seq (u16 LE) | cmd (u8) | payload | crc16 (LE) | CD
#
# crc16 is CRC-16/XMODEM (poly 0x1021, init 0) over everything before it.
# --------------------------------------------------------------------------
AI_PORT = 1030
AI_CMD_FC_ATTITUDE_ENABLE = 0x07     # payload [3, enable]
AI_CMD_AI_ENABLE = 0x09              # payload [4, 1, enable, 0]
AI_CMD_FC_ATTITUDE = 0x22            # pushed by the AI module: 4 x int16 LE


def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def ai_packet(cmd: int, payload: bytes, seq: int = 0) -> bytes:
    n = len(payload)
    head = bytes([0xAA, 0xA5, n & 0xFF, n >> 8 & 0xFF, seq & 0xFF, seq >> 8 & 0xFF, cmd & 0xFF]) + payload
    crc = crc16_xmodem(head)
    return head + bytes([crc & 0xFF, crc >> 8, 0xCD])


def ai_fc_attitude_enable(enable: bool, seq: int = 0) -> bytes:
    return ai_packet(AI_CMD_FC_ATTITUDE_ENABLE, bytes([3, 1 if enable else 0]), seq)


@dataclass
class AiPacket:
    seq: int
    cmd: int
    payload: bytes


def parse_ai_packets(data: bytes) -> list[AiPacket]:
    """Pull every well-formed packet (good CRC) out of a datagram."""
    out, i = [], 0
    while i + 10 <= len(data):
        if data[i] != 0xAA or data[i + 1] != 0xA5:
            i += 1
            continue
        n = data[i + 2] | data[i + 3] << 8
        end = i + 7 + n
        if end + 3 > len(data):
            break
        crc = data[end] | data[end + 1] << 8
        if crc == crc16_xmodem(data[i:end]) and data[end + 2] == 0xCD:
            out.append(AiPacket(data[i + 4] | data[i + 5] << 8, data[i + 6], bytes(data[i + 7:end])))
            i = end + 3
        else:
            i += 1
    return out


def fc_attitude(payload: bytes) -> tuple[int, int, int, int]:
    """The four signed 16-bit values of an AI_CMD_FC_ATTITUDE packet."""
    import struct
    return struct.unpack("<4h", payload[:8])
