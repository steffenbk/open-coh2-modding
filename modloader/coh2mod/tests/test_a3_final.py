"""A3 final review fixes. I2: a web page's HTTP request must not reach the listener's commands.
I1/I3 run in background Blender (blender_scripts/a3_final_fixes.py, COH2_BLENDER_TESTS=1)."""
import os
import socket

from coh2mod.tests.test_a3_listener_net import free_port, load_net
from coh2mod.tests.test_addon_blender import SCRIPTS, addons_copy, engine_env


def test_http_request_never_reaches_submit():
    net, got = load_net(), []
    srv = net.Server(free_port(), lambda req, reply: (got.append(req), reply({"ok": True})))
    srv.start()
    try:
        body = b'{"cmd":"play","params":{}}\n'
        with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as s:
            s.sendall(b"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: text/plain\r\n"
                      b"Content-Length: %d\r\n\r\n" % len(body) + body)
            data = b""
            while True:                        # the listener closes the connection after the first bad line
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
        assert got == []
        assert data.count(b"\n") == 1 and b'"ok": false' in data
        assert net.request("status", port=srv.port)["ok"] is True      # a real client still works
    finally:
        srv.stop()


def test_final_fixes_in_blender(run_blender, game, tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "a3_final_fixes.py"), [addons_copy(tmp_path), game, projects],
                tmp_path, engine_env())
