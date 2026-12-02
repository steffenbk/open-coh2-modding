"""coh2mod play: private server + BattleServer when not running, then the game with the mod. Same
steps as the 'Play *.bat' launchers in the game folder (2026-10-04)."""
import os
import subprocess
import time

APP_ID = "231430"
BS_ARGS = ["-region", "local", "-name", "Local", "-publicPort", "30101", "-relaybroadcastPort", "0",
           "-simulationPeriod", "25", "-bsPort", "30101", "-webSocketPort", "30102", "-outOfBandPort", "30103"]


def running(exe):
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"], capture_output=True, text=True).stdout
    except OSError:
        return False
    return exe.lower() in out.lower()


def wait_for_exit(exe, is_running=running, wait=time.sleep, say=None, seconds=10):
    """True when exe is not (or no longer) running. RelicCoH2.exe lingers a few seconds after the game
    window closes (user 2026-10-09), so poll once a second for up to `seconds` before giving up."""
    if not is_running(exe):
        return True
    if say:
        say(f"waiting for {exe} to finish closing (up to {seconds} s)...")
    for _ in range(seconds):
        wait(1)
        if not is_running(exe):
            return True
    return False


def steam_exe():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return winreg.QueryValueEx(k, "SteamExe")[0].replace("/", "\\")
    except OSError:
        return r"C:\Program Files (x86)\Steam\steam.exe"


def _start(argv, cwd, minimized):
    si, flags = None, getattr(subprocess, "DETACHED_PROCESS", 0)
    if minimized:                      # servers: own console window, minimized (bat: start /min)
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 7             # SW_SHOWMINNOACTIVE
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(argv, cwd=cwd, startupinfo=si, creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def game_only(game_dir, mod_id, run=None, steam=None):
    """Join a friend's match: the game only, no servers on this PC (launcher spec section 6)."""
    argv = [steam or steam_exe(), "-applaunch", APP_ID, "-usemod", mod_id, "-window"]
    (run or _start)(argv, game_dir, False)
    return argv


def play(game_dir, mod_id, server_dir, bs_dir, run=None, is_running=running, wait=time.sleep, steam=None):
    run = run or _start
    started = []
    if not is_running("server.exe"):
        argv = [os.path.join(server_dir, "server.exe")]
        run(argv, server_dir, True)
        started.append(argv)
    if not is_running("BattleServer.exe"):
        cert = os.path.join(server_dir, "resources", "certificates")
        argv = [os.path.join(bs_dir, "BattleServer.exe"), *BS_ARGS,
                "-sslCert", os.path.join(cert, "selfsigned_cert.pem"), "-sslKey", os.path.join(cert, "selfsigned_key.pem")]
        run(argv, bs_dir, True)
        started.append(argv)
    if started:
        wait(3)
    argv = [steam or steam_exe(), "-applaunch", APP_ID, "-usemod", mod_id, "-window"]
    run(argv, game_dir, False)
    started.append(argv)
    return started
