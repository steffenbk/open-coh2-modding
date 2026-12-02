"""Local page server shared by the Mod Editor and the player launcher (editor spec sections 3 and 6). Listens on
127.0.0.1 only on a free port. Every request must carry Host 127.0.0.1:<port> or localhost:<port>; POSTs must carry
the header X-Coh2-Editor: 1 (another web page cannot send it without a CORS preflight, which this server never
answers). API GETs from another site (Sec-Fetch-Site cross-site / same-site) are refused: an <audio> or <img> tag on
a hostile page needs no CORS."""
import json
import os
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import config
from .errors import BuildFailed, CheckFailed, RecipeError

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml"}


class _MissingValue(ValueError):
    pass


class Args(dict):
    """Request fields. A missing key raises _MissingValue (a user input error), so a KeyError raised
    anywhere else (a real bug) is not mistaken for one."""
    def __missing__(self, key):
        raise _MissingValue(f"missing value {key!r}")


def messages(e):
    if isinstance(e, BuildFailed):
        return [{"type": "error", "msg": str(x)} for x in e.errors]
    if isinstance(e, CheckFailed):
        return [{"type": i.level, "msg": i.msg, **({"where": i.where} if i.where else {})} for i in e.issues]
    return [{"type": "error", "msg": str(e)}]      # RecipeError.__str__ already carries "file:line: "


def make_server(obj, get, post, static, port=0, raw_get=None, bug_name="editor", pages=None):
    """get / post: {name: fn(obj, args)} for /api/<name>. raw_get: {path: fn(handler, obj, query)} for GETs that
    answer with something other than JSON (the editor's /api/sound). pages: {url path: file under static} for
    page addresses (default: / is index.html)."""
    lock = threading.Lock()                     # the page object is not thread-safe: one call at a time
    raw_get = raw_get or {}
    pages = pages or {"/": "index.html"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _host_ok(self):
            p = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{p}", f"localhost:{p}")

        def send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")                 # no page may frame this page
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def locked(self, fn):
            """fn() under the lock; user errors -> ok False, anything else -> bug in the log."""
            with lock:
                try:
                    return fn()
                except (RecipeError, BuildFailed, CheckFailed, ValueError) as e:
                    return self.send(200, {"ok": False, "messages": messages(e)})
                except LookupError as e:
                    if isinstance(e, KeyError):         # internal KeyError = bug, not user input
                        return self.bug()
                    return self.send(200, {"ok": False, "messages": messages(e)})
                except Exception:
                    return self.bug()

        def _call(self, fn, arg):
            return self.locked(lambda: self.send(200, {"ok": True, "result": fn(obj, Args(arg))}))

        def bug(self):                                 # call only while handling the exception
            try:
                os.makedirs(os.path.dirname(os.path.abspath(config.LOG)), exist_ok=True)
                with open(config.LOG, "a", encoding="utf-8") as f:
                    f.write(traceback.format_exc() + "\n")
            except OSError:
                pass
            return self.send(500, {"ok": False, "messages": [
                {"type": "error", "msg": f"{bug_name} bug, see {config.LOG}"}]})

        def do_GET(self):
            if not self._host_ok():
                return self.send(403, {"ok": False})
            u = urlparse(self.path)
            if u.path.startswith("/api/") and self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                return self.send(403, {"ok": False})
            if u.path in raw_get:
                return raw_get[u.path](self, obj, parse_qs(u.query))
            if u.path.startswith("/api/"):
                fn = get.get(u.path[len("/api/"):])
                if fn is None:
                    return self.send(404, {"ok": False})
                return self._call(fn, {k: v[0] for k, v in parse_qs(u.query).items()})
            name = pages.get(u.path) or unquote(u.path).lstrip("/")
            if "\\" in name or ":" in name or "\0" in name:     # Windows separators / drive letters / NUL
                return self.send(404, b"not found", "text/plain")
            full = os.path.normpath(os.path.join(static, name))
            if not os.path.normcase(full).startswith(os.path.normcase(static) + os.sep) or not os.path.isfile(full):
                return self.send(404, b"not found", "text/plain")
            with open(full, "rb") as f:
                return self.send(200, f.read(), TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream"))

        def refuse(self, code):
            # read a small body first: closing a socket with unread data resets it on Windows, so the
            # client could lose the reply; a big body just gets the connection closed
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if 0 <= n <= 1 << 20:
                self.rfile.read(n)
            else:
                self.close_connection = True
            return self.send(code, {"ok": False})

        def do_POST(self):
            if not self._host_ok() or self.headers.get("X-Coh2-Editor") != "1":
                return self.refuse(403)
            u = urlparse(self.path)
            if u.path == "/api/bye":
                self.send(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            fn = post.get(u.path[len("/api/"):]) if u.path.startswith("/api/") else None
            if fn is None:
                return self.refuse(404)
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n < 0:
                    raise ValueError("negative Content-Length")
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("body is not an object")
            except ValueError:
                return self.send(400, {"ok": False, "messages": [{"type": "error", "msg": "bad request body"}]})
            return self._call(fn, body)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def run(srv, title, open_browser=True, out=None):
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if out is not None:
        out.result(f"{title} at {url} (Ctrl+C or the page's Quit button stops it)", url=url)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
