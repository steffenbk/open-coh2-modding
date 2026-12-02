"""Plan 2026-11-11 Task 7: packaging/release.py (one release command) and `coh2mod --version`."""
import importlib.util
import os
import re
import shutil

import pytest

import coh2mod
from coh2mod import cli

PACKAGING = os.path.join(os.path.dirname(__file__), "..", "..", "packaging")
MODLOADER = os.path.dirname(os.path.abspath(PACKAGING))


@pytest.fixture(scope="module")
def rel():
    spec = importlib.util.spec_from_file_location("coh2_release", os.path.join(PACKAGING, "release.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0 and capsys.readouterr().out.strip() == coh2mod.VERSION


def copies(rel, tmp_path):
    e, a = tmp_path / "engine_init.py", tmp_path / "addon_init.py"
    shutil.copyfile(rel.ENGINE_INIT, e)
    shutil.copyfile(rel.ADDON_INIT, a)
    return str(e), str(a)


def test_current_versions_match_the_real_files(rel):
    assert rel.current_versions() == (coh2mod.VERSION, coh2mod.VERSION)


def test_write_version_changes_both_and_only_the_version(rel, tmp_path):
    e, a = copies(rel, tmp_path)
    before = [open(p, "rb").read() for p in (e, a)]
    old = rel.parse_version(coh2mod.VERSION)
    new = f"{old[0]}.{old[1]}.{old[2] + 1}"
    assert rel.write_version(new, e, a) is True
    assert rel.current_versions(e, a) == (new, new)
    for p, b in zip((e, a), before):
        after = open(p, "rb").read()
        assert len(after.splitlines()) == len(b.splitlines())
        changed = [i for i, (x, y) in enumerate(zip(b.splitlines(), after.splitlines())) if x != y]
        assert len(changed) == 1                                   # one line, same line endings
        assert after.count(b"\r\n") == b.count(b"\r\n")


def test_write_version_refuses_older_and_bad_and_skips_equal(rel, tmp_path):
    e, a = copies(rel, tmp_path)
    with pytest.raises(rel.Refused, match="older"):
        rel.write_version("0.0.1", e, a)
    with pytest.raises(rel.Refused, match="look like"):
        rel.write_version("1.2", e, a)
    assert rel.write_version(coh2mod.VERSION, e, a) is False


def test_write_version_refuses_when_the_two_disagree(rel, tmp_path):
    e, a = copies(rel, tmp_path)
    t = open(e, encoding="utf-8").read()
    open(e, "w", encoding="utf-8", newline="").write(re.sub(r'VERSION = "[^"]+"', 'VERSION = "0.0.0"', t, count=1))
    with pytest.raises(rel.Refused, match="fix by hand"):
        rel.write_version("9.9.9", e, a)
    assert rel.current_versions(e, a)[1] == coh2mod.VERSION         # nothing written


def test_running_suites(rel):
    procs = [(1, r"python -m pytest coh2mod/tests -q -n 12"), (2, "python -m coh2mod editor"), (3, ""),
             (os.getpid(), "python -m pytest me")]
    assert rel.running_suites(procs) == [r"python -m pytest coh2mod/tests -q -n 12"]


def test_suite_result_reads_failures_and_summary(rel):
    out = ("....F.\n=========== short test summary info ===========\n"
           "FAILED coh2mod/tests/test_examples.py::test_eliteconscripts_matches_old - FileNotFoundError\n"
           "ERROR coh2mod/tests/test_x.py::test_y - boom\n"
           "== 2 failed, 1241 passed, 23 skipped in 65.12s (0:01:05) ==\n")
    failed, summary = rel.suite_result(out)
    assert failed == ["coh2mod/tests/test_examples.py::test_eliteconscripts_matches_old",
                      "coh2mod/tests/test_x.py::test_y"]
    assert summary.startswith("2 failed, 1241 passed")


def test_known_failures_name_real_tests(rel):
    for node in rel.KNOWN_FAILURES:
        path, name = node.split("::")
        name = name.split("[")[0]
        assert f"def {name}(" in open(os.path.join(MODLOADER, path), encoding="utf-8").read(), node


def test_old_zips_sorts_by_version_number(rel, tmp_path):
    for v in ["0.9.9", "0.10.2", "0.10.10", "0.10.24", "0.10.3"]:
        (tmp_path / f"coh2_tools-{v}.zip").write_bytes(b"x")
    (tmp_path / "modloader.ini").write_text("")
    assert [os.path.basename(p) for p in rel.old_zips(str(tmp_path))] == ["coh2_tools-0.9.9.zip",
                                                                         "coh2_tools-0.10.2.zip"]
    assert rel.old_zips(str(tmp_path / "none")) == []


def test_offer_delete_asks_first(rel, tmp_path):
    paths = []
    for v in ["0.1.0", "0.2.0"]:
        p = tmp_path / f"coh2_tools-{v}.zip"
        p.write_bytes(b"x" * 10)
        paths.append(str(p))
    assert rel.offer_delete(paths, ask=lambda _: "") .startswith("kept 2")
    assert all(os.path.exists(p) for p in paths)
    assert rel.offer_delete(paths, ask=lambda _: "y").startswith("deleted 2")
    assert not any(os.path.exists(p) for p in paths)
    assert rel.offer_delete([], ask=lambda _: "y") == "no old zips"


def test_main_stops_when_a_suite_runs(rel, monkeypatch, capsys):
    monkeypatch.setattr(rel, "_processes", lambda: [(1, "python -m pytest coh2mod/tests")])
    monkeypatch.setattr(rel, "write_version", lambda *a: pytest.fail("must not write"))
    assert rel.main([coh2mod.VERSION]) == 1
    assert "suite is running" in capsys.readouterr().out
