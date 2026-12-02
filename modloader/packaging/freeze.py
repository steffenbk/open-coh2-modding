"""Freeze the engine:  python packaging\\freeze.py  ->  build\\pyinstaller\\dist\\coh2mod\\coh2mod.exe
(onedir, see coh2mod.spec). make_zip.py calls main()."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODLOADER = os.path.dirname(HERE)
ROOT = os.path.dirname(MODLOADER)
WORK = os.path.join(MODLOADER, "build", "pyinstaller")
EXE = os.path.join(WORK, "dist", "coh2mod", "coh2mod.exe")


def main():
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(
        [MODLOADER, os.path.join(MODLOADER, "tools"), os.path.join(ROOT, "relic_formats")]))
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", os.path.join(WORK, "dist"), "--workpath", os.path.join(WORK, "work"),
                    os.path.join(HERE, "coh2mod.spec")], check=True, cwd=MODLOADER, env=env)
    if not os.path.isfile(EXE):
        raise SystemExit(f"PyInstaller finished but {EXE} is missing")
    print(EXE)
    return EXE


if __name__ == "__main__":
    main()
