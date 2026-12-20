# Setup guide: C12 → Jetson → your Mac or PC

This guide is for the setup where the **Skydroid C12 is wired to a Jetson Orin Nano**
(or any Linux computer with Wi-Fi), and you want to watch and control the camera from a
**Mac or Windows** computer over Wi-Fi.

```mermaid
flowchart LR
    C12["Skydroid C12<br/>192.168.144.108"] -- "Ethernet<br/>(JST-GH 4-pin → RJ45)" --> J["Jetson Orin Nano<br/>Ethernet: 192.168.144.20<br/>Wi-Fi hotspot: 10.42.0.1"]
    J -- "Wi-Fi hotspot<br/>SkydroidLink" --> M["Mac / Windows PC<br/>10.42.0.x<br/>C12 Viewer"]
```

The camera and your computer are on **two different networks**: the camera is on
`192.168.144.x` (behind the Jetson's Ethernet port), your computer is on the Jetson's hotspot
`10.42.0.x`. The Jetson passes traffic between them, and your computer needs one
**route** telling it "to reach 192.168.144.x, go through the Jetson". That's all the setup is:

| Where | What | How often |
|---|---|---|
| Cable | C12 Ethernet → Jetson Ethernet port | once |
| Jetson | address on the camera network | once |
| Jetson | hotspot + forwarding service (`jetson/install-c12-link.sh`) | once |
| Computer | install C12 Viewer | once |
| Computer | join SkydroidLink, run **Connect C12** | every time (the route is lost on restart) |

---

## 1. Connect the camera to the Jetson

The C12's Ethernet comes out on a small **4-pin JST-GH** connector. The Jetson has a normal
**RJ45** Ethernet port. You need a JST-GH 4-pin → RJ45 cable:

- **Easiest:** buy a ready-made "JST-GH 4 pin to RJ45" / "GH1.25 4pin Ethernet to RJ45"
  adapter, and check its pin order matches the C12 pinout in the camera manual.
- **DIY:** cut an ordinary Ethernet patch cable, keep the RJ45 plug, and solder 4 of its
  wires to the JST-GH wires. 100 Mbit Ethernet uses only 4 wires:

  | C12 pin (see the C12 manual for which is which) | RJ45 pin | Patch-cable wire (T568B) |
  |---|---|---|
  | TX+ | 1 | white-orange |
  | TX− | 2 | orange |
  | RX+ | 3 | white-green |
  | RX− | 6 | green |

  Each `+`/`−` pair must stay on **one twisted pair** (orange pair, green pair). Swapping
  TX and RX is usually fine (the Jetson auto-detects it); splitting a pair is not. Keep the
  untwisted part short, insulate each joint with heat-shrink, and check with a multimeter
  that no two wires touch.

Power the C12 as described in its manual – the Ethernet cable does not power it.

<!-- 📷 IMAGE 1 – the cable. Save as docs/images/01-cable.jpg and replace this comment with:
![JST-GH 4-pin to RJ45 cable](images/01-cable.jpg)
Photo: the finished adapter cable, JST-GH end and RJ45 end both visible (and, if DIY, the
soldered joints before heat-shrink, with the wire colours readable). -->

<!-- 📷 IMAGE 2 – the setup. Save as docs/images/02-setup.jpg and replace this comment with:
![C12 connected to the Jetson](images/02-setup.jpg)
Photo: the C12 plugged into the Jetson's Ethernet port, with power connected. -->

---

## 2. Set up the Jetson (once)

Do this with a monitor and keyboard on the Jetson (or over SSH). Afterwards the Jetson
needs no monitor: it sets everything up by itself at every power-up.

### 2a. Give the Jetson an address on the camera network

Find the Ethernet interface name:

```bash
nmcli device status
```

Look for the line with type `ethernet` – on the Orin Nano dev kit it's usually something
like `enP8p1s0` (older boards: `eth0`). Then (replace `enP8p1s0` with your name):

```bash
sudo nmcli connection add type ethernet ifname enP8p1s0 con-name C12-camera \
     ipv4.method manual ipv4.addresses 192.168.144.20/24 ipv6.method ignore
sudo nmcli connection up C12-camera
ping -c 3 192.168.144.108
```

`ping` must get replies. If it doesn't: check the cable, the camera's power, and that
the camera really is at `192.168.144.108` (its default).

> Never use `.108` for the Jetson or for your computer – that's the camera's address.

### 2b. Install the hotspot + forwarding service

Copy this repository's `jetson/install-c12-link.sh` to the Jetson and run it, choosing your
own Wi-Fi password (at least 8 characters):

```bash
sudo HOTSPOT_PASS='choose-a-password' bash install-c12-link.sh
```

It:
1. creates the Wi-Fi hotspot **SkydroidLink** on the Jetson's Wi-Fi card and makes it
   start at every boot,
2. installs a service (`c12-link`) that at every boot waits for the camera, then turns on
   IP forwarding and NAT from the hotspot (`10.42.0.0/24`) to the camera network
   (`192.168.144.0/24`), and re-checks every 10 seconds.

If your Wi-Fi interface isn't `wlP1p1s0` (the Orin Nano dev kit's), the script says so and
lists the devices; run it again with `WIFI_IF=<name>` before `bash`.

