import os
import sys
import textwrap

import pytest

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if MODLOADER not in sys.path:
    sys.path.insert(0, MODLOADER)

GAME = os.environ.get("COH2_GAME", r"G:\SteamLibrary\steamapps\common\Company of Heroes 2")

SLOW_LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "slow_tests.txt")


def _slow_entries():
    with open(SLOW_LIST, encoding="utf-8") as f:
        return {s for s in (line.strip() for line in f) if s and not s.startswith("#")}


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: listed in tests/slow_tests.txt; skip with -m \"not slow\"")


def pytest_collection_modifyitems(config, items):
    """Mark the tests named in slow_tests.txt (a node id, or a file = all its tests). Old test files stay
    untouched. An entry that matches nothing is an error, so a renamed test cannot drop off silently."""
    entries = _slow_entries()
    used = set()
    for item in items:
        nid = item.nodeid.replace("\\", "/")
        hit = {e for e in entries if nid == e or nid.startswith(e + "::")}
        if hit:
            used |= hit
            item.add_marker(pytest.mark.slow)
    stale = entries - used
    if stale and _whole_suite(config):
        raise pytest.UsageError("slow_tests.txt names tests that do not exist: " + ", ".join(sorted(stale)))


def _whole_suite(config):
    """Only check for stale entries when the whole tests folder was collected without -k."""
    if config.getoption("keyword"):
        return False
    here = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
    args = [os.path.normcase(os.path.abspath(a)) for a in config.args]
    return args == [here]


@pytest.fixture(autouse=True)
def _own_ini(request, tmp_path, monkeypatch):
    """--game stores the game folder in config.INI: keep test runs out of the package folder's ini.
    test_a3_config checks the real INI path itself."""
    # the add-on's Export writes the "Open in Blender" index: never into the user's %APPDATA% from a test
    monkeypatch.setenv("COH2_BLEND_INDEX", str(tmp_path / "blend_files.json"))
    if request.module.__name__.endswith("test_a3_config"):
        return
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))


@pytest.fixture(scope="session")
def game():
    if not os.path.isfile(os.path.join(GAME, "RelicCoH2.exe")):
        pytest.skip(f"game not found at {GAME} (set COH2_GAME)")
    return GAME


@pytest.fixture(scope="session")
def fs(game):
    from coh2mod.stock import StockFS
    return StockFS(game)


@pytest.fixture(scope="session")
def bps(fs):
    from coh2mod.stock import Blueprints
    return Blueprints(fs)


@pytest.fixture
def make_project(tmp_path):
    """make(recipes_toml, mod_id='testmod', files={rel: bytes}) -> project folder."""
    def make(recipes, mod_id="testmod", files=None, recipe_file="units/units.toml"):
        root = tmp_path / "proj"
        root.mkdir(exist_ok=True)
        (root / "mod.toml").write_text(
            f'[mod]\nid = "{mod_id}"\nname = "Test"\nversion = "1"\nauthor = "tests"\n', encoding="utf-8")
        target = root / recipe_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(textwrap.dedent(recipes), encoding="utf-8")
        for rel, data in (files or {}).items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return str(root)
    return make


@pytest.fixture
def make_ctx(fs, bps):
    """make(project_dir) -> (Project, Context) with a fresh mod.lock."""
    def make(project_dir):
        from coh2mod import project
        from coh2mod.context import Context
        from coh2mod.ids import Lock
        proj = project.load(project_dir)
        return proj, Context(proj, fs, bps, Lock(os.path.join(project_dir, "mod.lock")))
    return make


def png_bytes(size=(64, 64), color=(200, 30, 30, 255)):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, "PNG")
    return buf.getvalue()


BLENDER = os.environ.get("COH2_BLENDER", r"F:\SteamLibrary\steamapps\common\Blender\blender.exe")


@pytest.fixture(scope="session")
def blender():
    """Background Blender 4.2 (never the user's open one). Slow: runs only with COH2_BLENDER_TESTS=1."""
    if os.environ.get("COH2_BLENDER_TESTS") != "1":
        pytest.skip("Blender tests run only with COH2_BLENDER_TESTS=1")
    if not os.path.isfile(BLENDER):
        pytest.skip(f"Blender not found at {BLENDER} (set COH2_BLENDER)")
    return BLENDER


@pytest.fixture(scope="session")
def engine_home(tmp_path_factory):
    """COH2MOD_HOME for engines run from Blender: not the package folder (its coh2mod.ini), but seeded with
    the package's catalog cache so a run does not re-read the game."""
    import glob
    import shutil
    from coh2mod import config
    home = str(tmp_path_factory.mktemp("engine_home"))
    for pat in ("catalog-*.json", "buildings-*.json"):
        for f in glob.glob(os.path.join(config.HOME, pat)):
            shutil.copy(f, home)
    return home


@pytest.fixture
def run_blender(blender, engine_home):
    """run(script, args, workdir, env_extra=None, timeout=900) -> stdout. Own config dir per call."""
    import subprocess

    def run(script, args, workdir, env_extra=None, timeout=900):
        cfg = os.path.join(str(workdir), "blender_config")
        os.makedirs(cfg, exist_ok=True)
        # own temp folder per run: scripts that compare %TEMP%\coh2_* before/after (runner_checks) would see other
        # xdist workers' folders come and go in the shared one (failed under -n 12, 2026-11-17)
        tmp = os.path.join(str(workdir), "blender_tmp")
        os.makedirs(tmp, exist_ok=True)
        env = dict(os.environ, BLENDER_USER_CONFIG=cfg, BLENDER_USER_SCRIPTS=os.path.join(cfg, "scripts"),
                   BLENDER_USER_DATAFILES=cfg, TEMP=tmp, TMP=tmp,
                   **{"COH2MOD_HOME": engine_home, **(env_extra or {})})
        p = subprocess.run([blender, "-b", "--factory-startup", "--python-exit-code", "3",
                            "--python", script, "--", *[str(a) for a in args]],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env, timeout=timeout)
        if p.returncode != 0 or "COH2-DONE" not in p.stdout:
            raise AssertionError(f"blender exit {p.returncode}\n--- stdout\n{p.stdout[-4000:]}\n"
                                 f"--- stderr\n{p.stderr[-4000:]}")
        return p.stdout
    return run


@pytest.fixture(scope="session")
def catalog_dir(tmp_path_factory, game):
    """Catalog cache for the whole test session (reading 474 squads takes ~30 s)."""
    d = str(tmp_path_factory.mktemp("catalog"))
    from coh2mod import catalog
    catalog.load(game, cache_dir=d)
    return d


@pytest.fixture(scope="session")
def catalog_rows(catalog_dir, game):
    from coh2mod import catalog
    return catalog.load(game, cache_dir=catalog_dir)
