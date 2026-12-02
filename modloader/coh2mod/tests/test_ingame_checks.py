"""Task 6 of the improvement plan (2026-11-11): gate-pack, the game log after a test launch, the in-game checks list."""
import datetime
import json
import os

import pytest

from coh2mod import cli, config, gamelog, gatepack, play
from coh2mod import project as projectmod
from coh2mod.editor import server
from coh2mod.editor.ingame import InGame, parse
from coh2mod.errors import RecipeError

# the head and line shapes of a real warnings.log (2026-11-01, commander_gate2)
LOG = """RELICCOH2 started at 2026-11-14 20:05
OS Win 10.0 (sp0.0) x86, 32509MB Physical Memory
RUN-OPTIONS [-usemod gate_pack -window -windowed]
WORKING-DIR [G:\\SteamLibrary\\steamapps\\common\\Company of Heroes 2]

20:05:36.08   GlobalInit -- Done load for step: 'Platform'
20:05:36.35   ARC -- ModLoader\\mods\\gate_pack\\Archives\\Attrib.sga 52926 B [ID:0d7e] [Ver:f946] [Sig:0]
20:05:37.27   MOD -- Error loading mod pack 'testscenario': data outside of root.
20:05:39.10   GAME -- could not resolve squad 'gate_conscripts' in spawner list
20:05:39.11   GAME -- gate_conscripts_old is something else
20:05:39.12   Purging: Resource [TextureSet]-[ui\\assets\\textures\\coh2ui_i1] still referenced! [visible]
"""


def _log(tmp_path, text=LOG):
    p = tmp_path / "warnings.log"
    p.write_text(text, encoding="utf-8")
    return str(p)


# game log -----------------------------------------------------------------------------------------------------------
def test_log_keeps_only_lines_that_name_the_mod(tmp_path):
    r = gamelog.read("gate_pack", ["gate_conscripts", "editor_drill"], path=_log(tmp_path),
                     since=datetime.datetime(2026, 11, 14, 20, 5, 30))
    assert r["found"] and r["fresh"] and r["same_mod"]
    assert r["started"] == "2026-11-14 20:05" and r["mod"] == "gate_pack"
    assert r["archives"] == ["Attrib.sga"]
    # whole names only: gate_conscripts_old is another name; the stock and other-pack lines stay out
    assert r["lines"] == ["GAME -- could not resolve squad 'gate_conscripts' in spawner list"]
    assert "1 line(s) name this mod" in r["summary"]


def test_log_of_a_good_run_says_so(tmp_path):
    text = "\n".join(line for line in LOG.splitlines() if "could not resolve" not in line)
    r = gamelog.read("gate_pack", ["gate_conscripts"], path=_log(tmp_path, text))
    assert r["lines"] == [] and "mod loaded (Attrib.sga), no line names" in r["summary"]


def test_log_older_than_the_launch_is_not_read_as_new(tmp_path):
    r = gamelog.read("gate_pack", [], path=_log(tmp_path), since=datetime.datetime(2026, 11, 14, 20, 6, 0))
    assert not r["fresh"] and "before this launch" in r["summary"]


def test_log_of_another_mod(tmp_path):
    r = gamelog.read("editor_upgrade_gate", ["drill_conscripts"], path=_log(tmp_path))
    assert not r["same_mod"] and r["archives"] == [] and "used mod 'gate_pack'" in r["summary"]


def test_log_without_the_mod_archive(tmp_path):
    text = "\n".join(line for line in LOG.splitlines() if "ARC --" not in line)
    r = gamelog.read("gate_pack", ["gate_conscripts"], path=_log(tmp_path, text))
    assert "did not open this mod's archives" in r["summary"]


def test_log_missing(tmp_path):
    r = gamelog.read("gate_pack", [], path=str(tmp_path / "none.log"))
    assert not r["found"] and r["summary"].startswith("no game log")


def test_log_caps_the_lines(tmp_path):
    text = LOG + "".join(f"20:06:00.00   bad gate_conscripts {i}\n" for i in range(gamelog.MAX_LINES + 5))
    r = gamelog.read("gate_pack", ["gate_conscripts"], path=_log(tmp_path, text))
    assert len(r["lines"]) == gamelog.MAX_LINES and r["more"] == 6


def _runs(states):
    it = iter(states)
    last = [False]

    def is_running(exe):
        assert exe == gamelog.GAME_EXE
        last[0] = next(it, last[0])
        return last[0]
    return is_running


