"""Small helpers the editor mix-ins share (moved out of api.py, improvement plan 2026-11-11 Task 5)."""
import os
import struct
from types import SimpleNamespace

from .. import _deps  # noqa: F401  (puts rgd_parser on the path)
from rgd_parser import DT_INTEGER, TYPE_NAMES
from .. import abp, paths, sanity
from .. import project as projectmod
from ..errors import RecipeError
from ..parts import guns

COST = "cost_ext.time_cost.cost."
LOADOUT = "squad_loadout_ext.unit_list[0].type"
_TYPE_CODE = {name: code for code, name in TYPE_NAMES.items()}


def _checked(row, v):
    """Same rule the build applies (paths.coerce), so a value the build would refuse is refused at save."""
    code = _TYPE_CODE.get(row["type"])
    if code is None:
        return v
    try:
        paths.coerce(SimpleNamespace(type=code, value=row["stock"]), v, row["path"])
    except paths.PathError:
        if code == DT_INTEGER:
            raise RecipeError(f"{row['path']}: {v} is outside the whole-number range "
                              "(-2147483648 to 4294967295)") from None
        raise RecipeError(f"{row['path']}: '{v}' is not accepted for a {row['type']} field") from None
    return v


def _sane(row, v):
    """Refuse a value the game never uses (sanity.hard: negative cost/damage/range, no men)."""
    bad = sanity.hard(row["path"], v)
    if bad:
        raise RecipeError(bad)
    return v


def _check_key_name(key, name):
    """Messages that say what to type in the page (UX audit #20: an empty key read "'': use lower-case...")."""
    if not key:
        raise RecipeError("Type a key: its name inside the mod files, like elite_conscripts (made from the in-game "
                          "name when you type one)")
    if not projectmod.KEY.fullmatch(key):
        raise RecipeError(f"The key '{key}' may only hold lower-case letters, digits, _ and -, like elite_conscripts")
    if any(c in (name or "") for c in "\t\r\n"):
        raise RecipeError("The in-game name cannot hold a tab or a line break")


def _is_stock(row, v):
    """v equals the stock value as the game stores it: floats are 32-bit, ints unsigned 32-bit."""
    s = row["stock"]
    if row["type"] == "float":
        try:
            return struct.pack("<f", v) == struct.pack("<f", s)
        except (OverflowError, struct.error):
            return False                                       # too big for 32 bits: not the stock value
    if row["type"] == "int":
        return (v & 0xFFFFFFFF) == (s & 0xFFFFFFFF)            # same wrap as paths.coerce
    return v == s


def _gear(fs, abp_rel):
    """Gun models in a stock soldier's gear, without the shared common guns (the build's rule, guns._look)."""
    read = lambda rel: fs.read_group("common", rel) if fs.has("common", rel) else None   # noqa: E731
    return [g for g in abp.guns_in(read, abp_rel, lambda p: fs.has("art_high", p + ".rgo"))
            if not g.lower().startswith(guns.SHARED_GUNS)]


def _is_own_wav(pick):
    """A sound slot pick that is the project's WAV, or a list of them (step 7)."""
    return isinstance(pick, list) or str(pick or "").lower().endswith(".wav")


def _etag(etags, file):
    """The version of file the page read. A request without it would skip the changed-on-disk check."""
    tag = (etags or {}).get(file)
    if tag is None:
        raise RecipeError(f"the page sent no version of {os.path.basename(file)}; reload the unit")
    return tag
