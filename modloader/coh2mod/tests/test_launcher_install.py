import json
import os

import pytest

from coh2mod import fingerprint
from coh2mod.errors import RecipeError
from coh2mod.launcher import gamefind, install, loaderini


def _package(tmp_path, dll=b"ourloader", files=None):
    here = tmp_path / "Desktop" / "CoH2 Mod Launcher"
    mod = here / "mods" / "cheap"
    mod.mkdir(parents=True)
    for rel, data in (files or {"mod.ini": b"[mod]\nid = cheap\nversion = 3\n", "Archives/A.sga": b"abc"}).items():
        (mod / rel).parent.mkdir(parents=True, exist_ok=True)
        (mod / rel).write_bytes(data)
    (here / "loader").mkdir()
    (here / "loader" / "version.dll").write_bytes(dll)
    fp, n = fingerprint.folder(str(mod))
    (here / "package.json").write_text(json.dumps({
        "format": 1, "mod": "cheap", "version": "3", "fingerprint": fp, "files": n,
        "version_dll_sha256": gamefind.sha256(str(here / "loader" / "version.dll")), "launcher_version": "0.9.0"}))
    game = tmp_path / "Company of Heroes 2"
    game.mkdir()
    (game / "RelicCoH2.exe").write_bytes(b"MZ")
    return str(here), game


def test_fresh_install(tmp_path):
    here, game = _package(tmp_path)
    res = install.install(here, str(game), running=lambda: False, today="20261008")
    assert res == {"mod": "cheap", "backup": None, "created_ini": True, "replaced": False}
    assert (game / "version.dll").read_bytes() == b"ourloader"
    assert loaderini.get_server(str(game / "ModLoader" / "modloader.ini")) == "127.0.0.1"
    assert (game / "ModLoader" / "trusted").is_dir()
    assert (game / "ModLoader" / "mods" / "cheap" / "Archives" / "A.sga").read_bytes() == b"abc"


def test_foreign_dll_backed_up(tmp_path):
    here, game = _package(tmp_path)
    (game / "version.dll").write_bytes(b"someone else's")
    res = install.install(here, str(game), running=lambda: False, today="20261008")
    assert res["backup"] == "version.dll.bak-20261008"
    assert (game / "version.dll.bak-20261008").read_bytes() == b"someone else's"
    assert (game / "version.dll").read_bytes() == b"ourloader"


def test_backup_name_taken(tmp_path):
    here, game = _package(tmp_path)
    (game / "version.dll").write_bytes(b"foreign 2")
    (game / "version.dll.bak-20261008").write_bytes(b"foreign 1")
    res = install.install(here, str(game), running=lambda: False, today="20261008")
    assert res["backup"] == "version.dll.bak-20261008-2"
    assert (game / "version.dll.bak-20261008").read_bytes() == b"foreign 1"


def test_existing_ini_kept(tmp_path):
    here, game = _package(tmp_path)
    (game / "ModLoader").mkdir()
    (game / "ModLoader" / "modloader.ini").write_bytes(b"[network]\nserver = 26.9.9.9\n[debug]\ntrace_sig = 1\n")
    res = install.install(here, str(game), running=lambda: False)
    assert res["created_ini"] is False
    assert (game / "ModLoader" / "modloader.ini").read_bytes() == b"[network]\nserver = 26.9.9.9\n[debug]\ntrace_sig = 1\n"


def test_existing_mod_other_files_asks(tmp_path):
    here, game = _package(tmp_path)
    old = game / "ModLoader" / "mods" / "cheap"
    old.mkdir(parents=True)
    (old / "mod.ini").write_bytes(b"old")
    (old / "stale.txt").write_bytes(b"stale")
    with pytest.raises(install.NeedsConfirm, match="cheap"):
        install.install(here, str(game), running=lambda: False)
    assert (old / "mod.ini").read_bytes() == b"old"
    assert not (game / "version.dll").exists()           # nothing written before the question
    res = install.install(here, str(game), replace=True, running=lambda: False)
    assert res["replaced"] is True and (old / "Archives" / "A.sga").read_bytes() == b"abc"
    assert not os.path.exists(old / "stale.txt")


