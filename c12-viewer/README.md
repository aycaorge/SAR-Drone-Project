# C12 Viewer

A desktop viewer and controller for the **Skydroid C12** dual (visible + thermal) gimbal camera,
for **macOS and Windows**. It replaces the Skydroid "CameraFPV" Android app on a computer:
live video, gimbal control and the camera settings. Everything is open source and the
protocol notes are below.

![icon](assets/icon.png)

## Download

Go to **[Releases](../../releases)** and download:

| System | File | First launch |
|---|---|---|
| Windows 10 / 11 | `C12-Viewer-Windows.zip` | Unzip, open the folder, double-click **C12 Viewer.exe**. If SmartScreen says "Windows protected your PC", click **More info → Run anyway** (the app isn't code-signed). |
| macOS 11+ (Apple Silicon) | `C12-Viewer-macOS.zip` | Unzip, then **right-click C12 Viewer.app → Open → Open**. On macOS 15+: try opening once, then System Settings → Privacy & Security → **Open Anyway**. Allow **Local Network** access when asked. |

Both zips also contain **Connect C12** (see [Network](#network)).

Or run it from source (below).

## What it does

| Feature | How |
|---|---|
| Live visible video (big) + thermal (picture-in-picture) | RTSP, low-latency FFmpeg via PyAV |
| Swap visible / thermal | click the small video, the ⇄ button, or **Tab** |
| Move the gimbal | drag on the big video (virtual joystick), or arrow keys / **W A D** |
| Center gimbal / look down / yaw center | right-hand buttons, **C** / **V** |
| Digital zoom | ＋ / － buttons or **+** / **-** |
| Photo / video recording on the camera's SD card | 📷 / ● buttons, **P** / **R** |
| Snapshot to the computer | 🖼 button or **S** → `Pictures/C12 Viewer/` |
| Thermal palette | 🎨 menu |
| Image parameters (tone, brightness, saturation, contrast, sharpness, style) | ◐ button or **I** |
| Pan tilt control (enable drag / keyboard gimbal control) | ✥ menu |
| AI serial port diagnosis (checks the AI board hears the flight controller) | ✥ menu |
| PTZ calibration: horizontal, vertical, thermal pot-lid correction (password **999**, as in the Android app) | ✥ menu |
| Pan tilt fine adjustment (X / Y / Z trim, clear) | ✥ menu |
| Operating mode: hoisting / flip (camera may restart) | ✥ menu |
| Speed: uniform (10–30 °/s) or variable (10–60 °/s) | ✥ menu |
| Camera IP, stream URLs, RTSP UDP/TCP, axis inversion | ⚙ Settings |

## Network

> **Step-by-step guide (camera wired to a Jetson, watched from a Mac or PC over Wi-Fi):
> [docs/SETUP.md](docs/SETUP.md)**

The camera lives on **192.168.144.x** (camera **192.168.144.108**).

- Video: `rtsp://192.168.144.108:554/stream=1` (visible), `rtsp://192.168.144.108:555/stream=2` (thermal)
- Control: UDP, computer port 5000 ⇄ camera port 5000
- AI module (serial port diagnosis): UDP, computer port 1030 ⇄ camera port 1030

**Option A – direct:** plug the computer into the camera network and give it a static
address such as **192.168.144.50 / 255.255.255.0** (never .108 – that's the camera).

**Option B – through a Jetson Wi-Fi hotspot ("SkydroidLink"):** the camera is wired to a
Jetson, and the Jetson shares it over Wi-Fi.

```
C12 ──Ethernet──> Jetson ──SkydroidLink Wi-Fi (10.42.0.x)──> Mac / PC / tablet
```

1. On the Jetson, once: `sudo HOTSPOT_PASS='choose-a-password' bash jetson/install-c12-link.sh`.
   From then on the Jetson turns on the hotspot and forwards to the camera by itself at every
   power-up.
2. Join **SkydroidLink** on the computer, then run **Connect C12**
   (`Connect C12.command` on Mac, `Connect C12.bat` on Windows). It adds the route to
   192.168.144.x via the Jetson (asks for your password / admin rights), on Windows also
   lets the app through the firewall, tests the camera and opens C12 Viewer.
   The route lasts until the computer restarts.

Firewall / privacy prompts: on macOS allow **Local Network** access; on Windows allow the
app on **Private and Public** networks (Windows often treats the hotspot as Public).

## Run from source

Needs Python 3.9+ (3.12 recommended).

**macOS**

```bash
bash "mac/Make Desktop App.command"     # installs packages, puts "C12 Viewer.app" on the Desktop
```

or directly: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python app.py`

**Windows** – install Python from [python.org](https://www.python.org/downloads/)
(tick *Add python.exe to PATH*), then double-click:

| | |
|---|---|
| `windows\Install.bat` | creates `.venv`, installs packages, adds **C12 Viewer** to the Desktop and Start menu |
| `windows\C12 Viewer.bat` | starts the app |
| `windows\C12 Viewer (debug).bat` | starts it with a console, to see error messages |
| `windows\Connect C12.bat` | route + firewall + camera check (see Network) |
| `windows\Find Stream.bat` | scans the camera network, writes `stream_probe.txt` |

The source launchers run the code in this folder – if you move the folder, run the
installer again.

## Build the downloads

GitHub Actions (`.github/workflows/build.yml`) builds both zips on every push; they appear
under the run's **Artifacts**. Push a tag to publish a release:

```bash
git tag v1.0.0 && git push origin v1.0.0
```

Locally: `pip install pyinstaller pillow && pyinstaller --noconfirm packaging/c12viewer.spec`
(build on the system you're building for).

## Test without the camera

```bash
python tools/fake_camera.py        # listens on 127.0.0.1:5001
```

then in ⚙ Settings set the camera IP to `127.0.0.1` and the control port to `5001`. The fake
camera answers the control commands (image parameters, recording state, etc.); there's no
fake video. Add `--ai-port 1030` to also fake the AI module, so the serial port diagnosis passes.

`python tests/test_protocol.py` checks the frames are byte-identical to the Android app's.

## Protocol notes

Text frames `#TP` + src `U` + dst (`D` camera, `G` gimbal, `M` lens) + 1-hex-digit
data length + `r`/`w` + 3-letter command + data + checksum (sum of bytes & 0xFF, 2 hex)
+ CRLF. See `c12/protocol.py` for the full list.

The AI module uses a binary protocol on UDP 1030: `AA A5` + length (u16 LE) + seq (u16 LE)
+ cmd + payload + CRC-16/XMODEM (LE) + `CD`. See the end of `c12/protocol.py`.

Not ported: AI target tracking / AI follow, temperature calibration, firmware upgrade, IP change.

## Repository layout

```
app.py              the app (shared by macOS and Windows)
c12/                protocol, camera link, video, AI module
tools/              fake camera, stream finder
tests/              protocol tests
assets/             icon
mac/                macOS launchers / installer
windows/            Windows launchers / installer
jetson/             one-time Jetson setup (hotspot + forwarding at boot)
docs/               setup guide
packaging/          PyInstaller build file
```

Not affiliated with Skydroid.
