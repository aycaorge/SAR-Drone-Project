"""Checks C12 Viewer builds byte-identical frames to the Android SDK logic."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from c12 import protocol as P  # noqa: E402


def android_gen(cmd: str) -> str:
    """Port of TopCameraCore.genSendControlCmd + sendCmdData's CRLF, kept literal."""
    acc = 0
    for b in cmd.encode("utf-8"):
        acc = (acc + b) & 0xFFFF          # int-to-char
    return cmd + "%02X" % (acc & 0xFF) + "\r\n"   # int-to-byte -> byte2Hex


class FrameTests(unittest.TestCase):
    def test_literal_commands_match_android(self):
        cases = {
            P.read_image_effect(): "#TPUD2rIQE00",
            P.read_version(): "#TPUD2rVER00",
            P.take_picture(): "#TPUD2wCAP01",
            P.start_record(): "#TPUD2wREC01",
            P.stop_record(): "#TPUD2wREC00",
            P.zoom_in(): "#TPUD2wDZM0A",
            P.zoom_out(): "#TPUD2wDZM0B",
            P.gimbal_center(): "#TPUG2wPTZ05",
            P.gimbal_look_down(): "#TPUG2wPTZ02",
            P.gimbal_yaw_center(): "#TPUG6wGAY000063",
            P.set_palette("04"): "#TPUD2wIMG04",
        }
        for mine, android_body in cases.items():
            self.assertEqual(mine, android_gen(android_body))

    def test_image_effect_write_matches_android(self):
        e = P.ImageEffect(id=0, style=0, tone=0x12, brightness=0x80, saturation=200, contrast=255, sharpness=7)
        # setVideoEffectConfig: "#TPUDCwIQE" + id + style + int2Hex x5
        self.assertEqual(e.to_command(), android_gen("#TPUDCwIQE00" + "1280C8FF07"))

    def test_gimbal_speed_encoding(self):
        # controlYawPitch: value / 0.5, clamped to +-127, byte2Hex (two's complement)
        self.assertEqual(P.gimbal_speed(30, -30), android_gen("#TPUG4wGSM" + "3C" + "C4"))
        self.assertEqual(P.gimbal_speed(500, -500), android_gen("#TPUG4wGSM" + "7F" + "81"))
        self.assertEqual(P.gimbal_speed(0, 0), android_gen("#TPUG4wGSM0000"))

    def test_parse_reply_and_effect(self):
        body = "#TPDUCrIQE02208080C080"
        frame = body + P.checksum(body) + "\r\n"
        r = P.parse(frame)
        self.assertTrue(r.checksum_ok)
        self.assertEqual((r.src, r.dst, r.rw, r.cmd, r.data), ("D", "U", "r", "IQE", "02208080C080"))
        e = P.ImageEffect.from_data(r.data)
        self.assertEqual((e.id, e.style, e.tone, e.brightness, e.saturation, e.contrast, e.sharpness),
                         (0, 2, 0x20, 0x80, 0x80, 0xC0, 0x80))

    def test_ptz_menu_frames_match_android(self):
        # Literal strings from SkydroidGimbalControlCore (enum -> frame via its WhenMappings).
        cases = {
            P.gimbal_mode_hoisting(): "#TPUG2wPTZ0A",
            P.gimbal_mode_flip(): "#TPUG2wPTZ0B",
            P.gimbal_calibrate_horizontal(): "#TPUG2wPTZ0C",
            P.gimbal_calibrate_vertical(): "#TPUG2wPTZ0D",
            P.gimbal_fine_tune("X_ADD"): "#TPUG2wPTZ0E",
            P.gimbal_fine_tune("X_SUBTRACT"): "#TPUG2wPTZ0F",
            P.gimbal_fine_tune("Y_ADD"): "#TPUG2wPTZ10",
            P.gimbal_fine_tune("Y_SUBTRACT"): "#TPUG2wPTZ11",
            P.gimbal_fine_tune("Z_ADD"): "#TPUG2wPTZ12",
            P.gimbal_fine_tune("Z_SUBTRACT"): "#TPUG2wPTZ13",
            P.gimbal_fine_tune("CLEAR"): "#TPUG2wPTZ14",
            P.thermal_pot_lid_correction(): "#tpUD4wEXT0100",
        }
        for mine, android_body in cases.items():
            self.assertEqual(mine, android_gen(android_body))

    def test_ai_packet(self):
        # rcsdk.g.b.e(): AA A5 len seq cmd payload crc16 CD; crc table starts 0000 1021 (XMODEM)
        self.assertEqual(P.crc16_xmodem(b"123456789"), 0x31C3)
        pkt = P.ai_fc_attitude_enable(True, seq=5)
        self.assertEqual(pkt[:9], bytes([0xAA, 0xA5, 2, 0, 5, 0, 0x07, 3, 1]))
        self.assertEqual(pkt[-1], 0xCD)
        crc = P.crc16_xmodem(pkt[:9])
        self.assertEqual(pkt[9:11], bytes([crc & 0xFF, crc >> 8]))
        att = P.ai_packet(P.AI_CMD_FC_ATTITUDE, bytes.fromhex("0A00F6FF64009CFF"), seq=9)
        got = P.parse_ai_packets(b"junk" + pkt + att)
        self.assertEqual([(g.seq, g.cmd) for g in got], [(5, 0x07), (9, 0x22)])
        self.assertEqual(P.fc_attitude(got[1].payload), (10, -10, 100, -100))
        bad = bytearray(att); bad[8] ^= 1
        self.assertEqual(P.parse_ai_packets(bytes(bad)), [])

    def test_split_multiple_frames(self):
        a, b = P.read_version(), P.take_picture()
        self.assertEqual(P.split_frames(a + b), [a, b])


if __name__ == "__main__":
    unittest.main()
