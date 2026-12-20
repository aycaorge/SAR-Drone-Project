#!/bin/bash
# ---------------------------------------------------------------------------
#  install-c12-link.sh  -  run ONCE on the Jetson:
#
#      sudo HOTSPOT_PASS='choose-a-password' bash install-c12-link.sh
#
#  Optional settings (put them before "bash", like HOTSPOT_PASS):
#      HOTSPOT_PASS   Wi-Fi password, at least 8 characters (default: skydroid123).
#                     When given, it is also applied to an existing hotspot.
#      WIFI_IF        Wi-Fi interface (default: wlP1p1s0, Jetson Orin Nano dev kit).
#                     List them with:  nmcli device status
#      HOTSPOT_CON    Wi-Fi name / connection name (default: SkydroidLink)
#
#  Makes the Jetson do this automatically on every power-up:
#    1. turn on the SkydroidLink Wi-Fi hotspot
#    2. find the interface the C12 camera (192.168.144.108) is on
#    3. enable forwarding + NAT so hotspot clients (Mac/tablet) reach the camera
#  and keeps checking every 10 s, re-applying anything that goes missing.
#
#  Uninstall:  sudo systemctl disable --now c12-link
#              sudo rm /etc/systemd/system/c12-link.service /usr/local/sbin/c12-link.sh
# ---------------------------------------------------------------------------
set -e
[ "$(id -u)" = 0 ] || { echo "Run with sudo:  sudo bash $0"; exit 1; }