Check it worked:

```bash
journalctl -u c12-link -n 20
```

You should see `camera is on: enP8p1s0` (your Ethernet name).

<!-- 📷 IMAGE 3 – installer output. Save as docs/images/03-jetson-install.png and replace this comment with:
![Installer output on the Jetson](images/03-jetson-install.png)
Screenshot: the terminal after running install-c12-link.sh, showing "== Done" and the
"camera is on: …" line. -->

### 2c. Test without a monitor

Unplug the monitor, power the Jetson and camera off and on, wait about a minute: the
**SkydroidLink** Wi-Fi should appear on your phone/computer.

---

## 3. Install C12 Viewer on your computer (once)

Download from the repository's **Releases** page, or run from source – see the
[README](../README.md#download).

- **Mac:** unzip, then right-click **C12 Viewer.app → Open → Open** the first time
  (macOS 15+: System Settings → Privacy & Security → **Open Anyway**).
- **Windows:** unzip, double-click **C12 Viewer.exe**; on "Windows protected your PC" click
  **More info → Run anyway**.

---

## 4. Connect (every time)

### Mac

1. Join the Wi-Fi **SkydroidLink**.

   Leave the Wi-Fi's IP settings on **Using DHCP** (System Settings → Wi-Fi → Details →
   TCP/IP). The Mac must get a `10.42.0.x` address from the Jetson – do **not** type a
   static `192.168.144.x` address here.
2. Double-click **Connect C12.command** (next to the app, or in `mac/`). It:
   - checks the Mac is on SkydroidLink,
   - adds the route `192.168.144.0/24 → 10.42.0.1` (asks for your Mac password),
   - pings the camera and checks its video ports,
   - opens C12 Viewer.

   If macOS says it can't be opened: right-click → Open, or in Terminal run
   `bash "path/to/Connect C12.command"`.
3. When macOS asks whether C12 Viewer may find devices on your **local network**, click
   **Allow**.

<!-- 📷 IMAGE 4 – Mac Connect output. Save as docs/images/04-mac-connect.png and replace this comment with:
![Connect C12 on the Mac](images/04-mac-connect.png)
Screenshot: the Terminal window of Connect C12.command showing the 10.42.0.x address and
"ping 192.168.144.108: OK" / "video port 554: open". -->

<!-- 📷 IMAGE 5 – macOS local network prompt. Save as docs/images/05-mac-local-network.png and replace this comment with:
![Allow local network access](images/05-mac-local-network.png)
Screenshot: the "C12 Viewer would like to find and connect to devices on your local
network" dialog. -->

**By hand** (same thing, if you prefer):

```bash
sudo route -n add -net 192.168.144.0/24 10.42.0.1
ping 192.168.144.108
```

### Windows

1. Join the Wi-Fi **SkydroidLink**. Keep its IP assignment on **Automatic (DHCP)**
   (Settings → Network & internet → Wi-Fi → SkydroidLink properties).
