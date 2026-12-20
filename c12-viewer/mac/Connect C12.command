#!/bin/zsh
# Connect C12 (macOS). Run while the Mac is on the SkydroidLink Wi-Fi.
# Adds the route to the camera network (192.168.144.x) through the Jetson (10.42.0.1),
# checks the camera answers, then opens C12 Viewer.
# Works from the repo's mac/ folder and from the downloaded release folder.
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ -d "$HERE/C12 Viewer.app" ]; then ROOT="$HERE"; else ROOT="$(dirname "$HERE")"; fi
cd "$ROOT"

IP=$(ipconfig getifaddr en0)
echo "Mac Wi-Fi address: $IP"
case "$IP" in
  10.42.0.*) ;;
  192.168.144.108) echo "!! The Mac has the CAMERA's address. Set Wi-Fi → Details → TCP/IP back to 'Using DHCP' and run this again."; read; exit 1;;
  *) echo "!! Not on the SkydroidLink Wi-Fi (expected 10.42.0.x). Join it and run this again."; read; exit 1;;
esac
echo "Adding route to the camera network (asks for your Mac password)…"
sudo route -n delete -net 192.168.144.0/24 >/dev/null 2>&1
sudo route -n add -net 192.168.144.0/24 10.42.0.1

echo; echo "Testing the camera…"
if [ -x .venv/bin/python ]; then
  .venv/bin/python tools/find_stream.py | grep -vE 'incomplete'
  echo "Report saved to stream_probe.txt."
else
  ping -c 2 -t 4 192.168.144.108 >/dev/null && echo "  ping 192.168.144.108: OK" \
    || echo "  ping 192.168.144.108: no answer (is the Jetson's c12-link service running and the camera on?)"
  for p in 554 555; do nc -z -G 2 192.168.144.108 $p 2>/dev/null && echo "  video port $p: open" || echo "  video port $p: no answer"; done
fi

echo; echo "Opening C12 Viewer…"
if   [ -d "$ROOT/C12 Viewer.app" ];          then open "$ROOT/C12 Viewer.app"
elif [ -d "$HOME/Desktop/C12 Viewer.app" ];  then open "$HOME/Desktop/C12 Viewer.app"
else .venv/bin/python app.py & fi
