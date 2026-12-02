"""Launcher HTTP layer: same rules as the editor (127.0.0.1 only, Host check, POST header, Sec-Fetch, static)."""
import http.client
import json
import threading

import pytest

from coh2mod.errors import RecipeError
from coh2mod.launcher import server


class Fake:
    def state(self):
        return {"game": "g"}

    def join(self, ip):
        raise RecipeError(f"Can't reach {ip}")


@pytest.fixture
def srv(monkeypatch):
    monkeypatch.setitem(server.POST, "join", lambda la, b: la.join(b["ip"]))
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


def test_loopback_only(srv):
    assert srv.server_address[0] == "127.0.0.1"


def test_state(srv):
    code, _, data = _req(srv, "GET", "/api/state")
    assert code == 200 and json.loads(data) == {"ok": True, "result": {"game": "g"}}


def test_wrong_host(srv):
    p = srv.server_address[1]
    for bad in ("evil.example:80", f"localhost:{p + 1}", f"127.0.0.1:{p}.evil.example"):
        assert _req(srv, "GET", "/api/state", headers={"Host": bad})[0] == 403, bad


def test_cross_site_get_refused(srv):
    assert _req(srv, "GET", "/api/state", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403


def test_post_needs_header(srv):
    assert _req(srv, "POST", "/api/join", {"ip": "1.2.3.4"})[0] == 403
    code, _, data = _req(srv, "POST", "/api/join", {"ip": "1.2.3.4"}, {"X-Coh2-Editor": "1"})
    assert code == 200 and json.loads(data) == {"ok": False, "messages": [{"type": "error", "msg": "Can't reach 1.2.3.4"}]}


def test_page_and_no_escape(srv):
    code, ctype, data = _req(srv, "GET", "/")
    assert code == 200 and ctype.startswith("text/html") and b"CoH2 Mod Launcher" in data
    for bad in ("/..%2f..%2fcli.py", "/..\\server.py", "/C:/Windows/win.ini"):
        assert _req(srv, "GET", bad)[0] == 404, bad


def test_editor_page_not_served_by_launcher(srv):
    assert b"CoH2 Mod Editor" not in _req(srv, "GET", "/")[2]
