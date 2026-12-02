# PyInstaller spec for coh2mod.exe; packaging/freeze.py runs it. SPECPATH = this folder.
# onedir, not onefile: onefile unpacks the whole bundle to %TEMP% on every engine call.
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

MODLOADER = os.path.dirname(SPECPATH)
ROOT = os.path.dirname(MODLOADER)                          # Coh2 modding\source
PATHS = [MODLOADER, os.path.join(MODLOADER, "tools"), os.path.join(ROOT, "relic_formats")]
sys.path[:0] = PATHS                                       # collect_submodules imports coh2mod

a = Analysis(
    [os.path.join(SPECPATH, "coh2mod_main.py")],
    pathex=PATHS,
    hiddenimports=[m for m in collect_submodules("coh2mod") if ".tests" not in m and ".examples" not in m],
    datas=[(os.path.join(ROOT, "relic_formats", "dictionaries", "RGD_DIC.TXT"), "dictionaries"),
           (os.path.join(MODLOADER, "coh2mod", "editor", "static"), os.path.join("coh2mod", "editor", "static")),
           (os.path.join(MODLOADER, "coh2mod", "launcher", "static"), os.path.join("coh2mod", "launcher", "static"))],
    excludes=["tkinter", "pytest", "coh2mod.tests"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="coh2mod", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="coh2mod", upx=False)
