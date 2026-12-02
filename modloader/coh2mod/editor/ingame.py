"""In-game checks and the game's log (improvement plan 2026-11-11, Task 6 steps 2 and 3).

- After Test in game, a background thread waits until the game has started and closed again, then reads warnings.log
  for this mod (gamelog.py). The page asks for it with the game_log route when the editor window gets the focus back.
- The in-game checks list: the numbered steps of in-game-checks.md (found in the project folder or a folder above it),
  with ok / not ok / a note per step, saved to in-game-checks-results.json next to it. The .md is never written."""
import datetime
import json
import os
import re
import threading

from .. import gamelog
from ..errors import RecipeError
from . import routes

CHECKS = "in-game-checks.md"
RESULTS = "in-game-checks-results.json"
RESULT_VALUES = ("ok", "not ok", "")
NOTE_MAX = 2000
_SECTION = re.compile(r"^##\s+(.*\S)\s*$")
_NUMBERED = re.compile(r"^(\d+)\.\s+(.*\S)\s*$")
_BULLET = re.compile(r"^[-*]\s+(.*\S)\s*$")


def find_checks(project_dir, levels=3):
    """in-game-checks.md in the project folder or up to `levels` folders above it; None when there is none."""
    d = os.path.abspath(project_dir)
    for _ in range(levels + 1):
        p = os.path.join(d, CHECKS)
        if os.path.isfile(p):
            return p
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    return None


def _slug(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "section"


def parse(text):
    """{intro: [lines], sections: [{id, title, intro: [lines], steps: [{id, n, text}]}]}. A step is a numbered line
    ("3. ...") with its indented follow-on lines; a section without numbered lines takes its top-level bullets."""
    intro, sections = [], []
    cur = None
    for raw in text.splitlines():
        m = _SECTION.match(raw)
        if m:
            cur = {"title": m.group(1), "intro": [], "numbered": [], "bullets": [], "last": None}
            sections.append(cur)
            continue
        if cur is None:
            if raw.strip() and not raw.startswith("# "):
                intro.append(raw.strip())
            continue
        if raw.strip() == "":
            cur["last"] = None
            continue
        m = _NUMBERED.match(raw)
        if m:
            cur["numbered"].append([m.group(1), m.group(2)])
            cur["last"] = cur["numbered"][-1]
            continue
        m = _BULLET.match(raw)
        if m:
            cur["bullets"].append([str(len(cur["bullets"]) + 1), m.group(1)])
            cur["last"] = cur["bullets"][-1]
            continue
        if raw[:1] in (" ", "\t") and cur["last"] is not None:
            cur["last"][1] += " " + raw.strip()
            continue
        cur["intro"].append(raw.strip())
        cur["last"] = None
    out, used = [], set()
    for s in sections:
        sid = _slug(s["title"])
        while sid in used:
            sid += "-2"
        used.add(sid)
        steps = s["numbered"] or s["bullets"]
        intro_lines = s["intro"] + (["- " + t for _, t in s["bullets"]] if s["numbered"] else [])
        out.append({"id": sid, "title": s["title"], "intro": intro_lines,
                    "steps": [{"id": f"{sid}#{n}", "n": int(n), "text": t} for n, t in steps]})
    return {"intro": intro, "sections": out}


class InGame:
    # in-game checks list ------------------------------------------------------------------------------------------
    def _checks_paths(self):
        md = find_checks(self.project_dir)
        return md, (os.path.join(os.path.dirname(md), RESULTS) if md else None)

    @staticmethod
    def _read_results(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            raise RecipeError(f"{path} cannot be read ({e}); fix or delete it") from None
        return data if isinstance(data, dict) else {}

    @routes.get("checks")
    def checks(self):
        """The in-game checks list with the saved results. A result whose step text changed since is 'stale'."""
        md, res = self._checks_paths()
        if not md:
            return {"file": None, "results_file": None, "intro": [], "sections": [],
                    "searched": os.path.abspath(self.project_dir)}
        with open(md, encoding="utf-8-sig") as f:
            doc = parse(f.read())
        saved = self._read_results(res)
        for s in doc["sections"]:
            for st in s["steps"]:
                r = saved.get(st["id"]) or {}
                st["result"] = r.get("result", "")
                st["note"] = r.get("note", "")
                st["at"] = r.get("at", "")
                st["stale"] = bool(r) and r.get("text") != st["text"]
        doc.update(file=md, results_file=res)
        return doc

    @routes.post("save_check", "id", ("result", ""), ("note", ""), record=False)
    def save_check(self, id, result, note):
        md, res = self._checks_paths()
        if not md:
            raise RecipeError(f"no {CHECKS} in the project folder or the folders above it")
        if result not in RESULT_VALUES:
            raise RecipeError(f"result must be ok, not ok or empty (got '{result}')")
        note = str(note or "").strip()
        if len(note) > NOTE_MAX:
            raise RecipeError(f"note: at most {NOTE_MAX} characters")
        with open(md, encoding="utf-8-sig") as f:
            doc = parse(f.read())
        step = next((st for s in doc["sections"] for st in s["steps"] if st["id"] == id), None)
        if step is None:
            raise RecipeError(f"no step '{id}' in {CHECKS} (was the file changed? reload the page)")
        saved = self._read_results(res)
        if result or note:
            saved[id] = {"result": result, "note": note, "text": step["text"],
                         "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
        else:
            saved.pop(id, None)
        tmp = res + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(saved, f, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, res)
        return self.checks()

    # game log after Test in game -----------------------------------------------------------------------------------
    def _watch_game(self, mod_id, names, since, wait=None, read=None):
        """Start the background wait for the game to close; game_log answers 'waiting' until it has."""
        wait = wait or gamelog.wait_for_game
        read = read or gamelog.read
        token = object()
        self._game_watch = {"state": "waiting", "mod": mod_id, "since": since.strftime("%Y-%m-%d %H:%M"),
                            "token": token}

        def run():
            try:
                state = wait()
                report = read(mod_id, names, since=since) if state == "closed" else None
                done = {"state": "done" if report else "never started", "report": report}
            except Exception as e:                       # never kill the editor over a log
                done = {"state": "failed", "error": str(e)}
            w = getattr(self, "_game_watch", None)
            if w is not None and w.get("token") is token:  # a newer Test in game replaced this one
                w.update(done)

        t = threading.Thread(target=run, name="coh2-game-log", daemon=True)
        t.start()
        return t

    @routes.get("game_log")
    def game_log(self):
        """{state: none | waiting | done | never started | failed, mod, since, report}."""
        w = getattr(self, "_game_watch", None)
        if not w:
            return {"state": "none"}
        return {k: v for k, v in w.items() if k != "token"}
