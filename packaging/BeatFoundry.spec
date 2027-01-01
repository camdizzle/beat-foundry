# PyInstaller spec, shared by Windows, macOS and Linux.
#   pyinstaller packaging/BeatFoundry.spec --noconfirm
import os, sys
from PyInstaller.utils.hooks import collect_all, collect_submodules, collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
datas = [(os.path.join(ROOT, "assets", "icon.png"), "assets"),
         (os.path.join(ROOT, "beatfoundry", "kits"), os.path.join("beatfoundry", "kits"))]   # recorded drum samples
binaries, hidden = [], []
for pkg in ("librosa", "lazy_loader", "soundfile", "sounddevice", "soxr", "audioread", "pooch", "numba", "llvmlite", "imageio_ffmpeg", "rtmidi"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass
hidden += collect_submodules("scipy.signal") + collect_submodules("sklearn.utils") + [
    "scipy.special._cdflib", "sklearn.neighbors._partition_nodes", "scipy._lib.array_api_compat.numpy.fft"]

icon = os.path.join(ROOT, "assets", "icon.icns" if sys.platform == "darwin" else "icon.ico")
a = Analysis([os.path.join(ROOT, "main.py")], pathex=[ROOT], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "PyQt5", "PyQt6", "IPython", "pytest",
                                             "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick",
                                             "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtPdf"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BeatFoundry", console=False,
          icon=icon if os.path.exists(icon) else None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="BeatFoundry", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(coll, name="Beat Foundry.app", icon=icon, bundle_identifier="com.beatfoundry.app",
                 version="1.5.0",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "1.5.0",
                             "CFBundleDocumentTypes": [{"CFBundleTypeName": "Beat Foundry Project",
                                                        "CFBundleTypeExtensions": ["bfproj"],
                                                        "CFBundleTypeRole": "Editor"}]})
