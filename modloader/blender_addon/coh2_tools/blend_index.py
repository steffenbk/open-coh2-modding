"""Which .blend each exported asset came from, for the Mod Editor's "Open in Blender" button (2026-10-24).
%APPDATA%\\coh2mod\\blend_files.json, personal (outside the project). Same format as coh2mod.blender_link:
    {"<project folder, normcase>": {"<asset>": {"blend": "<.blend path>", "unit": "<unit key>"}}}
No bpy (plain pytest tests it). Also reads the editor's command line: blender.exe [file] -- --coh2-project <dir>
[--coh2-asset <asset>]."""
import json
import os

ARG_PROJECT, ARG_ASSET = "--coh2-project", "--coh2-asset"


def path():
    return os.environ.get("COH2_BLEND_INDEX") or os.path.join(os.environ.get("APPDATA", ""), "coh2mod", "blend_files.json")


def remember(project_dir, asset, unit, blend, index=None):
    """Store asset -> (blend, unit) for the project. A broken file is started over; failures are only lost
    convenience (OSError is the caller's to ignore)."""
    index = index or path()
    try:
        with open(index, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    proj = data.setdefault(os.path.normcase(os.path.abspath(project_dir)), {})
    if not isinstance(proj, dict):
        proj = data[os.path.normcase(os.path.abspath(project_dir))] = {}
    proj[asset] = {"blend": os.path.abspath(blend), "unit": unit}
    os.makedirs(os.path.dirname(index), exist_ok=True)
    tmp = index + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, index)


def from_argv(argv):
    """(project_dir, asset) from the words after '--', or (None, None)."""
    if "--" not in argv:
        return None, None
    words = argv[argv.index("--") + 1:]

    def val(flag):
        return words[words.index(flag) + 1] if flag in words and words.index(flag) + 1 < len(words) else None
    return val(ARG_PROJECT), val(ARG_ASSET)
