import os

from coh2mod import cli, preview

BAL = '[unit.conscript_soldier_mp]\ncost = { manpower = 20 }\n'


def test_launch_starts_wb_with_usemod(tmp_path):
    started = []
    argv = preview.launch(str(tmp_path), "mymod", run=lambda a, cwd: started.append((a, cwd)))
    assert argv == [os.path.join(str(tmp_path), "WorldBuilder_CoH_2.exe"), "-usemod", "mymod"]
    assert started == [(argv, str(tmp_path))]


def test_preview_builds_then_launches(make_project, game, monkeypatch, tmp_path):
    d = make_project(BAL)
    calls = []
    monkeypatch.setattr(preview, "wb_running", lambda: False)
    monkeypatch.setattr(preview, "launch", lambda g, m, run=None: calls.append((g, m)) or [])
    assert cli.main(["preview", d, "--game", game, "--out", str(tmp_path / "mods")]) == 0
    assert calls == [(game, "testmod")]
    assert os.path.isfile(os.path.join(str(tmp_path / "mods"), "testmod", "mod.ini"))


def test_preview_refuses_when_wb_open(make_project, game, monkeypatch, capsys, tmp_path):
    # Review Focus 4
    d = make_project(BAL)
    monkeypatch.setattr(preview, "wb_running", lambda: True)
    monkeypatch.setattr(preview, "launch", lambda *a, **k: 1 / 0)
    assert cli.main(["preview", d, "--game", game, "--out", str(tmp_path / "mods")]) == 1
    assert "WorldBuilder is open" in capsys.readouterr().err
    assert not os.path.exists(os.path.join(str(tmp_path / "mods"), "testmod"))
