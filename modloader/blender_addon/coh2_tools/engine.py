"""Run coh2mod (the engine) and read its --json lines (spec section 2). No bpy here: plain pytest
tests it. The engine prints one JSON object per line; anything else becomes a progress line."""
import json
import queue
import shlex
import subprocess
import threading
from dataclasses import dataclass, field


@dataclass
class Result:
    code: int
    lines: list = field(default_factory=list)

    def of(self, kind):
        return [line for line in self.lines if line.get("type") == kind]

    @property
    def errors(self):
        return self.of("error")

    @property
    def warnings(self):
        return self.of("warning")

    @property
    def result(self):
        r = self.of("result")
        return r[-1] if r else None


def argv_of(cmd):
    """'"C:\\x\\coh2mod.exe"' or '"python.exe" -m coh2mod' -> argv list (Windows quoting)."""
    return [t.strip('"') for t in shlex.split(cmd, posix=False)]


def run(cmd, args, on_line=None):
    argv = argv_of(cmd) + [str(a) for a in args] + ["--json"]
    try:
        # no stdin: a stdio MCP server reads its stdin; the frozen engine hangs inheriting it (2026-10-05)
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        return Result(2, [{"type": "error", "msg": f"cannot start the engine ({argv[0]}): {e}", "where": None}])
    lines, plain = [], []
    for raw in p.stdout:
        raw = raw.strip()
        if not raw:
            continue
        try:
            line = json.loads(raw)
            if not isinstance(line, dict) or "type" not in line:
                raise ValueError
        except ValueError:
            line = {"type": "progress", "msg": raw, "where": None}
            plain.append(raw)
        lines.append(line)
        if on_line:
            on_line(line)
    code = p.wait()
    if code != 0 and not any(line.get("type") == "error" for line in lines):
        lines.append({"type": "error", "msg": plain[-1] if plain else f"engine stopped with code {code}",
                      "where": None})
    return Result(code, lines)


class Job:
    """engine.run in a thread, so Blender keeps drawing while the engine works (a clicked button, M7).
    poll() hands over the lines that arrived since the last poll; result is set before done turns True."""

    def __init__(self, cmd, args):
        self._q = queue.Queue()
        self.result = None
        self._t = threading.Thread(target=self._go, args=(cmd, args), daemon=True)
        self._t.start()

    def _go(self, cmd, args):
        try:
            self.result = run(cmd, args, on_line=self._q.put)
        except Exception as e:         # never leave a button waiting for ever
            self.result = Result(2, [{"type": "error", "msg": f"the engine could not be run: {e}", "where": None}])

    @property
    def done(self):
        return not self._t.is_alive()

    def poll(self):
        out = []
        while True:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                return out
