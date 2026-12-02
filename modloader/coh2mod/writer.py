"""Stage the built files, pack the archives, write mod.ini and the .ucs."""
import json
import os
import re
import shutil
import subprocess

from . import _deps  # noqa: F401
from rgd_parser import RgdFile
import build_gamemode_sga
from build_gamemode_sga import build_stripped_attrib_sga, build_data_sga
from .errors import RecipeError

DATA_SECTIONS = (("common", "data:common:01", "Data"), ("art_high", "data:art_high:01", "ArtHigh"),
                 ("art_low", "data:art_low:01", "ArtLow"), ("sound_high", "data:sound_high:01", "SoundHigh"),
                 ("sound_low", "data:sound_low:01", "SoundLow"))
SGA_TIME = 1_759_536_000   # fixed "modified" stamp for SGA entries (2025-10-04); see _fixed_clock


class _FixedClock:
    """build_gamemode_sga stamps int(time.time()) into every file entry, so two builds of the same
    project a second apart gave different archives and a different fingerprint. Swap the packer's
    own time module (only its reference, not the global one) while we pack."""

    def __getattr__(self, name):
        import time
        return getattr(time, name)

    @staticmethod
    def time():
        return float(SGA_TIME)


def _fixed_clock(fn, *args):
    saved = build_gamemode_sga.time
    build_gamemode_sga.time = _FixedClock()
    try:
        return fn(*args)
    finally:
        build_gamemode_sga.time = saved


def game_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq RelicCoH2.exe", "/NH"],
                             capture_output=True, text=True).stdout
    except OSError:
        return False
    return "reliccoh2.exe" in out.lower()


def _put(stage, rel, data):
    path = os.path.join(stage, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


MARKER = "; made by coh2mod"     # first line of mod.ini; the loader's ini parser skips ';' lines


def _coh2mod_files(mod_id):
    """Every file a coh2mod build can write (folders built before MARKER are recognised by this)."""
    names = {"mod.ini", "server_items.json", os.path.join("Locale", "English", f"{mod_id}.English.ucs")}
    names |= {os.path.join("Archives", n + ".sga") for n in ["Attrib"] + [s[2] for s in DATA_SECTIONS]}
    return {n.lower() for n in names}


def _check_ours(mod_dir, mod_id):
    """Refuse to replace a mod folder coh2mod did not make. Nothing is deleted here."""
    if not os.path.isdir(mod_dir) or not os.listdir(mod_dir):
        return
    ini = os.path.join(mod_dir, "mod.ini")
    text = ""
    if os.path.isfile(ini):
        with open(ini, encoding="utf-8", errors="replace") as f:
            text = f.read()
    if text.startswith(MARKER):
        return
    same_id = re.search(rf"^\s*id\s*=\s*{re.escape(mod_id)}\s*$", text, re.M) is not None
    files = {os.path.relpath(os.path.join(r, n), mod_dir).lower()
             for r, _, ns in os.walk(mod_dir) for n in ns}
    if same_id and files <= _coh2mod_files(mod_id):
        return
    raise RecipeError(f"{mod_dir} exists but was not made by coh2mod for mod '{mod_id}'; "
                      "move it away first")


def write(ctx, mods_root, check_game=True):
    proj = ctx.project
    if check_game and game_running():
        raise RecipeError("Company of Heroes 2 is running; close it first (it locks the mod archives)")
    stage = os.path.join(proj.dir, ".build")
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage)                            # exists even for an empty project (report.txt)
    for rel, rgd in ctx.attrib.items():
        data = rgd.to_bytes()
        RgdFile.parse(data)                       # must read back
        _put(os.path.join(stage, "attrib"), rel, data)
    for group, _, _ in DATA_SECTIONS:
        for rel, data in ctx.data[group].items():
            _put(os.path.join(stage, group), rel, data)
    swf = None
    if ctx.icons:
        from PIL import Image
        from make_icon_swf import build_icon_swf
        swf = f"ui\\modicons\\{proj.id}\\icons.swf"
        path = os.path.join(stage, "common", swf)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        build_icon_swf(path, {cls: Image.open(png) for cls, png in ctx.icons.items()})

    final_dir = os.path.join(mods_root, proj.id)
    _check_ours(final_dir, proj.id)
    # Pack next to it and swap at the end, so a crash while packing keeps the old mod playable.
    mod_dir = os.path.join(mods_root, f".{proj.id}.new")
    shutil.rmtree(mod_dir, ignore_errors=True)
    archives = os.path.join(mod_dir, "Archives")
    os.makedirs(archives)
    ini = [f"{MARKER}\n[mod]\nid = {proj.id}\nname = {proj.name}\nversion = {proj.version}\nauthor = {proj.author}\n"
           + (f"icons = {swf}\n" if swf else "")]
    if ctx.attrib:
        _fixed_clock(build_stripped_attrib_sga, os.path.join(stage, "attrib"), os.path.join(archives, "Attrib.sga"))
        ini.append("[attrib:common]\narchive = Archives\\Attrib\n")
    domain = re.sub(r"[^a-z0-9]", "", proj.id.lower())
    for group, section, name in DATA_SECTIONS:
        if os.path.isdir(os.path.join(stage, group)):
            _fixed_clock(build_data_sga, os.path.join(stage, group), os.path.join(archives, name + ".sga"),
                         domain + name.lower())
            ini.append(f"[{section}]\narchive = Archives\\{name}\n")
    if ctx.ucs:
        loc = os.path.join(mod_dir, "Locale", "English")
        os.makedirs(loc)
        text = "".join(f"{i}\t{t}\r\n" for i, t in sorted(ctx.ucs.items()))
        with open(os.path.join(loc, f"{proj.id}.English.ucs"), "wb") as f:
            f.write(b"\xff\xfe" + text.encode("utf-16-le"))
        ini.append("[locale:English]\nfolder = Locale\\English\n")
    if ctx.server_items:
        with open(os.path.join(mod_dir, "server_items.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"items": ctx.server_items}, f, indent=1)
            f.write("\n")
    with open(os.path.join(mod_dir, "mod.ini"), "w", newline="\n", encoding="utf-8") as f:
        f.write("\n".join(ini))
    if os.path.isdir(final_dir):
        shutil.rmtree(final_dir)
    os.replace(mod_dir, final_dir)
    return final_dir
