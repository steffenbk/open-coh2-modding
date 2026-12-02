"""One release command (pipeline-improvements plan Task 7):
    python packaging\\release.py <new version>       e.g. 0.10.25
1. refuses while a test suite runs (the suite and the freeze share build\\ and caches);
2. writes the version in both places (coh2mod VERSION, add-on bl_info);
3. freezes the engine (first: the suite's frozen-exe tests then check the new exe);
4. runs the full suite in parallel (only the known failures may fail), then makes the zip (make_zip.py);
5. smoke-tests the zip: unpack to a temp folder, `coh2mod.exe --version`, one build of a tiny project;
6. lists zips older than the newest three and asks before deleting them;
then prints a one-screen report.
    --skip-suite     do not run the suite (only for a re-run right after a green one)
    --keep-old       do not offer to delete old zips"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
MODLOADER = os.path.dirname(HERE)
ENGINE_INIT = os.path.join(MODLOADER, "coh2mod", "__init__.py")
ADDON_INIT = os.path.join(MODLOADER, "blender_addon", "coh2_tools", "__init__.py")
EXAMPLE = os.path.join(MODLOADER, "coh2mod", "examples", "balancetest")
GAME = os.environ.get("COH2_GAME", r"G:\SteamLibrary\steamapps\common\Company of Heroes 2")
KEEP = 3
# fail on every run until plan Task 8 step 1 (Downloads\japan-soldier is gone); any other failure stops the release
KNOWN_FAILURES = {
    "coh2mod/tests/test_examples.py::test_eliteconscripts_matches_old",
    "coh2mod/tests/test_a3_frozen.py::test_build_is_byte_identical_to_python[eliteconscripts]",
}
SUITE = [sys.executable, "-m", "pytest", "coh2mod/tests", "-q", "-n", "12", "-p", "no:cacheprovider"]

ENGINE_RE = re.compile(r'^VERSION = "(\d+\.\d+\.\d+)"', re.M)
ADDON_RE = re.compile(r'^(\s*"version": )\((\d+), (\d+), (\d+)\),', re.M)


class Refused(Exception):
    pass


# --- version ---------------------------------------------------------------------------------------------

def parse_version(text):
    if not re.fullmatch(r"\d+\.\d+\.\d+", text or ""):
        raise Refused(f"version must look like 0.10.25, not {text!r}")
    return tuple(int(x) for x in text.split("."))


def current_versions(engine_init=ENGINE_INIT, addon_init=ADDON_INIT):
    e = ENGINE_RE.search(open(engine_init, encoding="utf-8").read())
    a = ADDON_RE.search(open(addon_init, encoding="utf-8").read())
    if not e or not a:
        raise Refused("version line not found in coh2mod\\__init__.py or the add-on's bl_info")
    return e.group(1), ".".join(a.group(2, 3, 4))


def write_version(new, engine_init=ENGINE_INIT, addon_init=ADDON_INIT):
    """Both places, or neither. Returns True when a file changed. The new version must not be older than
    the current one; equal is a re-run (nothing written)."""
    nv = parse_version(new)
    eng, add = current_versions(engine_init, addon_init)
    if eng != add:
        raise Refused(f"engine says {eng}, add-on says {add}: fix by hand first")
    if nv < parse_version(eng):
        raise Refused(f"{new} is older than the current {eng}")
    if nv == parse_version(eng):
        return False
    texts = {}
    for path, rx, repl in ((engine_init, ENGINE_RE, f'VERSION = "{new}"'),
                           (addon_init, ADDON_RE, None)):
        with open(path, encoding="utf-8", newline="") as f:
            t = f.read()
        if repl is None:
            t = rx.sub(lambda m: f"{m.group(1)}({nv[0]}, {nv[1]}, {nv[2]}),", t, count=1)
        else:
            t = rx.sub(repl, t, count=1)
        texts[path] = t
    for path, t in texts.items():
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(t)
    return True


# --- a suite already running ------------------------------------------------------------------------------

def running_suites(processes=None):
    """Command lines of other python processes that run pytest."""
    if processes is None:
        processes = _processes()
    me = os.getpid()
    return [c for pid, c in processes if pid != me and c and "pytest" in c]


def _processes():
    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
           "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
           "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"]
    p = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    if p.returncode != 0 or not p.stdout.strip():
        return []
    rows = json.loads(p.stdout)
    if isinstance(rows, dict):
        rows = [rows]
    return [(r.get("ProcessId"), r.get("CommandLine") or "") for r in rows]


# --- suite -----------------------------------------------------------------------------------------------

def suite_result(output):
    """(failed node ids, summary line) from `pytest -q` output."""
    failed = sorted({m.group(1) for m in re.finditer(r"^(?:FAILED|ERROR) (\S+)", output, re.M)})
    lines = [x for x in output.splitlines() if re.search(r"\d+ (passed|failed|error)", x)]
    return failed, (lines[-1].strip("= ") if lines else "no summary line")


def run_suite():
    t = time.time()
    p = subprocess.run(SUITE + ["-rfE"], cwd=MODLOADER, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", stdin=subprocess.DEVNULL)
    failed, summary = suite_result(p.stdout + p.stderr)
    new = [f for f in failed if f not in KNOWN_FAILURES]
    if p.returncode not in (0, 1) or (p.returncode == 1 and not failed):
        raise Refused(f"the suite did not finish (exit {p.returncode}): {summary}\n{p.stdout[-3000:]}")
    if new:
        raise Refused("the suite has new failures:\n  " + "\n  ".join(new) + f"\n{summary}")
    return summary, time.time() - t


# --- zip smoke test --------------------------------------------------------------------------------------

def smoke_test(zip_path, version, game=GAME):
    """Unpack, check the add-on's version, run the packed exe: --version, then build the tiny example."""
    tmp = tempfile.mkdtemp(prefix="coh2_release_")
    try:
        with zipfile.ZipFile(zip_path) as z:
            bad = z.testzip()
            if bad:
                raise Refused(f"zip is damaged at {bad}")
            z.extractall(tmp)
        root = os.path.join(tmp, "coh2_tools")
        sys.path.insert(0, HERE)
        import make_zip
        if make_zip.version(root) != version:
            raise Refused(f"the zip's add-on says {make_zip.version(root)}, not {version}")
        exe = os.path.join(root, "engine", "coh2mod.exe")
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        env = dict(os.environ, COH2MOD_HOME=home)
        env.pop("PYTHONPATH", None)

        def run(*args):
            return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  env=env, cwd=tmp, stdin=subprocess.DEVNULL, timeout=600)

        p = run("--version")
        if p.returncode != 0 or p.stdout.strip() != version:
            raise Refused(f"packed coh2mod.exe --version gave {p.stdout.strip()!r} (exit {p.returncode}), "
                          f"want {version}\n{p.stderr[-2000:]}")
        proj = os.path.join(tmp, "balancetest")
        shutil.copytree(EXAMPLE, proj, ignore=shutil.ignore_patterns(".build", "mod.lock"))
        out = os.path.join(tmp, "mods")
        p = run("build", proj, "--game", game, "--out", out, "--json")
        files = [f for _, _, fs in os.walk(out) for f in fs] if os.path.isdir(out) else []
        if p.returncode != 0 or not files:
            raise Refused(f"packed coh2mod.exe build failed (exit {p.returncode}, {len(files)} file(s))\n"
                          f"{p.stdout[-2000:]}{p.stderr[-2000:]}")
        return f"--version {version}, build of balancetest wrote {len(files)} file(s)"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- old zips --------------------------------------------------------------------------------------------

