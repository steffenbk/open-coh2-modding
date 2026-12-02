"""Join (spec section 6): reach test, fetch the host certificate (trust on first use: the player compares its short
hash with the host's page), modloader.ini server line, start the game. No servers on this PC."""
import hashlib
import http.client
import ipaddress
import os
import re
import socket
import ssl

from .. import play
from ..errors import RecipeError
from . import loaderini, mods

_PATH = "/cacert.pem"           # ageLANServer route: serves resources\certificates\selfsigned_cert.pem for coh2
_BLOCK = re.compile(rb"-----BEGIN CERTIFICATE-----\r?\n.*?-----END CERTIFICATE-----(?:\r?\n)?", re.S)


def check_ip(text):
    t = (text or "").strip()
    try:
        return str(ipaddress.IPv4Address(t))
    except ValueError:
        raise RecipeError(f"{t or 'empty'}: not an IP - type the host's IP, like 26.12.34.56") from None


def reach(ip, port=443, timeout=4):
    try:
        socket.create_connection((ip, port), timeout=timeout).close()
    except OSError:
        raise RecipeError(f"Can't reach {ip} - LAN/VPN connected? Did the host press Host?") from None


def fetch_cert(ip, port=443, timeout=10):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE                 # trust on first use (spec section 6)
    c = http.client.HTTPSConnection(ip, port, timeout=timeout, context=ctx)
    try:
        c.request("GET", _PATH)
        r = c.getresponse()
        data = r.read(1 << 20)
    except (OSError, http.client.HTTPException) as e:
        raise RecipeError(f"{ip}: could not read the host certificate ({e})") from None
    finally:
        c.close()
    if r.status != 200:
        raise RecipeError(f"{ip}: host certificate not found (HTTP {r.status})")
    return data


def one_cert(ip, data):
    """The first PEM certificate block of what the host sent, checked to parse as a certificate. The loader makes
    every trusted\\*.pem a Root of the game process (modloader.c load_trusted_certs), so nothing else the host sent
    (a second certificate, a key, junk) may reach that folder."""
    m = _BLOCK.search(data)
    if m:
        try:
            ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=m.group(0).decode("ascii"))
            return m.group(0)
        except (ssl.SSLError, ValueError):
            pass
    raise RecipeError(f"{ip}: the host sent no certificate - is it the CoH2 mod server?")


def _cert_path(game, ip):
    return os.path.join(game, "ModLoader", "trusted", f"host_{ip}.pem")


def peek(game, ip, port=443):
    """Fetch the host certificate and write nothing: the page shows its hash for the player to compare with the
    host's page BEFORE Join trusts it. known = this exact certificate is already trusted for this IP."""
    ip = check_ip(ip)
    reach(ip, port)
    pem = one_cert(ip, fetch_cert(ip, port))
    path = _cert_path(game, ip)
    known = False
    if os.path.isfile(path):
        with open(path, "rb") as f:
            known = f.read() == pem
    return {"ip": ip, "cert_sha": hashlib.sha256(pem).hexdigest(), "known": known}


def join(game, ip, mod_id, port=443, start=None, running=None, expect_sha=None):
    """expect_sha: the hash the player confirmed after peek; a different certificate now is refused."""
    ip = check_ip(ip)
    if (running or mods.game_running)():
        raise RecipeError("close the game first (it reads modloader.ini and the certificates only at start)")
    reach(ip, port)
    pem = one_cert(ip, fetch_cert(ip, port))
    sha = hashlib.sha256(pem).hexdigest()
    if expect_sha is not None and sha != expect_sha:
        raise RecipeError(f"{ip}: the host certificate changed since you compared it ({sha[:16]}) - "
                          "compare again with the host's page")
    path = _cert_path(game, ip)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(pem)
    loaderini.set_server(os.path.join(game, "ModLoader", "modloader.ini"), ip)
    (start or play.game_only)(game, mod_id)
    return {"cert": path, "cert_sha": sha}