WIFI_IF=${WIFI_IF:-wlP1p1s0}
HOTSPOT_CON=${HOTSPOT_CON:-SkydroidLink}
PASS_GIVEN=${HOTSPOT_PASS+yes}
HOTSPOT_PASS=${HOTSPOT_PASS:-skydroid123}
[ ${#HOTSPOT_PASS} -ge 8 ] || { echo "HOTSPOT_PASS must be at least 8 characters"; exit 1; }
nmcli device status | grep -q "^$WIFI_IF " || {
  echo "Wi-Fi interface '$WIFI_IF' not found. Available devices:"; nmcli device status
  echo "Run again with WIFI_IF=<name>, e.g.: sudo WIFI_IF=wlan0 bash $0"; exit 1; }

echo "== Installing C12 link service =="

# --- 1. Hotspot connection: create if missing, make it start on boot ---------
has_con() { nmcli -t -f NAME connection show | grep -qx "$1"; }
if ! has_con "$HOTSPOT_CON"; then
  # Older nmcli ignores con-name and saves the hotspot as "Hotspot" (or similar).
  CUR=$(nmcli -t -f GENERAL.CONNECTION device show "$WIFI_IF" 2>/dev/null | cut -d: -f2-)
  if [ -z "$CUR" ] || [ "$CUR" = "--" ] || ! nmcli -t -f 802-11-wireless.mode connection show "$CUR" 2>/dev/null | grep -q ':ap$'; then
    echo "Creating hotspot $HOTSPOT_CON ..."
    nmcli device wifi hotspot ifname "$WIFI_IF" con-name "$HOTSPOT_CON" \
          ssid "$HOTSPOT_CON" password "$HOTSPOT_PASS" || true
    sleep 2
    CUR=$(nmcli -t -f GENERAL.CONNECTION device show "$WIFI_IF" 2>/dev/null | cut -d: -f2-)
  fi
  if ! has_con "$HOTSPOT_CON"; then
    [ -n "$CUR" ] && [ "$CUR" != "--" ] || { echo "ERROR: hotspot did not start on $WIFI_IF"; exit 1; }
    echo "Renaming hotspot connection '$CUR' -> '$HOTSPOT_CON'"
    nmcli connection modify "$CUR" connection.id "$HOTSPOT_CON"
  fi
fi
nmcli connection modify "$HOTSPOT_CON" \
      connection.autoconnect yes \
      connection.autoconnect-priority 100 \
      802-11-wireless.powersave 2
if [ "$PASS_GIVEN" = yes ]; then
  nmcli connection modify "$HOTSPOT_CON" wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$HOTSPOT_PASS"
  echo "Hotspot password set."
fi
echo "Hotspot set to start automatically."

# --- 2. The watcher script ----------------------------------------------------
cat > /usr/local/sbin/c12-link.sh <<'SCRIPT'
#!/bin/bash
# Keeps the SkydroidLink hotspot up and forwards hotspot clients to the C12 camera.
# Test one pass by hand:  sudo C12_ONCE=1 /usr/local/sbin/c12-link.sh
WIFI_IF=wlP1p1s0
HOTSPOT_CON=SkydroidLink
HOT_NET=10.42.0.0/24
CAM_NET=192.168.144.0/24
CAM_IP=192.168.144.108

log() { echo "c12-link: $*"; }          # goes to: journalctl -u c12-link
ensure() {                              # add an iptables rule only if it's not there
  local table=$1; shift; local chain=$1; shift; local how=$1; shift
  iptables -t "$table" -C "$chain" "$@" 2>/dev/null || iptables -t "$table" "$how" "$chain" "$@"
}

LAST_IF=""; WAITED=0
while true; do
  # 1. hotspot on
  if ! nmcli -t -f NAME connection show --active | grep -qx "$HOTSPOT_CON"; then
    log "hotspot not active - starting it"
    nmcli connection up "$HOTSPOT_CON" ifname "$WIFI_IF" >/dev/null 2>&1 \
      && log "hotspot started" || log "hotspot start failed - will retry"
  fi

  # 2. camera interface (same method as by hand), never the hotspot itself
  CAM_IF=$(ip route get "$CAM_IP" 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="dev") {print $(i+1); exit}}')
  if [ -z "$CAM_IF" ] || [ "$CAM_IF" = "$WIFI_IF" ] || [ "$CAM_IF" = "lo" ]; then
    [ $((WAITED % 6)) -eq 0 ] && log "camera network not up yet - waiting"
    WAITED=$((WAITED+1))
  else
    if [ "$CAM_IF" != "$LAST_IF" ]; then
      log "camera is on: $CAM_IF"
      if [ -n "$LAST_IF" ]; then          # interface changed: drop the old NAT rule
        iptables -t nat -D POSTROUTING -s $HOT_NET -d $CAM_NET -o "$LAST_IF" -j MASQUERADE 2>/dev/null
      fi
      LAST_IF=$CAM_IF
    fi
    # 3. forwarding + NAT (your manual commands, applied only if missing)
    [ "$(cat /proc/sys/net/ipv4/ip_forward)" = 1 ] || sysctl -qw net.ipv4.ip_forward=1
    ensure nat    POSTROUTING -A -s $HOT_NET -d $CAM_NET -o "$CAM_IF" -j MASQUERADE
    ensure filter FORWARD     -I -s $HOT_NET -d $CAM_NET -j ACCEPT
    ensure filter FORWARD     -I -d $HOT_NET -m state --state RELATED,ESTABLISHED -j ACCEPT
  fi

  [ "${C12_ONCE:-0}" = 1 ] && break
  sleep 10
done
SCRIPT
sed -i -e "s/^WIFI_IF=.*/WIFI_IF=$WIFI_IF/" -e "s/^HOTSPOT_CON=.*/HOTSPOT_CON=$HOTSPOT_CON/" /usr/local/sbin/c12-link.sh
chmod 755 /usr/local/sbin/c12-link.sh

# --- 3. systemd service --------------------------------------------------------
cat > /etc/systemd/system/c12-link.service <<'UNIT'
[Unit]
Description=SkydroidLink hotspot + C12 camera forwarding
Wants=NetworkManager.service
After=NetworkManager.service

[Service]
Type=simple
ExecStart=/usr/local/sbin/c12-link.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable c12-link.service >/dev/null 2>&1
systemctl restart c12-link.service
sleep 3

echo
echo "== Done. Current status: =="
journalctl -u c12-link -n 5 --no-pager -o cat || true
echo
echo "The Jetson will now set everything up by itself on every power-up."
echo "Check any time with:  journalctl -u c12-link -n 20"