def old_zips(dist, keep=KEEP):
    """coh2_tools-<version>.zip files except the newest `keep` by version number, oldest first."""
    found = []
    for f in os.listdir(dist) if os.path.isdir(dist) else []:
        m = re.fullmatch(r"coh2_tools-(\d+\.\d+\.\d+)\.zip", f)
        if m:
            found.append((parse_version(m.group(1)), os.path.join(dist, f)))
    found.sort()
    return [p for _, p in found[:-keep]] if len(found) > keep else []


def offer_delete(paths, ask=input):
    if not paths:
        return "no old zips"
    size = sum(os.path.getsize(p) for p in paths)
    mb = size / 1e6
    print(f"\n{len(paths)} zip(s) older than the newest {KEEP} ({mb:.0f} MB):")
    for p in paths:
        print("  " + os.path.basename(p))
    try:
        answer = ask(f"Delete these {len(paths)} zip(s)? [y/N] ") or ""
    except EOFError:                               # no console (run from a tool): keep them
        answer = ""
    if answer.strip().lower() != "y":
        return f"kept {len(paths)} old zip(s) ({mb:.0f} MB)"
    for p in paths:
        os.remove(p)
    return f"deleted {len(paths)} old zip(s), freed {mb:.0f} MB"


# --- main ------------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Bump, test, freeze, zip and smoke-test the CoH2 Tools add-on")
    ap.add_argument("version", help="new version, e.g. 0.10.25 (the current one = re-run without a bump)")
    ap.add_argument("--skip-suite", action="store_true", help="do not run the test suite")
    ap.add_argument("--keep-old", action="store_true", help="do not offer to delete old zips")
    args = ap.parse_args(argv)
    report = []
    t0 = time.time()
    try:
        parse_version(args.version)
        busy = running_suites()
        if busy:
            raise Refused("a test suite is running; wait for it to finish:\n  " + "\n  ".join(c[:160] for c in busy))
        old = current_versions()[0]
        changed = write_version(args.version)
        report.append(f"version   {old} -> {args.version}" if changed else f"version   {args.version} (unchanged)")
        # freeze before the suite: the frozen-exe tests compare its version with the source (an old exe fails them)
        print("freezing ...", flush=True)
        sys.path.insert(0, HERE)
        import freeze
        import make_zip
        t = time.time()
        freeze.main()
        report.append(f"freeze    {time.time() - t:.0f} s")
        if args.skip_suite:
            report.append("suite     skipped (--skip-suite)")
        else:
            print("running the suite ...", flush=True)
            summary, secs = run_suite()
            report.append(f"suite     {summary} ({secs:.0f} s; known failures allowed: {len(KNOWN_FAILURES)})")
        zip_path = make_zip.build_zip()
        report.append(f"zip       {zip_path} ({os.path.getsize(zip_path) / 1e6:.1f} MB)")
        print("smoke-testing the zip ...", flush=True)
        report.append("smoke     " + smoke_test(zip_path, args.version))
        report.append("old zips  " + (f"not offered (--keep-old)" if args.keep_old
                                      else offer_delete(old_zips(make_zip.OUT))))
    except Refused as e:
        print("\n".join(["", "RELEASE STOPPED", *report, "", str(e)]))
        return 1
    print("\n".join(["", f"RELEASE {args.version} OK ({time.time() - t0:.0f} s)", *report]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
