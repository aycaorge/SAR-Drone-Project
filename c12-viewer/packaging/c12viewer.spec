# PyInstaller build file for C12 Viewer (Windows .exe folder / macOS .app).
#   pip install pyinstaller pillow
#   pyinstaller --noconfirm packaging/c12viewer.spec
# Output: dist/C12 Viewer/ (Windows, Linux) or dist/C12 Viewer.app (macOS).
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "assets" / ("icon.ico" if sys.platform == "win32" else "icon.png"))
VERSION = "1.0.0"

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "assets"), "assets")],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="C12 Viewer",
    console=False,          # no console window
    icon=ICON,
)
coll = COLLECT(exe, a.binaries, a.datas, name="C12 Viewer")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="C12 Viewer.app",
        icon=ICON,
        bundle_identifier="io.github.c12viewer",
        version=VERSION,
        info_plist={
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSLocalNetworkUsageDescription":
                "C12 Viewer talks to the Skydroid C12 camera on your local network.",
        },
    )
