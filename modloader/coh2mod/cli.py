"""coh2mod <command>: build | preview | dump | new (+ catalog, guns, open, check, import-art, play).
Every command takes --json: one JSON object per output line for the Blender add-on (jsonout.py).
Exit code 0 ok, 1 errors reported, 2 engine bug (traceback in engine.log)."""
import argparse
import datetime
import json
import os
import sys

from . import _deps  # noqa: F401
from . import anim_gltf, rga, soldier_anims
from . import catalog, checks, config, gunlist, importart, open_cmd, paths, preview
from . import play as playmod
from . import gamelog, gatepack, server_items
from . import project as projectmod
from .build import build
from .errors import BuildFailed, CheckFailed, RecipeError
from .jsonout import Out, engine_bug
from .stock import StockFS, Blueprints
import relic_chunky as rc

NEW_MOD = '[mod]\nid = "{id}"\nname = "{id}"\nversion = "1.0.0"\nauthor = "you"\n'
NEW_UNITS = '''# One table per blueprint. Example (remove the # to use it):
#
# [unit.my_squad_mp]
# copy = "conscript_squad_mp"          # stock blueprint to copy (coh2mod dump <name> shows its fields)
# name = "My Squad"
# build_at = { building = "hq_mp", slot = 13 }
#
# [unit.my_squad_mp.set]
# "squad_loadout_ext.unit_list[0].num" = 5
'''
GAME_HELP = "Company of Heroes 2 folder (default: coh2mod.ini, asked once)"


def _game(args):
    # ini=config.INI is read at call time so tests (and the add-on) can point it elsewhere
    return config.game_dir(args.game, ini=config.INI, ask=None if args.json else input)


def _new_args(p):
    p.add_argument("project")
    p.add_argument("id")


