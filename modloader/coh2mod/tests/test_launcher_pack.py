import json
import os
import zipfile

import pytest

from coh2mod import VERSION, fingerprint
from coh2mod.errors import RecipeError
from coh2mod.launcher import gamefind, pack


@pytest.fixture
def setup(tmp_path):
    game = tmp_path / "Company of Heroes 2"
    d = game / "ModLoader" / "mods" / "cheap"
    (d / "Archives").mkdir(parents=True)
    (d / "mod.ini").write_text("[mod]\nid = cheap\nname = Cheap\nversion = 3\n", encoding="utf-8")
    (d / "Archives" / "A.sga").write_bytes(b"x" * 100)
    (game / "version.dll").write_bytes(b"loader")
    lz = tmp_path / "dist" / "coh2mod"
    (lz / "_internal").mkdir(parents=True)
    (lz / "coh2mod.exe").write_bytes(b"MZexe")
    (lz / "_internal" / "python314.dll").write_bytes(b"py")
    return game, lz, tmp_path / "out dir"


def test_pack_layout_and_package(setup):
    game, lz, out = setup
    res = pack.pack(str(game), "cheap", str(out), str(lz), running=lambda: None)
    assert os.path.basename(res["zip"]) == "cheap-3-player.zip"
    with zipfile.ZipFile(res["zip"]) as z:
        names = set(z.namelist())
        pj = json.loads(z.read("CoH2 Mod Launcher/package.json"))
        readme = z.read("CoH2 Mod Launcher/README.txt").decode("utf-8")
    assert names == {"CoH2 Mod Launcher/coh2mod/coh2mod.exe", "CoH2 Mod Launcher/coh2mod/_internal/python314.dll",
                     "CoH2 Mod Launcher/loader/version.dll", "CoH2 Mod Launcher/mods/cheap/mod.ini",
                     "CoH2 Mod Launcher/mods/cheap/Archives/A.sga", "CoH2 Mod Launcher/package.json",
                     "CoH2 Mod Launcher/README.txt"}
    assert pj == {"format": 1, "mod": "cheap", "version": "3",
                  "fingerprint": fingerprint.folder(str(game / "ModLoader" / "mods" / "cheap"))[0], "files": 2,
                  "version_dll_sha256": gamefind.sha256(str(game / "version.dll")), "launcher_version": VERSION}
    assert pj["fingerprint"] in readme and res["package"] == pj
    assert not [f for f in os.listdir(out) if f.endswith(".part")]


def test_refused_while_game_runs(setup):
    game, lz, out = setup
    with pytest.raises(RecipeError, match="close the game"):
        pack.pack(str(game), "cheap", str(out), str(lz), running=lambda: "the game")
    assert not out.exists()


def test_refused_without_frozen_launcher(setup, tmp_path):
    game, _, out = setup
    with pytest.raises(RecipeError, match="freeze"):
        pack.pack(str(game), "cheap", str(out), str(tmp_path / "nothing"), running=lambda: None)


def test_refused_without_loader(setup):
    game, lz, out = setup
    os.remove(game / "version.dll")
    with pytest.raises(RecipeError, match="version.dll"):
        pack.pack(str(game), "cheap", str(out), str(lz), running=lambda: None)


def test_unknown_mod(setup):
    game, lz, out = setup
    with pytest.raises(RecipeError, match="nope"):
        pack.pack(str(game), "nope", str(out), str(lz), running=lambda: None)


def test_launcher_dir_never_inside_the_zip_target(setup):
    """Packing into the launcher's own folder would zip the zip being written."""
    game, lz, _ = setup
    with pytest.raises(RecipeError, match="launcher folder"):
        pack.pack(str(game), "cheap", str(lz), str(lz), running=lambda: None)


def test_launcher_dir_source_and_frozen(tmp_path):
    assert pack.launcher_dir(frozen=False, modloader=str(tmp_path)) == \
        os.path.join(str(tmp_path), "build", "pyinstaller", "dist", "coh2mod")
    assert pack.launcher_dir(frozen=True, exe=str(tmp_path / "x" / "coh2mod.exe")) == str(tmp_path / "x")
