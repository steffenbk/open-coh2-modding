"""Editor HTTP layer (spec sections 3 and 6): 127.0.0.1 only, Host check, POST header, static types, bye."""
import http.client
import json
import threading

import pytest

from coh2mod.editor import server
from coh2mod.errors import RecipeError


class Fake:
    def state(self):
        return {"project": "p"}

    def save(self, key, part, changes, etag):
        raise RecipeError("changed on disk")


@pytest.fixture
def srv():
    s = server.make_server(Fake())
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield s
    s.shutdown()
    s.server_close()


def _req(s, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=10)
    c.request(method, path, body=None if body is None else json.dumps(body), headers=headers or {})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, r.getheader("Content-Type"), data


def test_listens_on_loopback_only(srv):
    assert srv.server_address[0] == "127.0.0.1"


def test_get_state(srv):
    code, _, data = _req(srv, "GET", "/api/state")
    assert code == 200 and json.loads(data) == {"ok": True, "result": {"project": "p"}}


def test_wrong_host_refused(srv):
    code, _, _ = _req(srv, "GET", "/api/state", headers={"Host": "evil.example:80"})
    assert code == 403


def test_host_must_match_exactly(srv):
    p = srv.server_address[1]
    assert _req(srv, "GET", "/api/state", headers={"Host": f"localhost:{p}"})[0] == 200
    assert _req(srv, "GET", "/api/state", headers={"Host": f"127.0.0.1:{p}"})[0] == 200
    for bad in (f"localhost:{p + 1}", "127.0.0.1", f"127.0.0.1:{p}.evil.example", f"evil.example:{p}"):
        assert _req(srv, "GET", "/api/state", headers={"Host": bad})[0] == 403, bad


def test_missing_host_refused(srv):
    import socket
    s = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=10)
    s.sendall(b"GET /api/state HTTP/1.0\r\n\r\n")
    data = b""
    while True:
        chunk = s.recv(4096)
        if not chunk:
            break
        data += chunk
    s.close()
    assert data.startswith(b"HTTP/1.0 403") or data.startswith(b"HTTP/1.1 403"), data[:40]


def test_post_needs_header(srv):
    assert _req(srv, "POST", "/api/save", {})[0] == 403
    code, _, data = _req(srv, "POST", "/api/save", {"key": "k", "part": "squad", "changes": {}, "etag": ""},
                         {"X-Coh2-Editor": "1", "Content-Type": "application/json"})
    assert code == 200 and json.loads(data) == {"ok": False, "messages": [{"type": "error", "msg": "changed on disk"}]}


def test_static_content_types(srv):
    for path, ctype in (("/", "text/html"), ("/v3/js/01-names.js", "text/javascript"), ("/v3/app.css", "text/css")):
        code, got, _ = _req(srv, "GET", path)
        assert code == 200 and got.startswith(ctype), (path, got)


def test_no_path_escape(srv):
    assert _req(srv, "GET", "/../server.py")[0] == 404
    assert _req(srv, "GET", "/%2e%2e/server.py")[0] == 404
    assert _req(srv, "GET", "/..\\server.py")[0] == 404
    assert _req(srv, "GET", "/%2e%2e%5cserver.py")[0] == 404


_POST_H = {"X-Coh2-Editor": "1", "Content-Type": "application/json"}


def test_internal_keyerror_is_500_and_logged(srv, tmp_path, monkeypatch):
    log = tmp_path / "editor.log"
    monkeypatch.setattr(server.config, "LOG", str(log))
    Fake.unit = lambda self, key: {}["nope"]            # a real bug: KeyError deep inside the editor
    try:
        code, _, data = _req(srv, "GET", "/api/unit?key=k")
    finally:
        del Fake.unit
    body = json.loads(data)
    assert code == 500 and body["ok"] is False
    assert "missing value" not in json.dumps(body)
    assert "KeyError" in log.read_text(encoding="utf-8")


def test_missing_body_key_is_user_error(srv):
    code, _, data = _req(srv, "POST", "/api/save", {"key": "k"}, _POST_H)
    assert code == 200
    assert json.loads(data) == {"ok": False, "messages": [{"type": "error", "msg": "missing value 'part'"}]}


def test_missing_query_key_is_user_error(srv):
    Fake.unit = lambda self, key: {}
    try:
        code, _, data = _req(srv, "GET", "/api/unit")
    finally:
        del Fake.unit
    assert code == 200
    assert json.loads(data) == {"ok": False, "messages": [{"type": "error", "msg": "missing value 'key'"}]}


def test_lookuperror_from_editor_is_message(srv):
    Fake.unit = lambda self, key: (_ for _ in ()).throw(LookupError("no stock squad 'x'"))
    try:
        code, _, data = _req(srv, "GET", "/api/unit?key=k")
    finally:
        del Fake.unit
    assert code == 200
    assert json.loads(data) == {"ok": False, "messages": [{"type": "error", "msg": "no stock squad 'x'"}]}


