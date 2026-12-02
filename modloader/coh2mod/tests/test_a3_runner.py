"""A3 Task 4: engine.Job runs the engine in a thread for the panel's buttons (no bpy, plain pytest)."""
import time

from coh2mod.tests.test_addon_engine import fake, load_engine


def wait(job, limit=30):
    seen, t0 = [], time.time()
    while not job.done:
        seen += job.poll()
        assert time.time() - t0 < limit
        time.sleep(0.05)
    return seen + job.poll()


def test_job_streams_lines_and_ends_with_the_result(tmp_path):
    engine = load_engine()
    cmd = fake(tmp_path, 'import json,time\n'
                         'print(json.dumps({"type":"progress","msg":"one","where":None}), flush=True)\n'
                         'time.sleep(0.5)\n'
                         'print(json.dumps({"type":"result","msg":"done","where":None}), flush=True)\n')
    job = engine.Job(cmd, ["catalog"])
    assert not job.done                         # returns at once; the engine is still running
    seen = wait(job)
    assert [x["msg"] for x in seen] == ["one", "done"]
    assert job.result.code == 0 and job.result.result["msg"] == "done"


def test_job_with_a_missing_engine_ends_with_an_error(tmp_path):
    engine = load_engine()
    job = engine.Job(f'"{tmp_path / "nope.exe"}"', ["catalog"])
    wait(job)
    assert job.result.code == 2 and "cannot start the engine" in job.result.errors[0]["msg"]


def test_job_never_hangs_when_run_raises(tmp_path, monkeypatch):
    engine = load_engine()
    monkeypatch.setattr(engine, "run", lambda cmd, args, on_line=None: 1 / 0)
    job = engine.Job("x", [])
    wait(job)
    assert job.result.code == 2 and "could not be run" in job.result.errors[0]["msg"]
