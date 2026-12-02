"""coh2mod preview: build, then open WorldBuilder with the mod (the loader handles -usemod in WB)."""
import os
import subprocess

WB_EXE = "WorldBuilder_CoH_2.exe"


def wb_running():
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {WB_EXE}", "/NH"],
                             capture_output=True, text=True).stdout
    except OSError:
        return False
    return WB_EXE.lower() in out.lower()


def _start(argv, cwd):
    # Detached, no shared console: started as a plain console child, WB came up as "Debug Window"
    # only (2026-10-04); Start-Process gave the normal editor window.
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(argv, cwd=cwd, creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch(game_dir, mod_id, run=None):
    argv = [os.path.join(game_dir, WB_EXE), "-usemod", mod_id]
    (run or _start)(argv, game_dir)
    return argv
