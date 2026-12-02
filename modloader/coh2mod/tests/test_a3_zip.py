"""A3 Task 7: the add-on zip (packaging/make_zip.py): coh2_tools\\ + engine\\, no caches."""
import importlib.util
import os
import zipfile

import pytest

PACKAGING = os.path.join(os.path.dirname(__file__), "..", "..", "packaging")


def load_make_zip():
    spec = importlib.util.spec_from_file_location("coh2_make_zip", os.path.join(PACKAGING, "make_zip.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_engine(tmp_path):
    d = tmp_path / "engine_src"
    (d / "_internal").mkdir(parents=True)
    (d / "coh2mod.exe").write_bytes(b"MZ")
    (d / "_internal" / "python314.dll").write_bytes(b"x")
    return d


def test_zip_layout(tmp_path):
    mz = load_make_zip()
    path = mz.build_zip(engine=str(fake_engine(tmp_path)), out_dir=str(tmp_path / "out"))
    assert os.path.basename(path) == f"coh2_tools-{mz.version()}.zip"
    names = zipfile.ZipFile(path).namelist()
    assert "coh2_tools/__init__.py" in names and "coh2_tools/listener.py" in names
    assert "coh2_tools/engine/coh2mod.exe" in names and "coh2_tools/engine/_internal/python314.dll" in names
    assert not [n for n in names if "__pycache__" in n or n.endswith(".pyc")]
    assert all(n.startswith("coh2_tools/") for n in names)


def test_zip_refuses_without_an_engine(tmp_path):
    mz = load_make_zip()
    with pytest.raises(SystemExit) as e:
        mz.build_zip(engine=str(tmp_path / "none"), out_dir=str(tmp_path / "out"))
    assert "freeze.py" in str(e.value)
