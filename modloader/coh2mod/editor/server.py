"""coh2mod editor: the Mod Editor's local web page (editor spec sections 3 and 6). The server itself (127.0.0.1 only,
Host check, X-Coh2-Editor POST header, Sec-Fetch check on API GETs) lives in coh2mod.webpage, shared with the
player launcher; this module holds the editor's routes."""
import os

from .. import config, webpage  # noqa: F401  config: tests patch server.config.LOG (the bug log webpage writes)
from ..launcher import api as launcher_api
from . import routes
from .api import Editor

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TYPES = webpage.TYPES

# Every route is declared on the Editor method it calls (@routes.get / @routes.post in api.py and its mix-ins);
# these tables are built from those declarations. Every POST route is in RECORDED or NOT_RECORDED (a test checks it).
# RECORDED: route -> the label of its undo step from the body.
GET, POST, RECORDED, NOT_RECORDED = routes.tables(
    Editor, extra_post={"open_launcher": (lambda ed, b: launcher_api.open_launcher(), False)})


def _recorded(fn, label):
    """Keeps the files as they are before the call, one step after it; a call that fails makes no step of its own.
    An editor object without history (the server tests' fakes) just runs the call."""
    def go(ed, b):
        if not hasattr(ed, "_history_before"):
            return fn(ed, b)
        ed._history_before()
        out = fn(ed, b)
        ed._history_after(label(b))
        return out
    return go


for _route, _label in RECORDED.items():
    POST[_route] = _recorded(POST[_route], _label)

# v3 page (editor expansion spec 9) at /; the old /classic page was removed 2026-11-18 (improvement plan Task 8)
PAGES = {"/": "v3/index.html"}

_Args = webpage.Args
_messages = webpage.messages


def _sound(handler, editor, query):
    """GET /api/sound: the audio bytes, or a JSON error."""
    path = query.get("path", [""])[0]

    def go():
        data, ctype = editor.sound_audio(path)
        return handler.send(200, data, ctype)
    return handler.locked(go)


def make_server(editor, port=0):
    return webpage.make_server(editor, GET, POST, STATIC, port, raw_get={"/api/sound": _sound}, bug_name="editor",
                               pages=PAGES)


def run(editor, open_browser=True, out=None):
    webpage.run(make_server(editor), "Mod Editor", open_browser, out)
