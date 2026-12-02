import configparser
import json
import os

import pytest

from coh2mod.errors import RecipeError
from coh2mod.launcher import api, install, server


def _game(tmp_path):
    g = tmp_path / "Company of Heroes 2"
    (g / "ModLoader" / "mods" / "cheap").mkdir(parents=True)
    (g / "RelicCoH2.exe").write_bytes(b"MZ")
    (g / "ModLoader" / "mods" / "cheap" / "mod.ini").write_text("[mod]\nid = cheap\nversion = 3\n")
    (g / "ModLoader" / "modloader.ini").write_bytes(b"[network]\nserver = 127.0.0.1\n")
    return g


def _la(tmp_path, **deps):
    base = {"find": lambda: None, "ips": lambda: [{"ip": "26.1.2.3", "adapter": "Radmin VPN"}],
            "game_running": lambda: False}
    base.update(deps)
    return api.Launcher(ini=str(tmp_path / "coh2mod.ini"), here=str(tmp_path / "nopkg"), deps=base)


def _play_dirs(tmp_path):
    srv, bs = tmp_path / "srv", tmp_path / "bs"
    (srv / "resources" / "certificates").mkdir(parents=True)
    bs.mkdir()
    (srv / "server.exe").write_bytes(b"")
    (bs / "BattleServer.exe").write_bytes(b"")
    (srv / "resources" / "certificates" / "selfsigned_cert.pem").write_bytes(b"cert")
    cp = configparser.ConfigParser()
    cp.read(tmp_path / "coh2mod.ini")
    cp["play"] = {"server": str(srv), "battleserver": str(bs)}
    with open(tmp_path / "coh2mod.ini", "w") as f:
        cp.write(f)
    return str(srv), str(bs)


def test_state_without_game(tmp_path):
    st = _la(tmp_path).state()
    assert st["game"] is None and st["mods"] == [] and st["package"] is None and st["host"] is None


def test_state_uses_found_game_without_storing(tmp_path):
    g = _game(tmp_path)
    la = _la(tmp_path, find=lambda: str(g))
    assert la.state()["game"] == str(g)
    assert not (tmp_path / "coh2mod.ini").exists()


def test_set_game_remembers_and_lists_mods(tmp_path):
    g = _game(tmp_path)
    la = _la(tmp_path)
    la.set_game(str(g))
    st = la.state()
    assert st["game"] == str(g) and [m["id"] for m in st["mods"]] == ["cheap"]
    assert st["loader"] == {"installed": False, "sha256": None, "same": None}
    cp = configparser.ConfigParser()
    cp.read(tmp_path / "coh2mod.ini")
    assert cp.get("launcher", "game") == str(g)


def test_set_game_bad_folder(tmp_path):
    with pytest.raises(RecipeError, match="RelicCoH2.exe"):
        _la(tmp_path).set_game(str(tmp_path))


def test_host_box_only_with_play_dirs(tmp_path):
    g = _game(tmp_path)
    la = _la(tmp_path)
    la.set_game(str(g))
    assert la.state()["host"] is None
    _play_dirs(tmp_path)
    h = la.state()["host"]
    assert h["ips"] == [{"ip": "26.1.2.3", "adapter": "Radmin VPN"}] and h["ip"] is None
    assert len(h["cert_short"]) == 16 and "LocalSubnet" in h["firewall"]


def test_host_ip_must_be_listed(tmp_path):
    g = _game(tmp_path)
    _play_dirs(tmp_path)
    la = _la(tmp_path, apply_config=lambda *a: pytest.fail("config.toml touched"))
    la.set_game(str(g))
    with pytest.raises(RecipeError, match="9.9.9.9"):
        la.host("9.9.9.9", "cheap")


def test_host_restart_needed_does_not_start(tmp_path):
    g = _game(tmp_path)
    srv, bs = _play_dirs(tmp_path)
    seen = []
    la = _la(tmp_path, apply_config=lambda s, ip: seen.append(("apply", s, ip)) or {"changed": True, "backup": None},
             needs_restart=lambda changed: True, host_start=lambda *a: pytest.fail("started"))
    la.set_game(str(g))
    assert la.host("26.1.2.3", "cheap") == {"restart": True}
    assert seen == [("apply", srv, "26.1.2.3")] and la.state()["host"]["ip"] == "26.1.2.3"


def test_host_starts_and_gives_friend_text(tmp_path):
    g = _game(tmp_path)
    srv, bs = _play_dirs(tmp_path)
    seen = []
    la = _la(tmp_path, apply_config=lambda s, ip: {"changed": False, "backup": None},
             needs_restart=lambda changed: False, host_start=lambda *a: seen.append(a))
    la.set_game(str(g))
    res = la.host("26.1.2.3", "cheap")
    assert seen == [(str(g), "cheap", srv, bs)]
    assert res["started"] is True and "Join IP: 26.1.2.3" in res["friend"] and "Mod: cheap 3" in res["friend"]


