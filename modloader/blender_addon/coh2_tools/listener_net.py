"""The MCP listener's socket half, no bpy (plain pytest tests it). Both directions: one JSON object per
line. Request {"cmd": str, "params": {...}}; reply {"ok": true, "result": ...} | {"ok": false, "error": str}.
127.0.0.1 only. One command at a time per connection, so replies come back in order."""
import json
import socket
import threading

MAX_LINE = 1 << 20


class Server:
    def __init__(self, port, submit, host="127.0.0.1"):
        """submit(request, reply): runs the command (in Blender: on the main thread) and calls reply once."""
        self.port, self.submit, self.host = port, submit, host
        self.running = False
        self._sock = None
        self._thread = None

    @property
    def address(self):
        return self._sock.getsockname() if self._sock else None

    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((self.host, self.port))       # no SO_REUSEADDR: a taken port must fail, not be shared
            s.listen(1)
        except OSError:
            s.close()
            raise
        s.settimeout(0.5)
        self._sock, self.running = s, True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _loop(self):
        while self.running:
            try:
                client, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._client, args=(client,), daemon=True).start()

    def _client(self, client):
        lock = threading.Lock()

        def send(obj):
            data = (json.dumps(obj) + "\n").encode("utf-8")
            with lock:
                try:
                    client.sendall(data)
                except OSError:
                    pass

        buf = b""
        with client:
            while self.running:
                try:
                    chunk = client.recv(65536)
                except OSError:
                    return
                if not chunk:
                    return
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if line.strip() and not self._one(line, send):
                        return           # a web page's HTTP request: close before its body is read
                if len(buf) > MAX_LINE:
                    send({"ok": False, "error": "request longer than 1 MB"})
                    buf = b""

    def _one(self, line, send):
        """-> False for a line that is not a request: the connection is then closed."""
        try:
            req = json.loads(line)
            if not isinstance(req, dict) or not isinstance(req.get("cmd"), str):
                raise ValueError
        except ValueError:
            send({"ok": False, "error": 'not a request; send {"cmd": "<name>", "params": {...}} on one line'})
            return False
        done = threading.Event()

        def reply(obj):
            send(obj)
            done.set()

        try:
            self.submit(req, reply)
        except Exception as e:
            reply({"ok": False, "error": f"the listener could not take the command: {e}"})
        done.wait()
        return True


def request(cmd, params=None, port=9877, host="127.0.0.1", timeout=None):
    """Send one command, wait for its reply (timeout None: a build may take minutes)."""
    with socket.create_connection((host, port), timeout=10) as s:
        s.settimeout(timeout)
        s.sendall((json.dumps({"cmd": cmd, "params": params or {}}) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                raise ConnectionError("Blender closed the connection")
            buf += chunk
    return json.loads(buf.split(b"\n", 1)[0])
