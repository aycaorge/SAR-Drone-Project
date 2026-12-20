"""Find where the C12 / Skydroid link serves its video.

Run this while the computer is on the SkydroidLink Wi-Fi:
    Mac:      .venv/bin/python tools/find_stream.py
    Windows:  .venv\\Scripts\\python tools\\find_stream.py
It writes stream_probe.txt next to this folder; nothing is sent anywhere else.
"""
import concurrent.futures as cf
import socket
import subprocess
import sys
import time
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "stream_probe.txt"
HOSTS = [108, 10, 11, 12, 20, 25, 66, 100, 101, 102, 1, 2, 3, 4, 5]
PORTS = [554, 555, 8554, 8555, 5554, 1554, 80, 8080, 8000, 8888, 5000, 9000]
PATHS = ["/stream=0", "/stream=1", "/stream=2", "/main", "/main.264", "/sub", "/live",
         "/video", "/", "/stream", "/h264", "/ch0", "/0", "/1"]

lines = []
WIN = sys.platform == "win32"


def log(s=""):
    print(s, flush=True)
    lines.append(s)


def tcp_open(ip, port, t=0.8):
    try:
        with socket.create_connection((ip, port), timeout=t):
            return "open"
    except ConnectionRefusedError:
        return "refused"
    except OSError:
        return None


def rtsp(ip, port, path, method="DESCRIBE"):
    url = f"rtsp://{ip}:{port}{path}"
    try:
        with socket.create_connection((ip, port), timeout=2) as s:
            s.settimeout(2)
            s.sendall(f"{method} {url} RTSP/1.0\r\nCSeq: 2\r\nAccept: application/sdp\r\n"
                      f"User-Agent: Lavf\r\n\r\n".encode())
            data = s.recv(4096).decode("latin1", "replace")
            return url, data
    except OSError as e:
        return url, f"ERR {type(e).__name__}"


def main():
    log(f"probe at {time.ctime()}")
    run = lambda *c: subprocess.run(c, capture_output=True, text=True)
    if WIN:
        log(run("ipconfig").stdout)
        log("routes:\n" + run("route", "print", "-4").stdout)
    else:
        log(run("ifconfig", "en0").stdout)
        log("route to camera:\n" + run("route", "-n", "get", "192.168.144.108").stdout)
    for target in ("10.42.0.1", "192.168.144.108"):
        r = run("ping", "-n", "2", "-w", "2000", target) if WIN else run("ping", "-c", "2", "-t", "4", target)
        log(f"ping {target}: " + (r.stdout.strip().splitlines() or ["?"])[-2 if r.stdout else 0] + " " + r.stderr.strip()[:200])
    # wake ARP for the whole subnet so we see every device on the link
    for i in range(1, 255):
        try:
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", (f"192.168.144.{i}", 9))
        except OSError:
            pass
    time.sleep(2)
    arp = subprocess.run(["arp", "-a"] if WIN else ["arp", "-an"], capture_output=True, text=True).stdout
    log("ARP:\n" + arp)
    hosts = set(f"192.168.144.{h}" for h in HOSTS) | {"10.42.0.1"}
    for ln in arp.splitlines():
        if "192.168.144." in ln and "incomplete" not in ln:
            if WIN:    # "  192.168.144.108   aa-bb-cc-dd-ee-ff   dynamic"
                ip = ln.split()[0]
                if ip.startswith("192.168.144.") and not ip.endswith(".255"):
                    hosts.add(ip)
            else:      # "? (192.168.144.108) at aa:bb:... on en0"
                hosts.add(ln.split("(")[1].split(")")[0])

    log("TCP ports:")
    open_ports = []
    with cf.ThreadPoolExecutor(64) as ex:
        futs = {ex.submit(tcp_open, h, p): (h, p) for h in sorted(hosts) for p in PORTS}
        for f in futs:
            h, p = futs[f]
            r = f.result()
            if r:
                log(f"  {h}:{p} {r}")
            if r == "open":
                open_ports.append((h, p))

    log("\nRTSP answers:")
    for h, p in open_ports:
        if p in (80, 8080, 8000, 8888, 9000, 5000):
            u, d = rtsp(h, p, "/", "OPTIONS")
            log(f"  {u} OPTIONS -> {d.splitlines()[0] if d else 'empty'}")
            if not d.startswith("RTSP"):
                continue
        for path in PATHS:
            u, d = rtsp(h, p, path)
            first = d.splitlines()[0] if d else "empty"
            log(f"  {u} -> {first}")
            if " 200" in first:
                log("    " + d.replace("\r\n", "\n    ")[:1200])
    OUT.write_text("\n".join(lines))
    log(f"\nSaved to {OUT}")


if __name__ == "__main__":
    main()
