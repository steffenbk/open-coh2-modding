"""coh2-blender MCP server (spec section 4): Company of Heroes 2 modding for Claude.
Run: modloader\\mcp\\.venv\\Scripts\\python.exe modloader\\mcp\\coh2_blender\\server.py (stdio)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp.server.fastmcp import FastMCP, Image  # noqa: E402

from coh2_blender import hands  # noqa: E402

INSTRUCTIONS = """Company of Heroes 2 modding only (for Arma Reforger use blender-bk, not this server).
Two hands:
- engine_* tools run the coh2mod engine; they work with Blender closed. Paths are Windows paths.
- blender_* tools press the CoH2 panel's buttons in the user's open Blender. They need 'Link with
  Mod Editor' ticked in the CoH2 Tools add-on preferences (on by default since add-on 0.10.9).
Flow in Blender: blender_status -> blender_set_fields(project=...) -> blender_start_from_stock(squad)
-> (the user edits the model) -> blender_check(asset) until it lists no errors -> blender_set_fields(asset=...,
unit_key=..., unit_name=...) -> blender_export(asset) -> blender_build(preview=True) or blender_play.
There is no tool that runs code in Blender: fix what blender_check reports by telling the user.
Never ask the user to open another file or switch scenes while you work in their Blender.
Building refuses while the game or WorldBuilder runs."""

mcp = FastMCP("coh2-blender", instructions=INSTRUCTIONS)


def _opt(flag, value):
    return [flag, str(value)] if value not in (None, "") else []


@mcp.tool()
def engine_catalog(search: str = "", kind: str = "", refresh: bool = False) -> dict:
    """Stock squads you can start a model from (in-game name, faction, kind soldier/vehicle/team_weapon/other,
    build building and free slots, cost). search matches the name or squad key; at most 50 rows."""
    return hands.catalog(search, kind, refresh)


@mcp.tool()
def engine_dump(blueprint: str) -> dict:
    """Every field of a stock blueprint (e.g. conscript_squad_mp) as recipe lines."""
    return hands.run_engine(["dump", blueprint, *hands.game_args()])


@mcp.tool()
def engine_new_project(path: str, mod_id: str) -> dict:
    """Make an empty mod project folder (mod.toml, units\\, art\\)."""
    return hands.run_engine(["new", path, mod_id])


@mcp.tool()
def engine_open(source: str, out_gltf: str) -> dict:
    """Open a stock model (squad key, model path or .rgm path) as glTF + PNG textures."""
    return hands.run_engine(["open", source, out_gltf, *hands.game_args()])


@mcp.tool()
def engine_check(gltf: str, textures: str = "") -> dict:
    """Check a glTF made from a stock model; errors and warnings name the object or bone (where)."""
    return hands.run_engine(["check", gltf, *_opt("--textures", textures), *hands.game_args()])


@mcp.tool()
def engine_import_art(project: str, gltf: str, asset: str, unit: str, name: str = "", cost: str = "",
                      building: str = "", slot: int = 0, textures: str = "") -> dict:
    """Check a glTF and put it into a mod project with its unit recipe. cost: 'manpower=45,fuel=0,munition=0'."""
    args = ["import-art", project, gltf, "--asset", asset, "--unit", unit, *_opt("--name", name),
            *_opt("--cost", cost), *_opt("--textures", textures), *hands.game_args()]
    if building:
        args += ["--building", building, "--slot", str(slot)]
    return hands.run_engine(args)


@mcp.tool()
def engine_build(project: str) -> dict:
    """Check and build a mod project into the game's ModLoader\\mods folder."""
    return hands.run_engine(["build", project, *hands.game_args()])


@mcp.tool()
def engine_preview(project: str) -> dict:
    """Build, then open WorldBuilder with the mod."""
    return hands.run_engine(["preview", project, *hands.game_args()])


@mcp.tool()
def engine_play(project: str, server: str = "", battleserver: str = "") -> dict:
    """Build, start the private server and BattleServer, then the game with the mod. The folders are stored
    after the first run."""
    return hands.run_engine(["play", project, *_opt("--server", server), *_opt("--battleserver", battleserver),
                             *hands.game_args()])


@mcp.tool()
def blender_status() -> dict:
    """Is Blender listening; its game/projects folders, picked project, stock list size, busy engine."""
    return hands.blender("status")


@mcp.tool()
def blender_scene() -> dict:
    """The CoH2 assets in the open .blend: unit box fields, object and vertex counts, last Check list."""
    return hands.blender("scene")


@mcp.tool()
def blender_set_fields(project: str = "", asset: str = "", fields: dict | None = None) -> dict:
    """Set the panel's project and/or the asset box fields (unit_key, unit_name, building, slot) of one
    asset. Costs and stats are set in the Mod Editor, not in Blender."""
    params = dict(fields or {})
    if project:
        params["project"] = project
    if asset:
        params["asset"] = asset
    return hands.blender("set_fields", **params)


@mcp.tool()
def blender_load_catalog(search: str = "") -> dict:
    """Press Load stock list; returns the matching squads (at most 100)."""
    return hands.blender("load_catalog", search=search)


@mcp.tool()
def blender_start_from_stock(squad: str, asset_name: str = "") -> dict:
    """Press Start from stock for a squad key (new collection named asset_name, default my_<mesh>)."""
    return hands.blender("start_from_stock", squad=squad, asset_name=asset_name)


@mcp.tool()
def blender_check(asset: str) -> dict:
    """Press Check for one asset; returns its Check list."""
    return hands.blender("check", asset=asset)


@mcp.tool()
def blender_export(asset: str) -> dict:
    """Press Export to mod for one asset (needs a project and a unit key)."""
    return hands.blender("export", asset=asset)


@mcp.tool()
def blender_build(preview: bool = True) -> dict:
    """Press Build + preview (preview=False: build only)."""
    return hands.blender("build", preview=preview)


@mcp.tool()
def blender_play() -> dict:
    """Press Play (needs the server folders in the add-on preferences)."""
    return hands.blender("play")


@mcp.tool()
def blender_screenshot(max_size: int = 1000) -> Image:
    """A picture of the user's 3D viewport."""
    r = hands.blender("screenshot", max_size=max_size)
    if not r.get("ok"):
        raise RuntimeError(r.get("error") or "no picture")
    path = r["result"]["path"]
    with open(path, "rb") as f:
        data = f.read()
    return Image(data=data, format="png")


def main():
    mcp.run()


if __name__ == "__main__":
    main()
