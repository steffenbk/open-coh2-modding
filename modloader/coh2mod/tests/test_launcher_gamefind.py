import os

from coh2mod.launcher import gamefind

VDF = '''"libraryfolders"
{
\t"0"
\t{
\t\t"path"\t\t"%s"
\t\t"apps"
\t\t{
\t\t\t"228980"\t\t"1"
\t\t}
\t}
\t"1"
\t{
\t\t"path"\t\t"%s"
\t\t"apps"
\t\t{
\t\t\t"231430"\t\t"1"
\t\t}
\t}
}
'''


def _esc(p):
    return str(p).replace("\\", "\\\\")


def _steam(tmp_path, with_game=True):
    steam = tmp_path / "Steam"
    lib = tmp_path / "Steam Library 2"
    (steam / "steamapps").mkdir(parents=True)
    game = lib / "steamapps" / "common" / "Company of Heroes 2"
    if with_game:
        game.mkdir(parents=True)
        (game / "RelicCoH2.exe").write_bytes(b"MZ")
        (lib / "steamapps" / "appmanifest_231430.acf").write_text(
            '"AppState"\n{\n\t"appid"\t\t"231430"\n\t"installdir"\t\t"Company of Heroes 2"\n}\n')
    (steam / "steamapps" / "libraryfolders.vdf").write_text(VDF % (_esc(steam), _esc(lib)))
    return steam, game


def test_library_folders_unescapes():
    assert gamefind.library_folders(VDF % ("C:\\\\Steam", "G:\\\\Steam Lib")) == ["C:\\Steam", "G:\\Steam Lib"]


def test_find_in_second_library(tmp_path):
    steam, game = _steam(tmp_path)
    assert gamefind.find(steam_path=str(steam)) == str(game)


def test_find_none_when_missing(tmp_path):
    steam, _ = _steam(tmp_path, with_game=False)
    assert gamefind.find(steam_path=str(steam)) is None


def test_find_none_without_steam():
    assert gamefind.find(read_reg=lambda: None) is None


def test_find_from_registry_value_forward_slashes(tmp_path):
    steam, game = _steam(tmp_path)               # registry SteamPath looks like c:/program files (x86)/steam
    got = gamefind.find(read_reg=lambda: str(steam).replace("\\", "/"))
    assert os.path.normcase(got) == os.path.normcase(str(game))


def test_installdir_from_manifest(tmp_path):
    steam, game = _steam(tmp_path)
    other = game.parent / "CoH2 Other Name"
    os.rename(game, other)
    acf = game.parent.parent / "appmanifest_231430.acf"
    acf.write_text(acf.read_text().replace('"Company of Heroes 2"', '"CoH2 Other Name"'))
    assert gamefind.find(steam_path=str(steam)) == str(other)


def test_loader_state(tmp_path):
    g = tmp_path / "g"
    g.mkdir()
    assert gamefind.loader_state(str(g)) == {"installed": False, "sha256": None, "same": None}
    (g / "version.dll").write_bytes(b"dll")
    st = gamefind.loader_state(str(g), want_sha="00")
    assert st["installed"] and st["sha256"] == gamefind.sha256(str(g / "version.dll")) and st["same"] is False
    assert gamefind.loader_state(str(g), want_sha=st["sha256"])["same"] is True
