from coh2mod import fingerprint
from coh2mod.launcher import mods


def _mod(game, mid, name="N", version="1"):
    d = game / "ModLoader" / "mods" / mid
    (d / "Archives").mkdir(parents=True)
    (d / "mod.ini").write_text(f"[mod]\nid = {mid}\nname = {name}\nversion = {version}\n\n"
                               "[attrib:common]\narchive = Archives\\X\n", encoding="utf-8")
    (d / "Archives" / "X.sga").write_bytes(b"sga")
    return d


def test_list_mods(tmp_path):
    game = tmp_path / "Company of Heroes 2"
    _mod(game, "zeta", "Zeta Mod", "2")
    d = _mod(game, "alpha", "Alpha", "1.5")
    (game / "ModLoader" / "mods" / "notamod").mkdir()           # no mod.ini: skipped
    rows = mods.list_mods(str(game))
    assert [r["id"] for r in rows] == ["alpha", "zeta"]
    assert rows[0] == {"id": "alpha", "name": "Alpha", "version": "1.5",
                       "fingerprint": fingerprint.folder(str(d))[0], "files": 2}


def test_id_is_folder_name(tmp_path):
    game = tmp_path / "g"
    d = _mod(game, "folder_id")
    (d / "mod.ini").write_text("[mod]\nid = other\nname = X\n", encoding="utf-8")
    assert mods.list_mods(str(game))[0]["id"] == "folder_id"   # -usemod takes the folder name


def test_no_modloader_folder(tmp_path):
    assert mods.list_mods(str(tmp_path)) == []


def test_mod_ini_without_name_uses_id(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "mod.ini").write_text("[mod]\nid = m\n", encoding="utf-8")
    assert mods.read_mod_ini(str(d / "mod.ini")) == {"id": "m", "name": "m", "version": ""}


def test_mod_ini_bom_and_odd_lines(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "mod.ini").write_bytes(b"\xef\xbb\xbf;; c\r\n[mod]\r\nid = m\r\nname = M %d\r\n[mod]\r\nversion = 2\r\n")
    assert mods.read_mod_ini(str(d / "mod.ini")) == {"id": "m", "name": "M %d", "version": "2"}


def test_running_checks_exist():
    assert isinstance(mods.game_running(), bool) and isinstance(mods.wb_running(), bool)
