"""The add-on's engine runner has no bpy import, so plain pytest can test it."""
import importlib.util
import os
import sys

ADDON = os.path.join(os.path.dirname(__file__), "..", "..", "blender_addon", "coh2_tools")


def load_engine():
    spec = importlib.util.spec_from_file_location("coh2_engine", os.path.join(ADDON, "engine.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake(tmp_path, body):
    p = tmp_path / "fake_engine.py"
    p.write_text(body, encoding="utf-8")
    return f'"{sys.executable}" "{p}"'


def test_run_reads_json_lines(tmp_path):
    engine = load_engine()
    cmd = fake(tmp_path, 'import json,sys\nassert sys.argv[-1] == "--json"\n'
                         'print(json.dumps({"type":"progress","msg":"a","where":None}))\n'
                         'print("not json")\n'
                         'print(json.dumps({"type":"warning","msg":"w","where":"Hat"}))\n'
                         'print(json.dumps({"type":"result","msg":"ok","where":None,"rows":[1]}))\n')
    seen = []
    r = engine.run(cmd, ["catalog"], on_line=seen.append)
    assert r.code == 0 and r.result["rows"] == [1] and r.warnings[0]["where"] == "Hat"
    assert {"type": "progress", "msg": "not json", "where": None} in r.lines and len(seen) == 4


def test_crash_without_error_line_becomes_an_error(tmp_path):
    engine = load_engine()
    r = engine.run(fake(tmp_path, 'import sys\nprint("boom happened")\nsys.exit(3)\n'), [])
    assert r.code == 3 and r.errors and "boom happened" in r.errors[-1]["msg"]


def test_missing_engine_is_an_error_not_an_exception(tmp_path):
    engine = load_engine()
    r = engine.run(f'"{tmp_path / "nope.exe"}"', ["catalog"])
    assert r.code == 2 and "cannot start the engine" in r.errors[0]["msg"]
