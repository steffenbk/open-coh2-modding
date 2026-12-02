"""A3 Task 6: the listener's socket half (no bpy). Commands are answered by a stub submit."""
import importlib.util
import json
import os
import socket

import pytest

ADDON = os.path.join(os.path.dirname(__file__), "..", "..", "blender_addon", "coh2_tools")


def load_net():
    spec = importlib.util.spec_from_file_location("coh2_listener_net", os.path.join(ADDON, "listener_net.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server():
    net = load_net()
    srv = net.Server(free_port(), lambda req, reply: reply({"ok": True, "result": req}))
    srv.start()
    yield net, srv
    srv.stop()


def test_request_round_trip(server):
    net, srv = server
    assert net.request("status", {"a": 1}, port=srv.port) == {"ok": True, "result": {"cmd": "status", "params": {"a": 1}}}


def test_localhost_only(server):
    assert server[1].address[0] == "127.0.0.1"


def test_two_requests_on_one_connection_come_back_in_order(server):
    net, srv = server
    with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as s:
        s.sendall(b'{"cmd": "a"}\n{"cmd": "b"}\n')
        buf = b""
        while buf.count(b"\n") < 2:
            buf += s.recv(65536)
    a, b = (json.loads(x) for x in buf.splitlines()[:2])
    assert a["result"]["cmd"] == "a" and b["result"]["cmd"] == "b"


def test_bad_json_gets_an_error_reply(server):
    # Review Focus 4
    net, srv = server
    with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as s:
        s.sendall(b"not json\n")
        reply = json.loads(s.recv(65536).split(b"\n")[0])
    assert reply["ok"] is False and "cmd" in reply["error"]
    assert net.request("status", port=srv.port)["ok"] is True          # the server still works


def test_port_in_use_raises(server):
    net, srv = server
    other = net.Server(srv.port, lambda req, reply: reply({}))
    with pytest.raises(OSError):
        other.start()


def test_nobody_listening_is_connection_refused():
    net = load_net()
    with pytest.raises(OSError):
        net.request("status", port=free_port())
