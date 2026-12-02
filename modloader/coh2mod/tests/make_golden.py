"""Run the old hand-made mod scripts and keep their staged output as golden files for
tests/test_examples.py. The game must be closed (the scripts rewrite the mod folders).

Usage (from modloader\): python coh2mod\tests\make_golden.py [game_dir]
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODLOADER = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOLS = os.path.join(MODLOADER, "tools")
BUILD = os.path.join(MODLOADER, "build")
GOLDEN = os.path.join(BUILD, "golden")
GAME = sys.argv[1] if len(sys.argv) > 1 else r"G:\SteamLibrary\steamapps\common\Company of Heroes 2"

RUNS = {
    "eliteconscripts": ("make_new_unit_mod.py", {
        "attrib": "stage_eliteconscripts", "common": "stage_eliteconscripts_data",
        "art_high": "stage_eliteconscripts_art_high", "art_low": "stage_eliteconscripts_art_low"}),
    "gohtank": ("make_goh_tank_mod.py", {
        "attrib": "stage_gohtank_attrib", "common": "stage_gohtank_common",
        "art_high": "stage_gohtank_art_high", "art_low": "stage_gohtank_art_low"}),
}


def main():
    for mod, (script, stages) in RUNS.items():
        print(f"== {script}")
        subprocess.run([sys.executable, script, GAME], cwd=TOOLS, check=True)
        out = os.path.join(GOLDEN, mod)
        shutil.rmtree(out, ignore_errors=True)
        for name, stage in stages.items():
            shutil.copytree(os.path.join(BUILD, stage), os.path.join(out, name))
        locale = os.path.join(GAME, "ModLoader", "mods", mod, "Locale")
        if os.path.isdir(locale):
            shutil.copytree(locale, os.path.join(out, "Locale"))
        n = sum(len(fs) for _, _, fs in os.walk(out))
        print(f"golden {mod}: {n} files -> {out}")


if __name__ == "__main__":
    main()
