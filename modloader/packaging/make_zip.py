"""Make the add-on zip a modder installs in Blender 4.2 (Edit > Preferences > Add-ons > Install from
Disk): coh2_tools\\ plus the frozen engine in coh2_tools\\engine\\ (spec section 1).
    python packaging\\make_zip.py              freeze the engine, then zip
    python packaging\\make_zip.py --no-freeze  zip the engine frozen last time
-> dist\\coh2_tools-<version>.zip"""
import argparse
import ast
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
MODLOADER = os.path.dirname(HERE)
ADDON = os.path.join(MODLOADER, "blender_addon", "coh2_tools")
ENGINE = os.path.join(MODLOADER, "build", "pyinstaller", "dist", "coh2mod")
OUT = os.path.join(MODLOADER, "dist")
SKIP_DIRS = {"__pycache__", "engine"}       # engine: a dev copy in the source folder never goes in twice


def version(addon=ADDON):
    with open(os.path.join(addon, "__init__.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "bl_info" for t in node.targets):
            return ".".join(str(n) for n in ast.literal_eval(node.value)["version"])
    raise SystemExit("bl_info not found in the add-on's __init__.py")


def _files(root, skip_dirs=()):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in skip_dirs)
        for f in sorted(files):
            if not f.endswith((".pyc", ".pyo")):
                yield os.path.join(d, f)


def build_zip(addon=ADDON, engine=ENGINE, out_dir=OUT):
    exe = os.path.join(engine, "coh2mod.exe")
    if not os.path.isfile(exe):
        raise SystemExit(f"no frozen engine at {exe}; run python packaging\\freeze.py first")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"coh2_tools-{version(addon)}.zip")
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in _files(addon, SKIP_DIRS):
            z.write(f, "coh2_tools/" + os.path.relpath(f, addon).replace(os.sep, "/"))
        for f in _files(engine):
            z.write(f, "coh2_tools/engine/" + os.path.relpath(f, engine).replace(os.sep, "/"))
    os.replace(tmp, path)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Make the CoH2 Tools add-on zip")
    ap.add_argument("--no-freeze", action="store_true", help="use the engine frozen last time")
    args = ap.parse_args(argv)
    if not args.no_freeze:
        sys.path.insert(0, HERE)
        import freeze
        freeze.main()
    print(build_zip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
