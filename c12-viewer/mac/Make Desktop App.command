#!/bin/bash
# ---------------------------------------------------------------------------
#  Make Desktop App.command
#  Lives in the mac/ folder of C12 Viewer. Double-click it (or: bash "Make Desktop App.command").
#  It creates "C12 Viewer.app" on your Desktop (with an icon).
#  Run it again any time to rebuild the app (e.g. after moving the folder).
# ---------------------------------------------------------------------------
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
APP_NAME="C12 Viewer"
APP="$HOME/Desktop/$APP_NAME.app"

say()  { printf '%s\n' "$*"; }
pause(){ echo; read -n1 -r -p "Press any key to close this window..." _; echo; }
fail() { say ""; say "ERROR: $*"; pause; exit 1; }

say "== C12 Viewer: building Desktop app =="
say "App folder: $HERE"

# --- 1. The program (repo root = the folder above mac/) --------------------------
ENTRY="$HERE/app.py"; MODE="file"
[ -f "$ENTRY" ] || fail "app.py not found in $HERE. Keep this file in the mac/ folder of C12 Viewer."
say "Program:    $ENTRY"

# --- 2. Find (or create) the Python environment ---------------------------------
PY=""
for v in .venv venv env; do
  if [ -x "$HERE/$v/bin/python" ]; then PY="$HERE/$v/bin/python"; break; fi
done
if [ -z "$PY" ]; then
  say "No Python environment found - creating one in .venv (takes a minute)..."
  BASE=""
  for p in /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
           "$(command -v python3 2>/dev/null)"; do
    if [ -n "$p" ] && [ -x "$p" ]; then BASE="$p"; break; fi
  done
  [ -n "$BASE" ] || fail "Python 3 is not installed. Install it from python.org, then run this again."
  "$BASE" -m venv "$HERE/.venv" || fail "Could not create the Python environment."
  PY="$HERE/.venv/bin/python"
  "$PY" -m pip install --upgrade pip >/dev/null
  "$PY" -m pip install -r "$HERE/requirements.txt" || fail "Installing requirements failed."
fi
say "Python:     $PY"
if ! "$PY" -c "import PySide6, av" 2>/dev/null; then
  say "Installing missing packages (PySide6 / PyAV)..."
  "$PY" -m pip install -r "$HERE/requirements.txt" || fail "Installing requirements failed."
fi

# --- 3. Build the .app bundle ---------------------------------------------------
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" || fail "Can't write to the Desktop."
RES="$APP/Contents/Resources"

cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>               <string>C12 Viewer</string>
  <key>CFBundleDisplayName</key>        <string>C12 Viewer</string>
  <key>CFBundleIdentifier</key>         <string>local.c12viewer.app</string>
  <key>CFBundleVersion</key>            <string>1.0</string>
  <key>CFBundleShortVersionString</key> <string>1.0</string>
  <key>CFBundlePackageType</key>        <string>APPL</string>
  <key>CFBundleExecutable</key>         <string>C12Viewer</string>
  <key>CFBundleIconFile</key>           <string>AppIcon</string>
  <key>LSMinimumSystemVersion</key>     <string>11.0</string>
  <key>NSHighResolutionCapable</key>    <true/>
  <key>NSLocalNetworkUsageDescription</key>
  <string>C12 Viewer talks to the Skydroid C12 camera on your local network.</string>
</dict>
</plist>
PLIST

# Small bootstrap: gives the running window/Dock the app icon, then starts the program.
cat > "$RES/boot.py" <<'BOOT'
import os, sys, runpy
icon = os.environ.get("C12_ICON", "")
try:
    from PySide6 import QtWidgets, QtGui
    _orig_init = QtWidgets.QApplication.__init__
    def _init(self, *a, **k):
        _orig_init(self, *a, **k)
        try:
            if icon and os.path.exists(icon):
                self.setWindowIcon(QtGui.QIcon(icon))
        except Exception:
            pass
    QtWidgets.QApplication.__init__ = _init
except Exception:
    pass
target, mode = sys.argv[1], sys.argv[2]
if mode == "module":
    sys.argv = [target]
    runpy.run_module(target, run_name="__main__", alter_sys=True)
else:
    sys.argv = [target]
    sys.path.insert(0, os.path.dirname(target))
    runpy.run_path(target, run_name="__main__")
BOOT

# The app's executable. Paths are baked in at build time.
q() { printf '%q' "$1"; }
cat > "$APP/Contents/MacOS/C12Viewer" <<LAUNCH
#!/bin/bash
APP_DIR=$(q "$HERE")
PY=$(q "$PY")
ENTRY=$(q "$ENTRY")
MODE=$(q "$MODE")
RES="\$(cd "\$(dirname "\$0")/../Resources" && pwd)"
LOG="\$HOME/Library/Logs/C12 Viewer.log"
alert() { osascript -e "display alert \"C12 Viewer\" message \"\$1\" as critical" >/dev/null 2>&1; }
if [ ! -x "\$PY" ] || [ ! -d "\$APP_DIR" ]; then
  alert "The C12 Viewer folder was moved or deleted. Run 'Make Desktop App.command' from its new location to rebuild this app."
  exit 1
fi
cd "\$APP_DIR"
export C12_ICON="\$RES/icon.png"
export PATH="/opt/homebrew/bin:/usr/local/bin:\$PATH"
{ echo; echo "=== \$(date) ==="; } >> "\$LOG"
"\$PY" "\$RES/boot.py" "\$ENTRY" "\$MODE" >> "\$LOG" 2>&1
rc=\$?
if [ \$rc -ne 0 ]; then
  msg=\$(tail -n 6 "\$LOG" | tr '"\\\\' "'/")
  alert "C12 Viewer stopped with an error (code \$rc):

\$msg

Full log: ~/Library/Logs/C12 Viewer.log"
fi
exit \$rc
LAUNCH
chmod +x "$APP/Contents/MacOS/C12Viewer"

# --- 4. Icon (assets/icon.png from the repo) -----------------------------------------
if [ -f "$HERE/assets/icon.png" ]; then
  cp "$HERE/assets/icon.png" "$RES/icon.png"
  SET="$(mktemp -d)/AppIcon.iconset"; mkdir -p "$SET"
  for s in 16 32 128 256 512; do
    sips -z $s $s             "$RES/icon.png" --out "$SET/icon_${s}x${s}.png"    >/dev/null
    sips -z $((s*2)) $((s*2)) "$RES/icon.png" --out "$SET/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$SET" -o "$RES/AppIcon.icns" 2>/dev/null || say "(icon conversion skipped)"
fi

# --- 5. Register with Finder ------------------------------------------------------
xattr -cr "$APP" 2>/dev/null
touch "$APP"
LSREG=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
[ -x "$LSREG" ] && "$LSREG" -f "$APP" >/dev/null 2>&1

say ""
say "Done!  \"$APP_NAME\" is now on your Desktop."
say "Tip: drag it to the Dock to keep it there. Errors are logged to ~/Library/Logs/C12 Viewer.log"
say "Note: the app runs from $HERE - if you move that folder, run this again."
pause
