# coh2mod/_deps.py
"""Make the existing tools importable: modloader\\tools and relic_formats\\."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "..", "tools"), os.path.join(HERE, "..", "..", "relic_formats")):
    _p = os.path.normpath(_p)
    if _p not in sys.path:
        sys.path.insert(0, _p)


def bundle_dictionary(meipass):
    """RGD_DIC.TXT inside the PyInstaller bundle (packaging/coh2mod.spec puts it in dictionaries/)."""
    return os.path.join(meipass, "dictionaries", "RGD_DIC.TXT")


if getattr(sys, "frozen", False):
    # coh2mod.exe: rgd_hash looks for <its folder>\..\dictionaries, which does not exist in the bundle
    import rgd_hash
    rgd_hash._DEFAULT_DICT = bundle_dictionary(sys._MEIPASS)