def test_restart_server_uses_play_dirs(tmp_path):
    g = _game(tmp_path)
    srv, _ = _play_dirs(tmp_path)
    seen = []
    la = _la(tmp_path, restart=lambda s: seen.append(s))
    la.set_game(str(g))
    la.restart_server()
    assert seen == [srv]


def test_join_new_cert_asks_first(tmp_path):
    g = _game(tmp_path)
    la = _la(tmp_path, peek=lambda game, ip: {"ip": ip, "cert_sha": "cd" * 32, "known": False},
             join=lambda *a, **k: pytest.fail("joined before the player compared the hash"))
    la.set_game(str(g))
    assert la.join("26.1.2.3", "cheap") == {"confirm_cert": "cd" * 8, "cert_sha": "cd" * 32}


def test_join_known_cert_goes_straight(tmp_path):
    g = _game(tmp_path)
    seen = []
    la = _la(tmp_path, peek=lambda game, ip: {"ip": ip, "cert_sha": "cd" * 32, "known": True},
             join=lambda game, ip, mod, expect_sha=None: seen.append(expect_sha) or {"cert": "c", "cert_sha": "cd" * 32})
    la.set_game(str(g))
    assert la.join("26.1.2.3", "cheap")["cert_short"] == "cd" * 8 and seen == ["cd" * 32]


def test_join_remembers_ip(tmp_path):
    g = _game(tmp_path)
    seen = []
    la = _la(tmp_path, join=lambda game, ip, mod, expect_sha=None: seen.append((game, ip, mod, expect_sha))
             or {"cert": "c", "cert_sha": "ab" * 32}, peek=lambda *a: pytest.fail("peeked with a confirmed hash"))
    la.set_game(str(g))
    res = la.join(" 26.1.2.3 ", "cheap", "ab" * 32)
    assert seen == [(str(g), "26.1.2.3", "cheap", "ab" * 32)] and res["cert_short"] == "abababababababab"
    assert la.state()["join_ip"] == "26.1.2.3"


def test_join_unknown_mod(tmp_path):
    g = _game(tmp_path)
    la = _la(tmp_path, join=lambda *a, **k: None, peek=lambda *a: None)
    la.set_game(str(g))
    with pytest.raises(RecipeError, match="nope"):
        la.join("26.1.2.3", "nope")


def test_join_bad_ip_before_network(tmp_path):
    g = _game(tmp_path)
    la = _la(tmp_path, peek=lambda *a: pytest.fail("network"))
    la.set_game(str(g))
    with pytest.raises(RecipeError, match="not an IP"):
        la.join("abc", "cheap")


def test_install_needs_package(tmp_path):
    g = _game(tmp_path)
    la = _la(tmp_path)
    la.set_game(str(g))
    with pytest.raises(RecipeError, match="package"):
        la.install(False)


def test_install_confirm_is_a_result(tmp_path):
    g = _game(tmp_path)
    (tmp_path / "nopkg").mkdir()
    (tmp_path / "nopkg" / "package.json").write_text(json.dumps({"mod": "cheap"}))
    calls = []

    def fake(here, game, replace=False):
        calls.append(replace)
        if not replace:
            raise install.NeedsConfirm("mod cheap is already installed with other files - replace it?")
        return {"mod": "cheap", "backup": None, "created_ini": False, "replaced": True}
    la = _la(tmp_path, install=fake)
    la.set_game(str(g))
    assert la.install(False) == {"confirm": "mod cheap is already installed with other files - replace it?"}
    assert la.install(True)["replaced"] is True and calls == [False, True]


def test_pack_goes_to_desktop(tmp_path, monkeypatch):
    g = _game(tmp_path)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "me"))
    seen = []
    la = _la(tmp_path, pack=lambda game, mod, out, ldir: seen.append((game, mod, out)) or {"zip": "z", "package": {}})
    la.set_game(str(g))
    assert la.pack("cheap") == {"zip": "z", "package": {}}
    assert seen == [(str(g), "cheap", os.path.join(str(tmp_path / "me"), "Desktop"))]


def test_routes():
    assert set(server.POST) == {"set_game", "pack", "install", "host", "restart_server", "join"}
    assert set(server.GET) == {"state"}


def test_host_refused_while_game_runs(tmp_path):
    """Review (Task 8): like Join / Install - the running game would ignore the ini, -applaunch only focuses it."""
    g = _game(tmp_path)
    _play_dirs(tmp_path)
    la = _la(tmp_path, game_running=lambda: True, apply_config=lambda *a: pytest.fail("config.toml touched"))
    la.set_game(str(g))
    with pytest.raises(RecipeError, match="close the game"):
        la.host("26.1.2.3", "cheap")
