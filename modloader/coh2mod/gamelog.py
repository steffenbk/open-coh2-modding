"""The game's own log after a test launch (improvement plan 2026-11-11, Task 6 step 2).

RelicCoH2.exe writes Documents\\My Games\\Company of Heroes 2\\warnings.log fresh at every start (the previous one moves
to warnings1.log). Its head names the start minute and the run options:

    RELICCOH2 started at 2026-11-01 21:29
    RUN-OPTIONS [-usemod commander_gate2 -window -windowed]

Patterns picked from two real logs (2026-11-01 commander_gate2, 2026-10-22 building_gate, both mods that loaded fine):
the mod's archives show as "ARC -- ModLoader\\mods\\<id>\\Archives\\<name>.sga ..." lines; broken packs show as
"MOD -- Error loading mod pack '<name>': <why>". Neither good log has a line that names an own blueprint, so every
such line is worth showing. Lines that name stock data only (scenarios, other packs, shaders) are left out."""
import ctypes
import datetime
import os
import re
import time

from . import play as playmod

GAME_EXE = "RelicCoH2.exe"
NAME = "warnings.log"
_HEAD = re.compile(r"RELICCOH2 started at (\d{4}-\d\d-\d\d \d\d:\d\d)")
_OPTIONS = re.compile(r"RUN-OPTIONS \[(.*)\]")
_USEMOD = re.compile(r"-usemod\s+(\S+)")
_TIME = re.compile(r"^\d\d:\d\d:\d\d\.\d\d\s+")
_ARC = re.compile(r"ARC -- (.+?\.sga) \d+ B")
MAX_LINES = 200                    # a mod that breaks everything: show the first lines, say how many more


def documents():
    """The user's Documents folder (it can be moved, so ask Windows; ~\\Documents when that fails)."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:     # CSIDL_PERSONAL
            return buf.value
    except (AttributeError, OSError):
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def log_path():
    return os.path.join(documents(), "My Games", "Company of Heroes 2", NAME)


def _words(names):
    out = set()
    for n in names:
        n = str(n).strip().lower()
        if len(n) >= 3:
            out.add(n)
    return out


def _names_hit(low, words):
    """A name counts only as a whole word: 'gate' in 'gate_conscripts' is no hit, 'gate_conscripts' is."""
    for w in words:
        i = low.find(w)
        while i >= 0:
            before = low[i - 1] if i else " "
            after = low[i + len(w)] if i + len(w) < len(low) else " "
            if not (before.isalnum() or before == "_") and not (after.isalnum() or after == "_"):
                return True
            i = low.find(w, i + 1)
    return False


def read(mod_id, names=(), path=None, since=None):
    """What the last game run wrote about this mod. names: own blueprint names (recipe keys). since: the launch time
    (a datetime); a log that started before its minute is an old one. Returns a dict:
    found (log there), started ("YYYY-MM-DD HH:MM"), mod (the -usemod of that run), fresh (started at or after since),
    same_mod, archives (this mod's archives the game opened), lines (the lines that name this mod or its names),
    more (lines left out after MAX_LINES), summary (one sentence)."""
    path = path or log_path()
    out = {"path": path, "found": False, "started": "", "mod": "", "fresh": since is None, "same_mod": False,
           "archives": [], "lines": [], "more": 0, "summary": ""}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        out["summary"] = f"no game log at {path}"
        return out
    out["found"] = True
    lines = text.splitlines()
    head = "\n".join(lines[:10])
    m = _HEAD.search(head)
    if m:
        out["started"] = m.group(1)
    m = _OPTIONS.search(head)
    um = _USEMOD.search(m.group(1)) if m else None
    out["mod"] = um.group(1) if um else ""
    out["same_mod"] = out["mod"].lower() == mod_id.lower()
    if since is not None and out["started"]:
        start = datetime.datetime.strptime(out["started"], "%Y-%m-%d %H:%M")
        out["fresh"] = start >= since.replace(second=0, microsecond=0)
    mod_dir = f"modloader\\mods\\{mod_id.lower()}\\"
    words = _words(names)
    words.add(mod_id.lower())
    hits = []
    for i, line in enumerate(lines):
        if i < 10 and (_HEAD.search(line) or _OPTIONS.search(line)):
            continue
        body = _TIME.sub("", line)
        low = body.lower()
        a = _ARC.match(body)
        if a:                                          # an archive the game opened: a fact, not a problem
            if mod_dir in a.group(1).lower():
                out["archives"].append(a.group(1).rsplit("\\", 1)[-1])
            continue
        if mod_dir in low or _names_hit(low, words):
            hits.append(body)
    out["lines"] = hits[:MAX_LINES]
    out["more"] = max(0, len(hits) - MAX_LINES)
    out["summary"] = summary(out, mod_id)
    return out


def summary(r, mod_id):
    if not r["found"]:
        return f"no game log at {r['path']}"
    if not r["fresh"]:
        return f"the game log is from {r['started']}, before this launch: the game did not write a new one"
    if not r["same_mod"]:
        return f"the last game run used mod '{r['mod'] or '(none)'}', not '{mod_id}'"
    if not r["archives"]:
        n = len(r["lines"]) + r["more"]
        return f"the game did not open this mod's archives (game log, {n} line(s) name the mod)"
    n = len(r["lines"]) + r["more"]
    if not n:
        return f"game log {r['started']}: mod loaded ({', '.join(r['archives'])}), no line names its files or blueprints"
    return f"game log {r['started']}: {n} line(s) name this mod's files or blueprints"


def wait_for_game(is_running=playmod.running, wait=time.sleep, start_timeout=300, poll=5, say=None):
    """After a launch through Steam: wait until the game shows up (up to start_timeout seconds), then until it is gone.
    Returns "closed" or "never started"."""
    waited = 0
    while not is_running(GAME_EXE):
        if waited >= start_timeout:
            return "never started"
        wait(poll)
        waited += poll
    if say:
        say("the game is running; waiting for it to close to read its log...")
    while is_running(GAME_EXE):
        wait(poll)
    playmod.wait_for_exit(GAME_EXE, is_running=is_running, wait=wait)     # the log is written up to the end
    return "closed"