def _new(args, out):
    if os.path.exists(args.project):
        raise RecipeError(f"{args.project} already exists")
    os.makedirs(os.path.join(args.project, "units"))
    os.makedirs(os.path.join(args.project, "art"))
    with open(os.path.join(args.project, "mod.toml"), "w", encoding="utf-8") as f:
        f.write(NEW_MOD.format(id=args.id))
    with open(os.path.join(args.project, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write(NEW_UNITS)
    out.result(f"new mod project {args.id} -> {args.project}", project=os.path.abspath(args.project))
    return 0


def _dump_args(p):
    p.add_argument("blueprint")
    p.add_argument("--game", help=GAME_HELP)


def _dump(args, out):
    bps = Blueprints(StockFS(_game(args)))
    rel = bps.find(args.blueprint)
    out.progress(f"# {rel}")
    n = 0
    for path, e in paths.leaves(bps.load(rel).root):
        out.progress(f'"{path}" = {paths.toml_value(e)}')
        n += 1
    out.result(f"{n} fields", blueprint=rel)
    return 0


def _build_args(p):
    p.add_argument("project")
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--out", help="mods folder to write into (default: <game>\\ModLoader\\mods)")


def _build(args, out):
    res = build(args.project, _game(args), out_root=args.out, check_game=args.out is None)
    for line in res.report:
        out.progress(line)
    out.result(f"built {os.path.basename(res.mod_dir)}", mod_dir=res.mod_dir, fingerprint=res.fingerprint)
    return 0


def _preview_args(p):
    p.add_argument("project")
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--out", help=argparse.SUPPRESS)   # tests only: build somewhere else


def _preview(args, out):
    game = _game(args)
    if preview.wb_running():
        raise RecipeError("WorldBuilder is open; close it first (it locks the mod archives)")
    res = build(args.project, game, out_root=args.out, check_game=args.out is None)
    for line in res.report:
        out.progress(line)
    mod_id = os.path.basename(res.mod_dir)
    preview.launch(game, mod_id)
    out.result(f"WorldBuilder started with -usemod {mod_id}", mod_dir=res.mod_dir)
    return 0


def _play_args(p):
    p.add_argument("project")
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--server", help="private server folder (stored, asked once)")
    p.add_argument("--battleserver", help="BattleServer folder (stored, asked once)")
    p.add_argument("--out", help=argparse.SUPPRESS)   # tests only: build somewhere else
    p.add_argument("--wait", action="store_true",
                   help="wait until the game closes, then show what its log (warnings.log) says about this mod")


def _game_log_report(out, mod_id, names, since):
    """Read warnings.log for this mod; lines that name it are warnings, the result carries the whole report."""
    r = gamelog.read(mod_id, names, since=since)
    for line in r["lines"]:
        out.warning(line, where="warnings.log")
    if r["more"]:
        out.warning(f"... and {r['more']} more line(s) in {r['path']}", where="warnings.log")
    return r


def _play(args, out):
    game = _game(args)
    # ini=config.INI at call time (same trap as game_dir); --json never prompts
    server, bs = config.play_dirs(args.server, args.battleserver, ini=config.INI, ask=None if args.json else input)
    # a just-closed game is still in the task list for a few seconds; the build and server_items refusals
    # below still fire when it does not go away
    playmod.wait_for_exit("RelicCoH2.exe", say=out.progress)
    res = build(args.project, game, out_root=args.out, check_game=args.out is None)
    for line in res.report:
        out.progress(line)
    for line in server_items.apply(res.mod_dir, server, game):
        out.progress(line)
    mod_id = os.path.basename(res.mod_dir)
    since = datetime.datetime.now()
    started = playmod.play(game, mod_id, server, bs)
    if not args.wait:
        out.result(f"Company of Heroes 2 started with -usemod {mod_id}", mod=mod_id, started=[a[0] for a in started])
        return 0
    out.progress(f"Company of Heroes 2 started with -usemod {mod_id}")
    state = gamelog.wait_for_game(say=out.progress)
    if state != "closed":
        out.result(f"the game did not start within 5 minutes; no game log read", mod=mod_id,
                   started=[a[0] for a in started], game_log=None)
        return 0
    names = [r.key for r in projectmod.load(args.project).recipes]
    r = _game_log_report(out, mod_id, names, since)
    out.result(r["summary"], mod=mod_id, started=[a[0] for a in started], game_log=r)
    return 0


def _game_log_args(p):
    p.add_argument("project", help="mod project folder (its mod id and blueprint names are looked for)")


def _game_log(args, out):
    proj = projectmod.load(args.project)
    r = _game_log_report(out, proj.id, [x.key for x in proj.recipes], None)
    out.result(r["summary"], mod=proj.id, game_log=r)
    return 0


def _gate_pack_args(p):
    p.add_argument("projects", nargs="+", help="two or more gate projects")
    p.add_argument("--id", default="gate_pack", help="mod id of the merged mod (default: gate_pack)")
    p.add_argument("--into", help="folder of the generated project (default: <folder of the first project>\\<id>); "
                                  "written again by every run")
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--out", help="mods folder to build into (default: <game>\\ModLoader\\mods)")
    p.add_argument("--no-build", action="store_true", help="only write the merged project")


def _gate_pack(args, out):
    from .stock import game_build
    game = _game(args)
    into = args.into or os.path.join(os.path.dirname(os.path.abspath(args.projects[0])), args.id)
    rep = gatepack.merge(args.projects, into, args.id, game_build(game))
    for p in rep["projects"]:
        out.progress(f"{p['id']}: {len(p['objects'])} object(s)")
    if args.no_build:
        out.result(f"merged project {args.id} -> {rep['project']}", report=rep)
        return 0
    res = build(rep["project"], game, out_root=args.out, check_game=args.out is None)
    for line in res.report:
        out.progress(line)
    out.result(f"built {os.path.basename(res.mod_dir)} from {', '.join(p['id'] for p in rep['projects'])}",
               mod_dir=res.mod_dir, report=rep)
    return 0


def _items_args(p):
    p.add_argument("mod_id")
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--server", help="private server folder (stored, asked once)")
    p.add_argument("--battleserver", help="BattleServer folder (stored, asked once)")


def _items(args, out):
    """The server-items step of play for an already-built mod (the 'Play *.bat' launchers run this first)."""
    game = _game(args)
    server, _ = config.play_dirs(args.server, args.battleserver, ini=config.INI, ask=None if args.json else input)
    mods = os.path.join(game, "ModLoader", "mods")
    mod_dir = os.path.join(mods, args.mod_id)
    if (not args.mod_id or args.mod_id != os.path.basename(args.mod_id) or "\\" in args.mod_id
            or args.mod_id in (".", "..") or not os.path.isdir(mod_dir)):
        raise RecipeError(f"no built mod '{args.mod_id}' in {mods}")
    playmod.wait_for_exit("RelicCoH2.exe", say=out.progress)
    for line in server_items.apply(mod_dir, server, game):
        out.progress(line)
    out.result(f"server items ready for {args.mod_id}", mod=args.mod_id)
    return 0


def _guns_args(p):
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--refresh", action="store_true", help="read the game again instead of the cache")


def _guns(args, out):
    game = _game(args)
    rows = gunlist.load(StockFS(game), game, refresh=args.refresh)
    if not out.json:
        for r in rows:
            out.progress(f"{r['name']:32} {r['verts']:6} {', '.join(r['used_by'][:3])}")
    out.result(f"{len(rows)} stock soldier guns", rows=rows)
    return 0


def _catalog_args(p):
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--refresh", action="store_true", help="read the game again instead of the cache")
    p.add_argument("--buildings", action="store_true", help="list the map buildings instead of the squads")


def _catalog(args, out):
    if args.buildings:
        rows = catalog.load_buildings(_game(args), refresh=args.refresh)
        if not out.json:
            for r in rows:
                out.progress(f"{r['set']:22} {r['building']}")
        out.result(f"{len(rows)} map buildings", rows=rows)
        return 0
    rows = catalog.load(_game(args), refresh=args.refresh, progress=out.progress)
    if not out.json:
        for r in rows:
            out.progress(f"{r['name'] or '?':42} {r['faction']:12} {r['kind']:12} {r['squad']}")
    out.result(f"{len(rows)} stock squads with a model", rows=rows)
    return 0


def _open_args(p):
    p.add_argument("source", help="stock squad (conscript_squad_mp), model path or .rgm path")
    p.add_argument("out", help="glTF file to write (textures go next to it as PNG)")
    p.add_argument("--game", help=GAME_HELP)


def _open(args, out):
    game = _game(args)
    info = open_cmd.open_stock(StockFS(game), game, args.source, args.out)
    for stem in info["untextured"]:
        out.warning(f"the game has no texture file {stem}.rgt, so the parts using it open without a texture",
                    where=stem)
    out.result(f"{info['mesh']}: {info['parts']} parts, {info['verts']} vertices -> {args.out}", **info)
    return 0


def _anims_args(p):
    p.add_argument("source", help="stock squad, model path or .rgm path whose bones the animations move")
    p.add_argument("out", help="glTF file to write (bones + one animation per .rga animation)")
    p.add_argument("--rga", help="stock .rga path or .rga file (default: the .rga beside the model's .rgm)")
    p.add_argument("--game", help=GAME_HELP)


def _anims(args, out):
    game = _game(args)
    fs = StockFS(game)
    rel = open_cmd.resolve(args.source, fs, game)[0]
    try:
        cf = rc.ChunkyFile.parse(fs.read_group("art_high", rel))
    except KeyError:
        raise RecipeError(f"no {rel} in the game's art archives") from None
    src = args.rga or rel[:-4] + ".rga"
    if os.path.isfile(src):
        with open(src, "rb") as f:
            data = f.read()
    else:
        s = src.replace("/", "\\").strip("\\")
        s = s if s.lower().startswith("art\\") else "art\\" + s
        try:
            data = fs.read_group("art_high", s)
        except KeyError:
            hint = "" if args.rga else "; name the animation file with --rga (a stock .rga path or a file)"
            raise RecipeError(f"no animation file {s}{hint}") from None
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    info = anim_gltf.write(cf, rel, rga.read(rc.ChunkyFile.parse(data)), args.out)
    out.result(f"{info['anims']} animations for {rel} -> {args.out}", gltf=args.out, **info)
    return 0


def _soldier_anims_args(p):
    p.add_argument("action", choices=["list", "import"], help="list: the animations a soldier reaches; "
                   "import: picked ones as a glTF on the soldier's bones")
    p.add_argument("project")
    p.add_argument("unit", help="unit key of the project, or a stock squad")
    p.add_argument("out", nargs="?", help="import: glTF file to write")
    p.add_argument("--pick", help='import: JSON file with [["<animation file>", "<animation name>"], ...]')
    p.add_argument("--game", help=GAME_HELP)


def _soldier_anims(args, out):
    game = _game(args)
    fs = StockFS(game)
    if args.action == "list":
        rows, files = soldier_anims.list_anims(fs, game, args.project, args.unit)
        for r in rows:
            out.progress(f"{r['name']}  {r['length']:.2f} s  {r['keys']} keys  {r['file']}", **r)
        out.result(f"{len(rows)} animations in {len(files)} files", count=len(rows), files=files)
        return 0
    if not args.out or not args.pick:
        raise RecipeError("import needs an output glTF and --pick <file.json>")
    try:
        with open(args.pick, encoding="utf-8-sig") as f:
            picks = json.load(f)
    except (OSError, ValueError) as e:
        raise RecipeError(f"cannot read the pick file {args.pick}: {e}") from None
    info = soldier_anims.write_import(fs, game, args.project, args.unit, picks, args.out)
    for name in info["dropped"]:
        out.warning(f"{name}: none of its channels move a bone of the rig, so it was not imported", where=name)
    out.result(f"{info['anims']} animations -> {args.out}", anims=info["anims"],
               skipped_channels=info["skipped_channels"], out=args.out)
    return 0


def _check_args(p):
    p.add_argument("gltf")
    p.add_argument("--textures", help="folder with the model's PNG textures (from open)")
    p.add_argument("--game", help=GAME_HELP)


def _check(args, out):
    rep = checks.check(StockFS(_game(args)), args.gltf, args.textures)
    for i in rep.issues:
        (out.error if i.level == "error" else out.warning)(i.msg, where=i.where)
    out.result(f"{len(rep.errors)} error(s), {len(rep.issues) - len(rep.errors)} warning(s)",
               errors=len(rep.errors), warnings=len(rep.issues) - len(rep.errors),
               changed_textures=rep.changed_textures)
    return 1 if rep.errors else 0


def _cost(text):
    out = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        name, _, v = part.partition("=")
        try:
            out[name.strip()] = float(v)
        except ValueError:
            raise RecipeError(f"--cost '{part}': use name=number, e.g. manpower=45") from None
    return out


def _import_args(p):
    p.add_argument("project")
    p.add_argument("gltf")
    p.add_argument("--asset", required=True, help="new model name (lower-case)")
    p.add_argument("--unit", help="new unit key, e.g. my_conscripts_mp")
    p.add_argument("--name", help="in-game name")
    p.add_argument("--cost", default="", help="cost per soldier/vehicle: manpower=45,fuel=0,munition=0")
    p.add_argument("--building", help="build menu building, e.g. hq_mp")
    p.add_argument("--slot", type=int, default=0)
    p.add_argument("--textures", help="folder with the model's PNG textures (from open)")
    p.add_argument("--anims", help="soldier animations glTF exported by the Blender add-on")
    p.add_argument("--keep-editor-fields", action="store_true",
                   help="an existing unit keeps its name, build menu place and cost (the Mod Editor owns them)")
    p.add_argument("--game", help=GAME_HELP)


def _import(args, out):
    unit = {"key": args.unit, "name": args.name, "cost": _cost(args.cost), "building": args.building,
            "slot": args.slot}
    res = importart.import_art(args.project, args.gltf, StockFS(_game(args)), args.asset, unit, args.textures,
                               anims=args.anims, keep_editor_fields=args.keep_editor_fields)
    for i in res["issues"]:
        out.warning(i.msg, where=i.where)
    out.result(f"{args.asset} -> {res['recipe']}", recipe=res["recipe"], gltf=res["gltf"], textures=res["textures"],
               anims=res.get("anims"))
    return 0


def _editor_args(p):
    p.add_argument("project", nargs="?", help="mod project folder (default: the last one opened)")
    p.add_argument("--game", help=GAME_HELP)
    p.add_argument("--relic-tools", help="Company of Heroes 2 Tools folder (field help text; optional)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser (tests)")


def _editor(args, out):
    from .editor import api, server
    proj = args.project or api.last_project()
    if not proj:
        raise RecipeError('give a project folder once: coh2mod editor "<project folder>"')
    ed = api.Editor(_game(args), proj, args.relic_tools)
    server.run(ed, not args.no_browser, out)
    return 0


def _launcher_args(p):
    p.add_argument("--no-browser", action="store_true", help="do not open the browser (tests)")


def _launcher(args, out):
    from .launcher import api, server
    no_browser = args.no_browser or os.environ.get("COH2MOD_NO_BROWSER") == "1"     # frozen no-command tests
    server.run(api.Launcher(), not no_browser, out)
    return 0


def _pack_args(p):
    sub = p.add_subparsers(dest="pack_cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--game", help=GAME_HELP)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="one JSON object per output line")
    e = sub.add_parser("export", parents=[common], help="write a .coh2pack from a project")
    e.add_argument("project")
    e.add_argument("--out", help="pack file (default: <project>\\exports\\<id>-<version>.coh2pack)")
    e.add_argument("--pick", action="append", help="object id like unit.my_squad_mp; what it needs comes along "
                                                   "(default: the whole project)")
    e.add_argument("--id", help="pack id (default: the mod id)")
    e.add_argument("--version", help="pack version (default: the mod version)")
    e.add_argument("--overwrite", action="store_true")
    i = sub.add_parser("import", parents=[common], help="copy a pack's objects into a project; every clash needs a choice")
    i.add_argument("project")
    i.add_argument("pack")
    i.add_argument("--skip", action="append", default=[], help="object id to leave out")
    i.add_argument("--replace", action="append", default=[], help="object id that replaces the project's clashing one")
    i.add_argument("--rename", action="append", default=[], metavar="OLD=NEW", help="bring a clashing name in as NEW")
    i.add_argument("--files", choices=("subfolder", "replace", "keep"), help="when files differ from the project's")
    s = sub.add_parser("show", parents=[common], help="what an import into a project would do")
    s.add_argument("project")
    s.add_argument("pack")


def _pack(args, out):
    from . import packs
    from .stock import game_build
    bid = game_build(_game(args))
    if args.pack_cmd == "export":
        proj = projectmod.load(args.project)
        pid, ver = args.id or proj.id, args.version or proj.version
        path = args.out or os.path.join(args.project, "exports", packs.default_name(pid, ver))
        m = packs.export(args.project, path, bid, picked=args.pick, pack_id=pid, version=ver, overwrite=args.overwrite)
        out.result(f"{m['id']} {m['version']}: {len(m['objects'])} object(s) -> {path}", pack=os.path.abspath(path),
                   objects=[o["id"] for o in m["objects"]], depends=m["depends"])
    elif args.pack_cmd == "show":
        v = packs.preview(args.project, args.pack, bid)
        for c in v["clashes"]:
            out.warning(f"{c['object']}: {c['type']} '{c['name']}' is also in {c['with']}")
        if v["refuse"]:
            out.warning(f"cannot be used here: {v['refuse']}")
        out.result(f"{v['id']} {v['version']}: {len(v['objects'])} object(s), {len(v['clashes'])} clash(es), "
                   f"{len(v['files']['clash'])} different file(s)", preview=v)
    else:
        renames = {}
        for r in args.rename:
            old, eq, new = r.partition("=")
            if not eq or not old or not new:
                raise RecipeError(f"--rename {r}: use OLD=NEW")
            renames[old] = new
        rep = packs.import_pack(args.project, args.pack, bid, skip=args.skip, replace=args.replace, renames=renames,
                                files_choice=args.files, stock_names=Blueprints(StockFS(_game(args))).by_name)
        out.result(f"{len(rep['objects'])} object(s) copied into {args.project}", report=rep)
    return 0


COMMANDS = {
    "pack": ("export, import or look inside a content pack (.coh2pack)", _pack_args, _pack),
    "build": ("check and build a mod project", _build_args, _build),
    "preview": ("build, then open WorldBuilder with the mod", _preview_args, _preview),
    "play": ("build, then start the servers and the game with the mod", _play_args, _play),
    "gate-pack": ("build one mod from several gate projects (one game launch checks them all)", _gate_pack_args,
                  _gate_pack),
    "game-log": ("what the game's last warnings.log says about a project's mod", _game_log_args, _game_log),
    "dump": ("list every field of a stock blueprint", _dump_args, _dump),
    "new": ("make an empty mod project", _new_args, _new),
    "catalog": ("list stock squads you can start a model from", _catalog_args, _catalog),
    "guns": ("list stock soldier guns you can start a gun model from", _guns_args, _guns),
    "items": ("bring the server list, game cache and player file in line with a built mod (Play .bat files)",
              _items_args, _items),
    "open": ("open a stock model as glTF + PNG textures", _open_args, _open),
    "anims": ("open a model's animations (.rga) as a glTF for Blender", _anims_args, _anims),
    "soldier-anims": ("list a soldier's shared animations, or import picked ones as a glTF for Blender",
                      _soldier_anims_args, _soldier_anims),
    "check": ("check a glTF made from a stock model", _check_args, _check),
    "import-art": ("check a glTF and put it into a mod project", _import_args, _import),
    "editor": ("open the Mod Editor (local web page) for a project", _editor_args, _editor),
    # looked up at call time so tests can patch _launcher
    "launcher": ("open the player launcher (local web page); also what no command does", _launcher_args,
                 lambda args, out: _launcher(args, out)),
}


class _ArgError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    """--json: a bad command line is one JSON error line and exit 1, not argparse's usage text and
    exit 2 (to the add-on, exit 2 means engine bug). Subparsers inherit this class."""
    json_mode = False

    def error(self, message):
        if _Parser.json_mode:
            raise _ArgError(f"{self.prog}: {message}")
        super().error(message)


def _parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="one JSON object per output line (Blender add-on)")
    ap = _Parser(prog="coh2mod", description="Build CoH2 mods from recipe files.")
    from . import VERSION
    ap.add_argument("--version", action="version", version=VERSION)     # release.py smoke-tests the zip with it
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, (help_, add_args, _) in COMMANDS.items():
        add_args(sub.add_parser(name, help=help_, parents=[common]))
    return ap


def main(argv=None):
    raw = sys.argv[1:] if argv is None else list(argv)
    if not [a for a in raw if a != "--json"]:      # no command (double-clicked coh2mod.exe): the launcher
        raw = ["launcher", *raw]
    _Parser.json_mode = "--json" in raw            # set on every call: tests run main() many times
    try:
        args = _parser().parse_args(raw)
    except _ArgError as e:
        Out(True).error(str(e))
        return 1
    out = Out(args.json)
    try:
        return COMMANDS[args.cmd][2](args, out)
    except BuildFailed as e:
        for err in e.errors:
            out.error(str(err))
        out.error(f"{len(e.errors)} error(s), nothing written")
        return 1
    except CheckFailed as e:
        for i in e.issues:
            (out.error if i.level == "error" else out.warning)(i.msg, where=i.where)
        out.error(f"{sum(i.level == 'error' for i in e.issues)} error(s), nothing written")
        return 1
    except (RecipeError, LookupError) as e:
        out.error(str(e))
        return 1
    except Exception:            # never a traceback to a modder (spec section 3)
        return engine_bug(out, config.LOG)
