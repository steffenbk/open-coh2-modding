"""The two hands of the coh2-blender MCP server (spec section 4). No mcp import, so host pytest tests it.
Engine hand: runs coh2mod --json (works with Blender closed). Blender hand: talks to the add-on's
listener on 127.0.0.1 (add-on preference 'Link with Mod Editor', on by default since 0.10.9)."""
import importlib.util
import os

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ADDON = os.path.join(MODLOADER, "blender_addon", "coh2_tools")
FROZEN = os.path.join(MODLOADER, "build", "pyinstaller", "dist", "coh2mod", "coh2mod.exe")
ROW_KEYS = ("squad", "name", "faction", "kind", "model", "building", "free_slots", "cost")


def _load(name):
    # by file path: the add-on package's __init__ imports bpy; these two files do not
    spec = importlib.util.spec_from_file_location(f"coh2_tools_{name}", os.path.join(ADDON, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


engine = _load("engine")
net = _load("listener_net")


def port():
    return int(os.environ.get("COH2_LISTENER_PORT", "9877"))


def engine_cmd():
    env = os.environ.get("COH2MOD_ENGINE")
    if env:
        return env
    if os.path.isfile(FROZEN):
        return f'"{FROZEN}"'
    raise RuntimeError(f"no engine at {FROZEN}: run python packaging\\freeze.py in modloader, "
                       "or set COH2MOD_ENGINE")


def game_args():
    g = os.environ.get("COH2_GAME")
    return ["--game", g] if g else []


def run_engine(args):
    r = engine.run(engine_cmd(), [str(a) for a in args])
    return {"ok": r.code == 0, "code": r.code, "errors": r.errors, "warnings": r.warnings, "result": r.result,
            "progress": [x["msg"] for x in r.of("progress")][-20:]}


def catalog(search="", kind="", refresh=False):
    out = run_engine(["catalog", *game_args(), *(["--refresh"] if refresh else [])])
    rows = (out.get("result") or {}).get("rows") or []
    t = search.lower()
    hit = [r for r in rows if (not t or t in (r.get("name") or "").lower() or t in r["squad"].lower())
           and (not kind or r.get("kind") == kind)]
    out["result"] = {"count": len(hit), "rows": [{k: r.get(k) for k in ROW_KEYS} for r in hit[:50]]}
    return out


def blender(cmd, **params):
    try:
        return net.request(cmd, params, port=port())
    except OSError:
        return {"ok": False, "error": f"Blender is not listening on 127.0.0.1:{port()}. In Blender: Edit > "
                                      "Preferences > Add-ons > CoH2 Tools > tick 'Link with Mod Editor' "
                                      "(the MCP listener; on by default since add-on 0.10.9)"}