def test_install_twice_same_files(tmp_path):
    here, game = _package(tmp_path)
    install.install(here, str(game), running=lambda: False)
    res = install.install(here, str(game), running=lambda: False)
    assert res == {"mod": "cheap", "backup": None, "created_ini": False, "replaced": False}
    assert not [f for f in os.listdir(game) if f.startswith("version.dll.bak")]


def test_install_refused_while_game_runs(tmp_path):
    here, game = _package(tmp_path)
    with pytest.raises(RecipeError, match="close the game"):
        install.install(here, str(game), running=lambda: True)
    assert sorted(os.listdir(game)) == ["RelicCoH2.exe"]


def test_fingerprint_mismatch_is_error(tmp_path):
    here, game = _package(tmp_path)
    with open(os.path.join(here, "mods", "cheap", "Archives", "A.sga"), "ab") as f:
        f.write(b"!")
    with pytest.raises(RecipeError, match="fingerprint"):
        install.install(here, str(game), running=lambda: False)
    assert sorted(os.listdir(game)) == ["RelicCoH2.exe"]


def test_not_a_game_folder(tmp_path):
    here, game = _package(tmp_path)
    os.remove(game / "RelicCoH2.exe")
    with pytest.raises(RecipeError, match="RelicCoH2.exe"):
        install.install(here, str(game), running=lambda: False)


def test_bad_mod_id_in_package_refused(tmp_path):
    here, game = _package(tmp_path)
    pj = json.load(open(os.path.join(here, "package.json")))
    for bad in ("..\\..\\x", "a/b", "", "C:x"):
        pj["mod"] = bad
        with open(os.path.join(here, "package.json"), "w") as f:
            json.dump(pj, f)
        with pytest.raises(RecipeError, match="mod id"):
            install.install(here, str(game), running=lambda: False)


def test_read_package(tmp_path):
    here, _ = _package(tmp_path)
    assert install.read_package(here)["mod"] == "cheap"
    assert install.read_package(str(tmp_path)) is None


def test_package_json_missing_key_is_user_error(tmp_path):
    """Adversarial review: a damaged package.json is the player's zip, not a launcher bug (no KeyError -> 500)."""
    here, game = _package(tmp_path)
    for drop in ("fingerprint", "version_dll_sha256"):
        pj = json.load(open(os.path.join(here, "package.json")))
        del pj[drop]
        with open(os.path.join(here, "package.json"), "w") as f:
            json.dump(pj, f)
        with pytest.raises(RecipeError, match="package.json"):
            install.install(here, str(game), running=lambda: False)
        _package(tmp_path / drop)                               # fresh package for the next round
        here = os.path.join(tmp_path, drop, "Desktop", "CoH2 Mod Launcher")
    with open(os.path.join(here, "package.json"), "w") as f:
        f.write("[1, 2]")
    with pytest.raises(RecipeError, match="package.json"):
        install.install(here, str(game), running=lambda: False)


def test_dll_copy_failure_leaves_no_half_file(tmp_path, monkeypatch):
    """Adversarial review: version.dll goes in through a .part file; a failed copy leaves no broken version.dll."""
    here, game = _package(tmp_path)
    real = install.shutil.copyfile

    def half(src, dst, *a, **k):
        with open(dst, "wb") as f:
            f.write(b"half")
        raise OSError("disk full")
    monkeypatch.setattr(install.shutil, "copyfile", half)
    with pytest.raises(OSError):
        install.install(here, str(game), running=lambda: False)
    assert not (game / "version.dll").exists()
    assert not [f for f in os.listdir(game) if f.endswith(".part")]
    monkeypatch.setattr(install.shutil, "copyfile", real)


def test_replace_failure_keeps_old_mod(tmp_path, monkeypatch):
    """Adversarial review: replace copies the new mod next to the old one first; a failed copy keeps the old mod."""
    here, game = _package(tmp_path)
    old = game / "ModLoader" / "mods" / "cheap"
    old.mkdir(parents=True)
    (old / "mod.ini").write_bytes(b"old")

    def broken(src, dst, *a, **k):
        os.makedirs(dst)
        raise OSError("disk full")
    monkeypatch.setattr(install.shutil, "copytree", broken)
    with pytest.raises(OSError):
        install.install(here, str(game), replace=True, running=lambda: False)
    assert sorted(os.listdir(old)) == ["mod.ini"] and (old / "mod.ini").read_bytes() == b"old"
    assert sorted(os.listdir(game / "ModLoader" / "mods")) == ["cheap"]
