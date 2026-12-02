"""Icons: ui string fields -> ModIcons_<domain>_<name> classes from the mod's icon SWF."""
import ntpath
import re

from .. import _deps  # noqa: F401
from rgd_parser import DT_STRING
from ..stock import kind_of, suggest
from . import ui

# shortcut -> ui field, per blueprint type (conscript_squad_mp, conscript_soldier_mp, t_70m_mp;
# measured 2026-10-04). Unit icon 64x64, portraits 152x190, symbol 36x36 (loader README).
ICON_FIELDS = {
    "sbps": {"icon": "icon_name", "symbol": "0x5826A3FE", "portrait_w": "0x229E5005", "portrait_s": "0x7C06B34C"},
    "ebps": {"icon": "icon_name", "symbol": "0x5826A3FE", "portrait_w": "0x877D4CD3", "portrait_s": "0x70BB53F6"},
    "abilities": {"icon": "icon_name"},   # ability_bag.ui_info.icon_name (molotov_grenade_mp, 2026-11-03)
}


def class_name(mod_id, png):
    stem = ntpath.splitext(ntpath.basename(png))[0]
    if not re.fullmatch(r"[A-Za-z0-9_]+", stem):
        raise ValueError(f"icon file name '{stem}': use letters, digits and _ only")
    return f"ModIcons_{re.sub(r'[^A-Za-z0-9]', '', mod_id)}_{stem}"


def apply(r, ctx):
    if not r.icons:
        return
    rel = ctx.made[r.key.lower()]
    kind = kind_of(rel)
    table = ui.ui_table(ctx.attrib[rel], kind)
    for key, png in r.icons.items():
        field = ICON_FIELDS.get(kind, {}).get(key, key)
        e = ui.find_leaf(table, field)
        if e is None or e.type != DT_STRING:
            ctx.error(r, f"no icon field '{key}' in {table.name}"
                      + suggest(key, list(ICON_FIELDS.get(kind, {})) + ui.leaf_names(table, DT_STRING)), key)
            continue
        try:
            cls = class_name(ctx.project.id, png)
        except ValueError as err:
            ctx.error(r, str(err), key)
            continue
        if ctx.icons.get(cls, png) != png:
            ctx.error(r, f"{cls} is already used for {ctx.icons[cls]}", key)
            continue
        ctx.icons[cls] = png
        n = ui.retarget(table, e, DT_STRING, cls)
        ctx.report.append(f"  icon {key}: {n} field(s) -> {cls}")