def test_wait_for_game_start_then_close():
    waits = []
    assert gamelog.wait_for_game(is_running=_runs([False, False, True, True, False]), wait=waits.append,
                                 poll=5) == "closed"
    assert waits


def test_wait_for_game_that_never_starts():
    waits = []
    assert gamelog.wait_for_game(is_running=lambda exe: False, wait=waits.append, start_timeout=20,
                                 poll=5) == "never started"
    assert sum(waits) == 20


# gate-pack ----------------------------------------------------------------------------------------------------------
def _proj(root, mod_id, recipes):
    d = root / mod_id
    (d / "units").mkdir(parents=True)
    (d / "mod.toml").write_text(f'[mod]\nid = "{mod_id}"\nname = "{mod_id}"\nversion = "1.0.0"\nauthor = "t"\n',
                                encoding="utf-8")
    (d / "units" / "units.toml").write_text(recipes, encoding="utf-8")
    return str(d)


A = '[unit.gp_a]\ncopy = "conscript_squad_mp"\nbuild_at = { building = "hq_mp", slot = 13 }\nname = "GP A"\n'
B = '[unit.gp_b]\ncopy = "conscript_squad_mp"\nbuild_at = { building = "hq_mp", slot = SLOT }\nname = "GP B"\n'
BUILD_ID = "4.0.24336.0"


def test_gate_pack_reports_a_shared_menu_cell_and_writes_nothing(tmp_path):
    a = _proj(tmp_path, "gate_a", A)
    b = _proj(tmp_path, "gate_b", B.replace("SLOT", "13"))
    out = tmp_path / "gp"
    with pytest.raises(RecipeError) as e:
        gatepack.merge([a, b], str(out), "gp", BUILD_ID)
    assert "hq_mp build menu cell 13: gp_a (gate_a), gp_b (gate_b)" in str(e.value)
    assert not out.exists()


def test_gate_pack_merges_and_writes_again(tmp_path):
    a = _proj(tmp_path, "gate_a", A)
    b = _proj(tmp_path, "gate_b", B.replace("SLOT", "21"))
    out = tmp_path / "gp"
    rep = gatepack.merge([a, b], str(out), "gp", BUILD_ID)
    assert [p["objects"] for p in rep["projects"]] == [["unit.gp_a"], ["unit.gp_b"]]
    proj = projectmod.load(str(out))
    assert proj.id == "gp" and sorted(r.key for r in proj.recipes) == ["gp_a", "gp_b"]
    assert {r.key: r.build_at["slot"] for r in proj.recipes} == {"gp_a": 13, "gp_b": 21}
    (out / "stray.txt").write_text("x", encoding="utf-8")
    gatepack.merge([a, b], str(out), "gp", BUILD_ID)              # its own folder: written again from scratch
    assert not (out / "stray.txt").exists()


def test_gate_pack_name_clash_is_reported_not_renamed(tmp_path):
    a = _proj(tmp_path, "gate_a", A)
    b = _proj(tmp_path, "gate_b", A.replace("slot = 13", "slot = 21"))
    with pytest.raises(RecipeError) as e:
        gatepack.merge([a, b], str(tmp_path / "gp"), "gp", BUILD_ID)
    assert "gate_b clashes" in str(e.value) and "gp_a" in str(e.value)
    assert not (tmp_path / "gp").exists()