def test_negative_content_length_is_400(srv):
    import socket
    p = srv.server_address[1]
    s = socket.create_connection(("127.0.0.1", p), timeout=10)
    s.sendall(f"POST /api/save HTTP/1.0\r\nHost: 127.0.0.1:{p}\r\nX-Coh2-Editor: 1\r\n"
              f"Content-Length: -1\r\n\r\n".encode())
    data = b""
    while True:
        chunk = s.recv(4096)
        if not chunk:
            break
        data += chunk
    s.close()
    assert data.startswith(b"HTTP/1.0 400") or data.startswith(b"HTTP/1.1 400"), data[:40]


def test_bye_stops(srv):
    code, _, _ = _req(srv, "POST", "/api/bye", {}, {"X-Coh2-Editor": "1"})
    assert code == 200


def test_anti_framing_headers_on_every_response(srv):
    p = srv.server_address[1]
    for method, path, hdrs in (("GET", "/", {}), ("GET", "/v3/app.css", {}), ("GET", "/api/state", {}),
                               ("GET", "/nope", {}), ("POST", "/api/save", {})):
        c = http.client.HTTPConnection("127.0.0.1", p, timeout=10)
        c.request(method, path, body=None, headers=hdrs)
        r = c.getresponse()
        r.read()
        assert r.getheader("X-Frame-Options") == "DENY", (path, r.status)
        assert r.getheader("Content-Security-Policy") == "frame-ancestors 'none'", (path, r.status)
        c.close()


def test_weapon_routes():
    class W:
        def weapons(self, key):
            return {"key": key}

        def weapon(self, key, weapon):
            return {"key": key, "weapon": weapon}

        def save_weapon(self, key, weapon, changes, etags):
            return {"saved": [key, weapon, changes, etags]}

        def weapon_to_stock(self, key, weapon, etags):
            return {"stock": [key, weapon, etags]}
    s = server.make_server(W())
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    try:
        h = {"X-Coh2-Editor": "1", "Content-Type": "application/json"}
        assert json.loads(_req(s, "GET", "/api/weapons?key=u")[2])["result"] == {"key": "u"}
        assert json.loads(_req(s, "GET", "/api/weapon?key=u&weapon=g")[2])["result"] == {"key": "u", "weapon": "g"}
        r = json.loads(_req(s, "POST", "/api/save_weapon", {"key": "u", "weapon": "g", "changes": {"a": "1"},
                                                             "etags": {"f": "t"}}, h)[2])
        assert r["result"] == {"saved": ["u", "g", {"a": "1"}, {"f": "t"}]}
        r = json.loads(_req(s, "POST", "/api/weapon_to_stock", {"key": "u", "weapon": "g", "etags": {}}, h)[2])
        assert r["result"] == {"stock": ["u", "g", {}]}
    finally:
        s.shutdown()
        s.server_close()


class FakeSound(Fake):
    def sound_audio(self, path):
        if path != r"weapons\x\fire":
            raise RecipeError(f"no sound event {path}")
        return b"RIFF....WAVE", "audio/wav"


@pytest.fixture
def sound_srv():
    s = server.make_server(FakeSound())
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield s
    s.shutdown()
    s.server_close()


def test_sound_is_binary_audio(sound_srv):
    code, ctype, data = _req(sound_srv, "GET", "/api/sound?path=weapons%5Cx%5Cfire")
    assert (code, ctype, data) == (200, "audio/wav", b"RIFF....WAVE")


def test_sound_error_is_json(sound_srv):
    code, _, data = _req(sound_srv, "GET", "/api/sound?path=nope")
    assert code == 200 and json.loads(data)["ok"] is False


def test_sound_wrong_host_refused(sound_srv):
    assert _req(sound_srv, "GET", "/api/sound?path=weapons%5Cx%5Cfire", headers={"Host": "evil.example:80"})[0] == 403


def test_cross_site_get_refused(sound_srv):
    # v3 final minor: another web page that guesses the port must not start the index read or fetch audio
    for site in ("cross-site", "same-site"):
        h = {"Sec-Fetch-Site": site}
        assert _req(sound_srv, "GET", "/api/browse?kind=sound", headers=h)[0] == 403, site
        assert _req(sound_srv, "GET", "/api/sound?path=weapons%5Cx%5Cfire", headers=h)[0] == 403, site
    for site in ("same-origin", "none"):                # the editor's own page; the address typed by hand
        assert _req(sound_srv, "GET", "/api/sound?path=weapons%5Cx%5Cfire", headers={"Sec-Fetch-Site": site})[0] == 200
