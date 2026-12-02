from coh2mod.launcher import loaderini


def test_only_server_line_changes(tmp_path):
    p = tmp_path / "modloader.ini"
    p.write_bytes(b";; c\n[network]\n;; Address\nserver = 127.0.0.2\n\n[debug]\nno_net_hook = 0\n")
    loaderini.set_server(str(p), "26.1.2.3")
    assert p.read_bytes() == b";; c\n[network]\n;; Address\nserver = 26.1.2.3\n\n[debug]\nno_net_hook = 0\n"
    assert loaderini.get_server(str(p)) == "26.1.2.3"


def test_server_line_crlf(tmp_path):
    p = tmp_path / "modloader.ini"
    p.write_bytes(b"[network]\r\nserver = 127.0.0.1\r\n[debug]\r\nx = 1\r\n")
    loaderini.set_server(str(p), "127.0.0.2")
    assert p.read_bytes() == b"[network]\r\nserver = 127.0.0.2\r\n[debug]\r\nx = 1\r\n"


def test_server_line_added_when_missing(tmp_path):
    p = tmp_path / "modloader.ini"
    p.write_bytes(b"[network]\n;; nothing\n[debug]\nx = 1\n")
    loaderini.set_server(str(p), "1.2.3.4")
    assert p.read_bytes() == b"[network]\nserver = 1.2.3.4\n;; nothing\n[debug]\nx = 1\n"
    q = tmp_path / "b.ini"
    q.write_bytes(b"[debug]\nx = 1")
    loaderini.set_server(str(q), "1.2.3.4")
    assert q.read_bytes() == b"[debug]\nx = 1\n[network]\nserver = 1.2.3.4\n"


def test_missing_file_is_made(tmp_path):
    p = tmp_path / "modloader.ini"
    loaderini.set_server(str(p), "1.2.3.4")
    assert loaderini.get_server(str(p)) == "1.2.3.4" and b"[debug]" in p.read_bytes()


def test_server_in_debug_section_not_touched(tmp_path):
    p = tmp_path / "modloader.ini"
    p.write_bytes(b"[debug]\nserver = keep\n[network]\nserver = 1.1.1.1\n")
    loaderini.set_server(str(p), "2.2.2.2")
    assert p.read_bytes() == b"[debug]\nserver = keep\n[network]\nserver = 2.2.2.2\n"


def test_real_game_ini_layout_kept(game, tmp_path):
    """The game's real modloader.ini (copied, read-only source): only the server line differs after a change."""
    import os
    import shutil
    src = os.path.join(game, "ModLoader", "modloader.ini")
    p = tmp_path / "modloader.ini"
    shutil.copy(src, p)
    before = p.read_bytes()
    loaderini.set_server(str(p), "26.1.2.3")
    after = p.read_bytes()
    diff = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
    assert len(before.splitlines()) == len(after.splitlines()) and len(diff) == 1
    assert diff[0][1].strip() == b"server = 26.1.2.3"


def test_fresh_has_server_127_0_0_1():
    assert "server = 127.0.0.1" in loaderini.FRESH