def test_gate_pack_never_overwrites_a_folder_it_did_not_make(tmp_path):
    a = _proj(tmp_path, "gate_a", A)
    b = _proj(tmp_path, "gate_b", B.replace("SLOT", "21"))
    (tmp_path / "mine").mkdir()
    (tmp_path / "mine" / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(RecipeError, match="not made by gate-pack"):
        gatepack.merge([a, b], str(tmp_path / "mine"), "gp", BUILD_ID)
    with pytest.raises(RecipeError, match="one of the gate projects"):
        gatepack.merge([a, b], a, "gp", BUILD_ID)
    with pytest.raises(RecipeError, match="two or more"):
        gatepack.merge([a], str(tmp_path / "gp"), "gp", BUILD_ID)
    assert (tmp_path / "mine" / "keep.txt").exists()


def test_cli_gate_pack_builds_one_mod(tmp_path, game, capsys):
    a = _proj(tmp_path, "gate_a", A)
    b = _proj(tmp_path, "gate_b", B.replace("SLOT", "21"))
    mods = tmp_path / "mods"
    assert cli.main(["gate-pack", a, b, "--id", "gp", "--game", game, "--out", str(mods), "--json"]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    res = lines[-1]
    assert res["type"] == "result" and res["msg"] == "built gp from gate_a, gate_b"
    assert os.path.isdir(os.path.join(str(mods), "gp"))
    progress = [x["msg"] for x in lines if x["type"] == "progress"]
    assert "hq_mp: build menu slot 13 -> gp_a" in progress and "hq_mp: build menu slot 21 -> gp_b" in progress
    assert os.path.isfile(tmp_path / "gp" / gatepack.MARK)        # default --into: beside the first project


# play --wait / game-log -------------------------------------------------------------------------------------------
def _play_setup(tmp_path, monkeypatch, game):
    s, b = tmp_path / "srv", tmp_path / "bs"
    s.mkdir()
    b.mkdir()
    (s / "server.exe").write_bytes(b"")
    (b / "BattleServer.exe").write_bytes(b"")
    config.game_dir(game, ini=config.INI)
    monkeypatch.setattr(play, "play", lambda g, m, sd, bd, **k: [["x"]])
    monkeypatch.setattr(play, "wait_for_exit", lambda exe, **k: True)
    return str(s), str(b)


def test_cli_play_wait_reports_the_game_log(make_project, game, tmp_path, monkeypatch, capsys):
    s, b = _play_setup(tmp_path, monkeypatch, game)
    seen = {}
    monkeypatch.setattr(gamelog, "wait_for_game", lambda say=None: "closed")
    real = gamelog.read

    def read(mod_id, names, since=None, path=None):
        seen.update(mod=mod_id, names=names, since=since)
        return real(mod_id, names, path=_log(tmp_path, LOG.replace("gate_pack", "testmod")))
    monkeypatch.setattr(gamelog, "read", read)
    d = make_project('[unit.gate_conscripts]\ncopy = "conscript_squad_mp"\n')
    assert cli.main(["play", d, "--server", s, "--battleserver", b, "--out", str(tmp_path / "mods"), "--wait",
                     "--json"]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    warn = [x for x in lines if x["type"] == "warning"]
    assert [x["msg"] for x in warn] == ["GAME -- could not resolve squad 'gate_conscripts' in spawner list"]
    assert warn[0]["where"] == "warnings.log"
    assert lines[-1]["game_log"]["same_mod"] and seen["mod"] == "testmod" and "gate_conscripts" in seen["names"]
    assert isinstance(seen["since"], datetime.datetime)


def test_cli_play_without_wait_does_not_wait(make_project, game, tmp_path, monkeypatch, capsys):
    s, b = _play_setup(tmp_path, monkeypatch, game)
    monkeypatch.setattr(gamelog, "wait_for_game", lambda **k: pytest.fail("waited without --wait"))
    d = make_project('[unit.conscript_soldier_mp]\ncost = { manpower = 20 }\n')
    assert cli.main(["play", d, "--server", s, "--battleserver", b, "--out", str(tmp_path / "mods"), "--json"]) == 0
    assert "game_log" not in json.loads(capsys.readouterr().out.splitlines()[-1])     # the result line


def test_cli_game_log(make_project, tmp_path, monkeypatch, capsys):
    path = _log(tmp_path, LOG.replace("gate_pack", "testmod"))
    real = gamelog.read
    monkeypatch.setattr(gamelog, "read", lambda m, n, since=None: real(m, n, path=path, since=since))
    d = make_project('[unit.gate_conscripts]\ncopy = "conscript_squad_mp"\n')
    assert cli.main(["game-log", d, "--json"]) == 0
    res = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert res["mod"] == "testmod" and len(res["game_log"]["lines"]) == 1


# in-game checks list ------------------------------------------------------------------------------------------------
MD = """# In-game checks backlog

Things to look at in the game.

## 1. `gate_a` - abilities
Project `projects\\gate_a`.

1. First step: does the button show?
2. Second step
   continues here.

## 2. `gate_b` - upgrade
- Drill Conscripts are greyed until Editor Drill.

## 3. Optional
Any project, built once.
"""


class _Ed(InGame):
    def __init__(self, project_dir):
        self.project_dir = project_dir


def _checks_dir(tmp_path, md=MD):
    (tmp_path / "in-game-checks.md").write_text(md, encoding="utf-8")
    proj = tmp_path / "projects" / "p"
    proj.mkdir(parents=True)
    return _Ed(str(proj))


def test_parse_steps_numbered_and_bullets():
    doc = parse(MD)
    assert doc["intro"] == ["Things to look at in the game."]
    s1, s2, s3 = doc["sections"]
    assert [st["text"] for st in s1["steps"]] == ["First step: does the button show?", "Second step continues here."]
    assert s1["intro"] == ["Project `projects\\gate_a`."]
    assert [st["id"] for st in s2["steps"]] == [s2["id"] + "#1"] and s2["steps"][0]["text"].startswith("Drill")
    assert s3["steps"] == [] and s3["intro"] == ["Any project, built once."]


def test_checks_found_above_the_project_and_saved_beside_the_md(tmp_path):
    ed = _checks_dir(tmp_path)
    d = ed.checks()
    assert d["file"] == str(tmp_path / "in-game-checks.md")
    sid = d["sections"][0]["steps"][1]["id"]
    d = ed.save_check(sid, "not ok", " no button ")
    st = d["sections"][0]["steps"][1]
    assert (st["result"], st["note"], st["stale"]) == ("not ok", "no button", False)
    saved = json.loads((tmp_path / "in-game-checks-results.json").read_text(encoding="utf-8"))
    assert saved[sid]["result"] == "not ok" and saved[sid]["text"] == "Second step continues here."
    assert (tmp_path / "in-game-checks.md").read_text(encoding="utf-8") == MD        # the .md is never written
    d = ed.save_check(sid, "", "")                                                    # cleared: the entry goes
    assert sid not in json.loads((tmp_path / "in-game-checks-results.json").read_text(encoding="utf-8"))


def test_a_changed_step_shows_its_old_result_as_stale(tmp_path):
    ed = _checks_dir(tmp_path)
    sid = ed.checks()["sections"][0]["steps"][0]["id"]
    ed.save_check(sid, "ok", "")
    (tmp_path / "in-game-checks.md").write_text(MD.replace("First step", "First step changed"), encoding="utf-8")
    st = ed.checks()["sections"][0]["steps"][0]
    assert st["result"] == "ok" and st["stale"]


def test_save_check_refusals(tmp_path):
    ed = _checks_dir(tmp_path)
    sid = ed.checks()["sections"][0]["steps"][0]["id"]
    with pytest.raises(RecipeError, match="ok, not ok or empty"):
        ed.save_check(sid, "maybe", "")
    with pytest.raises(RecipeError, match="no step"):
        ed.save_check("nope#1", "ok", "")
    with pytest.raises(RecipeError, match="at most"):
        ed.save_check(sid, "ok", "x" * 2001)


def test_no_checks_file(tmp_path):
    proj = tmp_path / "a" / "b" / "c" / "d" / "p"
    proj.mkdir(parents=True)
    (tmp_path / "in-game-checks.md").write_text(MD, encoding="utf-8")     # five folders up: too far
    ed = _Ed(str(proj))
    assert ed.checks()["file"] is None
    with pytest.raises(RecipeError, match="no in-game-checks.md"):
        ed.save_check("x#1", "ok", "")


def test_routes_are_on_the_server():
    assert {"checks", "game_log"} <= set(server.GET)
    assert "save_check" in server.POST and "save_check" in server.NOT_RECORDED


def test_game_watch_reads_the_log_once_the_game_closed(tmp_path):
    ed = _Ed(str(tmp_path))
    assert ed.game_log() == {"state": "none"}
    since = datetime.datetime(2026, 11, 14, 20, 5)
    got = {}

    def read(mod_id, names, since=None):
        got.update(mod=mod_id, names=names, since=since)
        return {"summary": "fine"}
    ed._watch_game("gate_pack", ["gate_conscripts"], since, wait=lambda: "closed", read=read).join(5)
    assert ed.game_log() == {"state": "done", "mod": "gate_pack", "since": "2026-11-14 20:05",
                             "report": {"summary": "fine"}}
    assert got == {"mod": "gate_pack", "names": ["gate_conscripts"], "since": since}
    ed._watch_game("gate_pack", [], since, wait=lambda: "never started", read=read).join(5)
    assert ed.game_log()["state"] == "never started"

    def boom():
        raise OSError("tasklist gone")
    ed._watch_game("gate_pack", [], since, wait=boom, read=read).join(5)
    assert ed.game_log()["state"] == "failed" and "tasklist gone" in ed.game_log()["error"]
