"""Engine output. --json: one JSON object per stdout line, read by the Blender add-on (spec section 2):
{"type": "progress"|"result"|"error"|"warning", "msg": ..., "where": <object/bone name or null>, ...}.
Text mode prints like before: progress/result to stdout, errors and warnings to stderr."""
import json
import os
import sys
import traceback


class Out:
    def __init__(self, json_mode=False, stream=None, err=None):
        self.json = json_mode
        self.stream = stream if stream is not None else sys.stdout
        self.err = err if err is not None else sys.stderr

    def _line(self, _kind, msg, where=None, **extra):
        kind = _kind        # underscore: the open command's result carries its own "kind" key
        if self.json:
            self.stream.write(json.dumps({"type": kind, "msg": msg, "where": where, **extra}) + "\n")
            self.stream.flush()
            return
        if kind in ("error", "warning"):
            text = ("warning: " if kind == "warning" else "") + msg + (f" [{where}]" if where else "")
            print(text, file=self.err)
        else:
            print(msg, file=self.stream)

    def progress(self, msg, **extra):
        self._line("progress", msg, **extra)

    def result(self, msg, **extra):
        self._line("result", msg, **extra)

    def warning(self, msg, where=None, **extra):
        self._line("warning", msg, where, **extra)

    def error(self, msg, where=None, **extra):
        self._line("error", msg, where, **extra)


def engine_bug(out, log_path):
    """An exception we did not expect: traceback to the log, one plain line out. Exit code 2."""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")
    except OSError:
        pass
    out.error(f"engine bug, see {log_path}")
    return 2
