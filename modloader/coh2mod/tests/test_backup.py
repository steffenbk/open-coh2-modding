"""packaging/backup.py: skips rebuildable folders, keeps the newest N zips, never deletes other files."""
import datetime
import importlib.util
import os
import zipfile

_spec = importlib.util.spec_from_file_location(
    "backup", os.path.join(os.path.dirname(__file__), "..", "..", "packaging", "backup.py"))
backup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(backup)


def _put(root, rel, text="x"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def test_skips_rebuildable_folders_and_keeps_newest(tmp_path):
    src, dest = str(tmp_path / "src"), str(tmp_path / "bk")
    for rel in ("a.py", "docs/n.md", "projects/p/mod.toml", "m/dist/big.zip", "m/build/x.pyc",
                "m/.venv/lib.py", "m/__pycache__/c.pyc", "projects/p/.build/out.bin", "m/half.json.tmp"):
        _put(src, rel)
    _put(dest, "notes.txt")                                  # not ours: never deleted
    t0 = datetime.datetime(2026, 11, 17, 3, 0, 0)
    for i in range(4):
        out, n, size, old = backup.backup(src, dest, keep=2, now=t0 + datetime.timedelta(days=i))
    with zipfile.ZipFile(out) as z:
        assert sorted(z.namelist()) == ["a.py", "docs/n.md", "projects/p/mod.toml"]
    assert n == 3 and size > 0 and len(old) == 1
    assert sorted(os.listdir(dest)) == ["coh2-modding-20261119-030000.zip", "coh2-modding-20261120-030000.zip",
                                        "notes.txt"]


def test_refuses_same_drive_as_source(capsys):
    same = os.path.splitdrive(backup.ROOT)[0] + "\\coh2mod-backups-test"
    assert backup.main(["--dest", same]) == 2
    assert not os.path.exists(same)
    assert "same drive" in capsys.readouterr().err
