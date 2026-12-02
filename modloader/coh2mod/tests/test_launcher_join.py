import hashlib
import http.server
import os
import socket
import ssl
import threading

import pytest

from coh2mod.errors import RecipeError
from coh2mod.launcher import join, loaderini

CERTS = r"<repo>\third_party\ageLANServer-coh2-run\resources\certificates"
CERT, KEY = os.path.join(CERTS, "selfsigned_cert.pem"), os.path.join(CERTS, "selfsigned_key.pem")


@pytest.fixture
def https():
    """Fake host on 127.0.0.1 with the real ageLANServer self-signed pair (read-only)."""
    if not (os.path.isfile(CERT) and os.path.isfile(KEY)):
        pytest.skip("ageLANServer selfsigned pair not found")
    with open(CERT, "rb") as f:
        body = f.read()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ok = self.path == "/cacert.pem"
            self.send_response(200 if ok else 404)
            self.send_header("Content-Length", str(len(body) if ok else 0))
            self.end_headers()
            self.wfile.write(body if ok else b"")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERT, KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], body
    srv.shutdown()
    srv.server_close()


def _game(tmp_path, server=b"127.0.0.2"):
    game = tmp_path / "Company of Heroes 2"
    (game / "ModLoader" / "trusted").mkdir(parents=True)
    (game / "ModLoader" / "modloader.ini").write_bytes(b"[network]\nserver = " + server + b"\n[debug]\nx = 0\n")
    return game


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                   # nothing listens there now
    return port


def test_join_ip_validation():
    assert join.check_ip(" 26.1.2.3 ") == "26.1.2.3"
    for bad in ("26.1.2.3:443", "http://26.1.2.3", "host.example", "26.1.2", "26.1.2.300", "", None):
        with pytest.raises(RecipeError, match="IP"):
            join.check_ip(bad)


def test_cant_reach():
    with pytest.raises(RecipeError, match=r"^Can't reach 127\.0\.0\.1 - LAN/VPN connected\? Did the host press Host\?$"):
        join.reach("127.0.0.1", _free_port(), timeout=2)


def test_fetch_cert_trust_on_first_use(https):
    port, body = https
    assert join.fetch_cert("127.0.0.1", port) == body


def test_join_writes_cert_and_server_line(https, tmp_path):
    port, body = https
    game = _game(tmp_path)
    seen = []
    res = join.join(str(game), "127.0.0.1", "cheap", port=port, start=lambda g, m: seen.append((g, m)))
    pem = game / "ModLoader" / "trusted" / "host_127.0.0.1.pem"
    assert pem.read_bytes() == body and res == {"cert": str(pem), "cert_sha": hashlib.sha256(body).hexdigest()}
    assert (game / "ModLoader" / "modloader.ini").read_bytes() == b"[network]\nserver = 127.0.0.1\n[debug]\nx = 0\n"
    assert seen == [(str(game), "cheap")]


def test_cant_reach_changes_nothing(tmp_path):
    game = _game(tmp_path)
    with pytest.raises(RecipeError, match="Can't reach"):
        join.join(str(game), "127.0.0.1", "cheap", port=_free_port(), start=lambda g, m: None)
    assert os.listdir(game / "ModLoader" / "trusted") == []
    assert loaderini.get_server(str(game / "ModLoader" / "modloader.ini")) == "127.0.0.2"


def test_join_not_pem_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(join, "reach", lambda *a, **k: None)
    monkeypatch.setattr(join, "fetch_cert", lambda *a, **k: b"<html>nope</html>")
    game = _game(tmp_path)
    with pytest.raises(RecipeError, match="certificate"):
        join.join(str(game), "26.1.2.3", "cheap", start=lambda g, m: None)
    assert loaderini.get_server(str(game / "ModLoader" / "modloader.ini")) == "127.0.0.2"
    assert os.listdir(game / "ModLoader" / "trusted") == []


def test_cert_404(https, tmp_path, monkeypatch):
    port, _ = https
    monkeypatch.setattr(join, "_PATH", "/missing.pem")
    with pytest.raises(RecipeError, match="404"):
        join.fetch_cert("127.0.0.1", port)


def test_join_keeps_exactly_one_cert(tmp_path, monkeypatch):
    """Adversarial review: every trusted/*.pem is a Root for the game. Write back only the one parsed certificate,
    nothing the host appended (a second cert, a key, junk)."""
    with open(CERT, "rb") as f:
        cert = f.read()
    monkeypatch.setattr(join, "reach", lambda *a, **k: None)
    monkeypatch.setattr(join, "fetch_cert", lambda *a, **k: cert + b"\n-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n")
    game = _game(tmp_path)
    res = join.join(str(game), "26.1.2.3", "cheap", start=lambda g, m: None, running=lambda: False)
    der = ssl.PEM_cert_to_DER_cert(cert.decode("ascii"))
    written = (game / "ModLoader" / "trusted" / "host_26.1.2.3.pem").read_bytes()
    assert b"PRIVATE KEY" not in written and ssl.PEM_cert_to_DER_cert(written.decode("ascii")) == der
    assert res["cert_sha"] == hashlib.sha256(written).hexdigest()


def test_join_garbled_cert_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(join, "reach", lambda *a, **k: None)
    monkeypatch.setattr(join, "fetch_cert", lambda *a, **k: b"-----BEGIN CERTIFICATE-----\n!!notbase64!!\n-----END CERTIFICATE-----\n")
    game = _game(tmp_path)
    with pytest.raises(RecipeError, match="certificate"):
        join.join(str(game), "26.1.2.3", "cheap", start=lambda g, m: None, running=lambda: False)
    assert os.listdir(game / "ModLoader" / "trusted") == []


def test_join_expect_sha_mismatch_changes_nothing(https, tmp_path):
    """Adversarial review: trust on first use means the player confirms the hash BEFORE the cert is trusted. The page
    passes the hash it showed; a different certificate is refused and nothing is written."""
    port, body = https
    game = _game(tmp_path)
    with pytest.raises(RecipeError, match="certificate changed"):
        join.join(str(game), "127.0.0.1", "cheap", port=port, start=lambda g, m: None, running=lambda: False,
                  expect_sha="0" * 64)
    assert os.listdir(game / "ModLoader" / "trusted") == []
    assert loaderini.get_server(str(game / "ModLoader" / "modloader.ini")) == "127.0.0.2"


def test_peek_returns_hash_and_known(https, tmp_path):
    """peek: fetch only, write nothing; known = the same cert is already trusted for this IP."""
    port, body = https
    game = _game(tmp_path)
    p = join.peek(str(game), "127.0.0.1", port=port)
    sha = p["cert_sha"]
    assert p == {"ip": "127.0.0.1", "cert_sha": sha, "known": False} and os.listdir(game / "ModLoader" / "trusted") == []
    join.join(str(game), "127.0.0.1", "cheap", port=port, start=lambda g, m: None, running=lambda: False, expect_sha=sha)
    assert join.peek(str(game), "127.0.0.1", port=port)["known"] is True


def test_join_refused_while_game_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(join, "reach", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network call")))
    game = _game(tmp_path)
    with pytest.raises(RecipeError, match="close the game"):
        join.join(str(game), "26.1.2.3", "cheap", start=lambda g, m: None, running=lambda: True)
