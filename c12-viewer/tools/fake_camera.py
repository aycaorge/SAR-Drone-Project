"""A stand-in C12 for testing C12 Viewer without hardware.

Listens on UDP and answers the commands the app sends, the way the real
camera does (source/destination swapped, same command, checksum, CRLF).

    python tools/fake_camera.py --port 5000

Then point the app at 127.0.0.1 in Settings.
"""
import argparse
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from c12 import protocol as P  # noqa: E402


def reply(src, rw, cmd, data):
    body = f"#TP{src}U{len(data):X}{rw}{cmd}{data}"
    return body + P.checksum(body) + "\r\n"


def ai_module(port: int, quiet: bool):
    """Stand-in AI board: once attitude push is enabled, answer with an attitude packet."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", port))
    print(f"fake AI module listening on 127.0.0.1:{port}", flush=True)
    seq = 0
    while True:
        data, addr = s.recvfrom(4096)
        for pkt in P.parse_ai_packets(data):
            if not quiet:
                print(f"<- AI cmd=0x{pkt.cmd:02X} payload={pkt.payload.hex()}", flush=True)
            if pkt.cmd == P.AI_CMD_FC_ATTITUDE_ENABLE and pkt.payload[-1:] == b"\x01":
                seq += 1
                s.sendto(P.ai_packet(P.AI_CMD_FC_ATTITUDE, bytes.fromhex("0A00F6FF64009CFF"), seq), addr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5001,
                    help="UDP port to listen on (not 5000: the app itself uses that locally)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--ai-port", type=int, default=0,
                    help="also fake the AI module on this UDP port (the real one is 1030)")
    a = ap.parse_args()
    if a.ai_port:
        threading.Thread(target=ai_module, args=(a.ai_port, a.quiet), daemon=True).start()

    state = {"IQE": "02208080C080", "IMG": "01", "REC": "00", "VER": "C12V1.0", "DZM": "01"}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", a.port))
    print(f"fake C12 listening on 127.0.0.1:{a.port}", flush=True)
    while True:
        data, addr = s.recvfrom(4096)
        for f in P.split_frames(data.decode("ascii", "replace")):
            r = P.parse(f)
            if not r or r.src != "U":   # only answer requests, never replies
                continue
            # Requests are "#TPU<dst>..." so parse() puts U in src, dst in dst.
            ok = r.checksum_ok and f.endswith("\r\n")
            if not a.quiet:
                print(f"<- {f.strip()}  checksum={'ok' if r.checksum_ok else 'BAD'} crlf={f.endswith(chr(13)+chr(10))}", flush=True)
            if not ok:
                continue
            if r.rw == "w" and r.cmd in state and r.cmd != "VER":
                if r.cmd == "DZM":
                    z = int(state["DZM"], 16)
                    z = min(z + 1, 30) if r.data == "0A" else max(z - 1, 1) if r.data == "0B" else z
                    state["DZM"] = "%02X" % z
                else:
                    state[r.cmd] = r.data
            out = reply(r.dst, r.rw, r.cmd, state.get(r.cmd, r.data))
            s.sendto(out.encode("ascii"), addr)
            if not a.quiet:
                print(f"-> {out.strip()}", flush=True)


if __name__ == "__main__":
    main()
