"""coh2mod.fingerprint = byte-equal twin of mod_fingerprint.c (loader same-mods check) and tools\\mod_fingerprint.py."""
import os
import re
import sys

import pytest

from coh2mod import fingerprint

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tools")


def test_fnv_vectors_from_c():          # tests/test_fingerprint.c hash_str vectors
    assert fingerprint.fnv(b"") == 0xcbf29ce484222325
    assert fingerprint.fnv(b"a") == 0xaf63dc4c8601ec8c
    assert fingerprint.fnv(b"foobar") == 0x85944171f73967e8


def _mk(root, files):
    for rel, data in files.items():
        p = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)


def test_case_and_slash_do_not_matter_content_does(tmp_path):
    a, b, c = (str(tmp_path / n) for n in "abc")
    _mk(a, {"mod.ini": b"x=1", "Archives/A.sga": b"data"})
    _mk(b, {"MOD.INI": b"x=1", "archives/a.sga": b"data"})
    _mk(c, {"mod.ini": b"x=2", "Archives/A.sga": b"data"})
    assert fingerprint.folder(a) == fingerprint.folder(b) != fingerprint.folder(c)


def test_equals_tools_twin(tmp_path):
    sys.path.insert(0, TOOLS)
    try:
        import mod_fingerprint
    finally:
        sys.path.remove(TOOLS)
    root = str(tmp_path / "m")
    _mk(root, {"mod.ini": b"[mod]\nid = m\n", "Archives/B.sga": b"1", "Locale/English/x.ucs": b"\xff\xfe"})
    assert fingerprint.folder(root) == mod_fingerprint.fingerprint(root)


def test_equals_loader_log(game):
    """Control against the real loader: the last '-usemod <id>' in modloader.log and its '[FP]' line, when that mod
    folder still exists and is unchanged since (read-only)."""
    log = os.path.join(game, "ModLoader", "modloader.log")
    if not os.path.isfile(log):
        pytest.skip("no modloader.log")
    with open(log, encoding="utf-8", errors="replace") as f:
        text = f.read()
    pairs = re.findall(r"\[INIT\] -usemod (\S+)\s*\n(?:.*\n)*?.*\[FP\] mod fingerprint ([0-9a-f]{16}) \((\d+) files", text)
    if not pairs:
        pytest.skip("no [FP] line in modloader.log")
    mod, fp, n = pairs[-1]
    root = os.path.join(game, "ModLoader", "mods", mod)
    if not os.path.isdir(root):
        pytest.skip(f"last logged mod {mod} no longer installed")
    assert fingerprint.folder(root) == (fp, int(n))
