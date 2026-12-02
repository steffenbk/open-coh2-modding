"""Host (spec section 6): config.toml [Games.coh2] Hosts = ['127.0.0.2', <chosen IP>], modloader.ini server
127.0.0.2, start server + BattleServer + game. Never touches the firewall (the page shows the command); never kills
server.exe unless the player pressed Restart server. Exact network settings: spec section 10 (gate G0)."""
import datetime
import json
import os
import re
import shutil
import subprocess

from .. import play
from ..errors import RecipeError
from . import gamefind, loaderini

# -Profile Any: a VPN adapter (Radmin) is often a Public network. -RemoteAddress LocalSubnet: still only PCs on the
# same LAN / VPN subnet reach the ports, not a cafe Wi-Fi.
FIREWALL = ('New-NetFirewallRule -DisplayName "CoH2 mod server TCP" -Direction Inbound -Protocol TCP '
            '-LocalPort 443,31979,30101-30103 -RemoteAddress LocalSubnet -Action Allow -Profile Any\r\n'
            'New-NetFirewallRule -DisplayName "CoH2 mod server UDP" -Direction Inbound -Protocol UDP '
            '-LocalPort 30101-30103 -RemoteAddress LocalSubnet -Action Allow -Profile Any')
# Stop only the server.exe at this path (the path comes in through an environment variable: no quoting). Another
# program's server.exe is never touched.
_KILL = ("Get-Process -Name server -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $env:COH2_SERVER_EXE } "
         "| Stop-Process -Force -PassThru | Wait-Process -Timeout 10 -ErrorAction SilentlyContinue")
_SECTION = re.compile(rb"^\s*\[\[?([^\]]+)\]\]?")
_HOSTS = re.compile(rb"^(\s*Hosts\s*=\s*)\[[^\]\r\n]*\]")
_IPS = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "Get-NetIPAddress -AddressFamily IPv4 | Select-Object IPAddress,InterfaceAlias | ConvertTo-Json")


def _ps(argv):
    return subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=30).stdout


def ips(run=None):
    """This PC's IPv4 addresses with adapter names (no loopback, no 169.254 self-assigned)."""
    try:
        out = (run or _ps)(["powershell", "-NoProfile", "-Command", _IPS])
        rows = json.loads(out) if out and out.strip() else []
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        raise RecipeError(f"could not list this PC's IP addresses ({e.__class__.__name__})") from None
    rows = rows if isinstance(rows, list) else [rows]
    return [{"ip": r["IPAddress"], "adapter": r["InterfaceAlias"]} for r in rows
            if not r["IPAddress"].startswith(("127.", "169.254."))]


def set_hosts(data, ip):
    """config.toml bytes with [Games.coh2] Hosts = ['127.0.0.2', '<ip>']; every other byte kept."""
    lines, section, done = data.splitlines(keepends=True), None, False
    for i, line in enumerate(lines):
        m = _SECTION.match(line)
        if m:
            section = m.group(1).strip()
        elif section == b"Games.coh2" and not done and _HOSTS.match(line):
            lines[i] = _HOSTS.sub(lambda mm: mm.group(1) + b"['127.0.0.2', '" + ip.encode() + b"']", line, count=1)
            done = True
    if not done:
        raise ValueError("config.toml has no [Games.coh2] Hosts line")
    return b"".join(lines)


def _toml(server_dir):
    return os.path.join(server_dir, "resources", "config", "config.toml")


def apply_config(server_dir, ip, now=None):
    """Write the Hosts line. The first change ever backs config.toml up (config.toml.bak-<time>); later ones don't."""
    path = _toml(server_dir)
    with open(path, "rb") as f:
        old = f.read()
    new = set_hosts(old, ip)
    if new == old:
        return {"changed": False, "backup": None}
    folder, backup = os.path.dirname(path), None
    if not [f for f in os.listdir(folder) if f.startswith("config.toml.bak-")]:
        backup = f"config.toml.bak-{now or datetime.datetime.now().strftime('%Y%m%d-%H%M')}"
        shutil.copy2(path, os.path.join(folder, backup))
    with open(path, "wb") as f:
        f.write(new)
    return {"changed": True, "backup": backup}


def needs_restart(changed, is_running=None):
    """The server reads config.toml only at start: a changed file with server.exe running needs a restart."""
    return bool(changed) and bool((is_running or play.running)("server.exe"))


def kill_server(exe):
    """Stop the server.exe running from this exact path and wait until it is gone."""
    subprocess.run(["powershell", "-NoProfile", "-Command", _KILL], capture_output=True, stdin=subprocess.DEVNULL,
                   env=dict(os.environ, COH2_SERVER_EXE=os.path.abspath(exe)), timeout=60)


def restart_server(server_dir, run=None, kill=None):
    """Only after the player pressed Restart server on the page."""
    exe = os.path.join(server_dir, "server.exe")
    (kill or (lambda: kill_server(exe)))()
    (run or play._start)([exe], server_dir, True)


def firewall_command():
    return FIREWALL


def cert_sha(server_dir):
    return gamefind.sha256(os.path.join(server_dir, "resources", "certificates", "selfsigned_cert.pem"))


def friend_text(ip, mod, cert):
    return (f"Join IP: {ip}\nMod: {mod['id']} {mod['version']}\nFingerprint: {mod['fingerprint']}\n"
            f"Host certificate: {cert[:16]}")


def start(game, mod_id, server_dir, bs_dir, play_fn=None):
    loaderini.set_server(os.path.join(game, "ModLoader", "modloader.ini"), "127.0.0.2")
    return (play_fn or play.play)(game, mod_id, server_dir, bs_dir)
