"""
build_mod_attrib_sga.py
Builds HaGoAttrib.sga — a mod-only attrib SGA containing only ha_go files.
The stock AttribArchive is loaded separately (listed first in HaGo.module),
so this archive only needs the 2 new files.

Usage: python build_mod_attrib_sga.py
"""

import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from build_gamemode_sga import build_stripped_attrib_sga

SRC = r"C:\tmp\hago_clone\attrib"
OUT = r"G:\SteamLibrary\steamapps\common\Company of Heroes 2\mods\hago\Archives\HaGoAttrib.sga"

os.makedirs(os.path.dirname(OUT), exist_ok=True)
build_stripped_attrib_sga(SRC, OUT)
print(f"Size: {os.path.getsize(OUT)} bytes")