2. Double-click **Connect C12.bat** (next to `C12 Viewer.exe`, or in `windows\`) and click
   **Yes** when Windows asks for administrator rights. It:
   - checks the PC is on SkydroidLink,
   - adds the route `192.168.144.0/24 → 10.42.0.1`,
   - adds Windows Firewall rules so C12 Viewer can receive the camera's video and replies
     (Windows usually treats the hotspot as a *Public* network and blocks them otherwise),
   - pings the camera and checks its video ports,
   - opens C12 Viewer.
3. If Windows Firewall still asks about C12 Viewer / Python, tick **both Private and
   Public** and click **Allow**.

<!-- 📷 IMAGE 6 – Windows Connect output. Save as docs/images/06-windows-connect.png and replace this comment with:
![Connect C12 on Windows](images/06-windows-connect.png)
Screenshot: the PowerShell window of Connect C12.bat showing the 10.42.0.x address,
"Firewall: allowed …" and "ping 192.168.144.108 : OK". -->

<!-- 📷 IMAGE 7 – Windows Firewall prompt. Save as docs/images/07-windows-firewall.png and replace this comment with:
![Allow C12 Viewer through Windows Firewall](images/07-windows-firewall.png)
Screenshot: the Windows Security alert with both Private and Public ticked. -->

**By hand** (in an administrator Command Prompt):

```bat
route add 192.168.144.0 mask 255.255.255.0 10.42.0.1
ping 192.168.144.108
```

### What you should see

The status bar says **Camera control: connected (192.168.144.108:5000)**, the visible video
fills the window and the thermal video is in the corner. Drag on the video to move the
gimbal.

<!-- 📷 IMAGE 8 – the app working. Save as docs/images/08-app.png and replace this comment with:
![C12 Viewer showing live video](images/08-app.png)
Screenshot: C12 Viewer with live visible + thermal video and "Camera control: connected". -->

---

## 5. Troubleshooting

Work top to bottom – each step needs the one before it.

| Symptom | Cause | Fix |
|---|---|---|
| No **SkydroidLink** Wi-Fi | Hotspot didn't start | On the Jetson: `journalctl -u c12-link -n 20` and `nmcli device status`. Wrong Wi-Fi interface → re-run the installer with `WIFI_IF=…`. |
| Connect C12 says *not on SkydroidLink (expected 10.42.0.x)* | Computer is on another network, or has a static IP | Join SkydroidLink; set its IP settings back to DHCP / Automatic. |
| Connect C12 says the computer has the **camera's address** | A static `192.168.144.108` was typed into the computer's network settings | Set it back to DHCP / Automatic. |
| `ping 192.168.144.108` fails, but the Jetson can ping it | Route or forwarding missing | Run Connect C12 again (the route is lost after a restart / sleep). On the Jetson: `journalctl -u c12-link` should show `camera is on: …`. |
| The Jetson can't ping the camera either | Cable / camera / Jetson address | Check the cable and camera power; check step 2a (`ip -br addr` on the Jetson must show `192.168.144.20`). |
| *Camera control: connected* but **no video** | The video (RTP over UDP) is blocked on the way back | In C12 Viewer ⚙ **Settings**, set RTSP transport to **TCP**. On Windows, re-run Connect C12.bat (firewall rules). On Mac, allow Local Network for C12 Viewer (System Settings → Privacy & Security → Local Network). |
| Video works, *Camera control: no reply* | UDP port 5000 is used by another program (e.g. a second copy of C12 Viewer) | Close the other program and reopen C12 Viewer. |
| Worked yesterday, not today | The route is not permanent | Run Connect C12 again. |

Still stuck? Run **Find Stream** (`mac/Find Stream.command` or `windows\Find Stream.bat`,
source install only) while on SkydroidLink: it writes `stream_probe.txt` describing what it
can reach. It contains your network addresses – check it before sharing it.

---

## 6. Jetson: turning the hotspot off / on

The service turns the hotspot back on within 10 seconds, so stop the service too.

```bash
# off until the next reboot
sudo systemctl stop c12-link
sudo nmcli connection down SkydroidLink

# off permanently
sudo systemctl disable --now c12-link
sudo nmcli connection modify SkydroidLink connection.autoconnect no
sudo nmcli connection down SkydroidLink

# back on
sudo nmcli connection modify SkydroidLink connection.autoconnect yes
sudo systemctl enable --now c12-link

# change the Wi-Fi password
sudo nmcli connection modify SkydroidLink wifi-sec.psk 'new-password'
sudo nmcli connection up SkydroidLink

# uninstall the service
sudo systemctl disable --now c12-link
sudo rm /etc/systemd/system/c12-link.service /usr/local/sbin/c12-link.sh
```

While the hotspot is on, the Jetson's Wi-Fi can't also join another Wi-Fi network; use an
Ethernet cable (or turn the hotspot off) when the Jetson needs internet.
