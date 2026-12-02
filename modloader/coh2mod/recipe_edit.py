"""Line-level rewrite of a unit recipe (units\\<asset>.toml) by the Blender add-on: only the keys
the add-on owns change; every other line and comment stays (spec section 2, "Recipe written by the
add-on"). No TOML writer dependency. An inline comment on an owned line is replaced with the line."""
import os
import re
import tomllib

from .errors import RecipeError

HEADER = ("# Written by the CoH2 Blender add-on. Your own lines and comments are kept; on export the\n"
          "# add-on rewrites only copy, name, build_at, key, the model's copy/name/mesh, textures and the\n"
          "# soldier anims file (its scope is written only when missing).\n"
          "# Costs and stats: set them in the Mod Editor (or by hand); export keeps them.\n")
_TABLE = re.compile(r"^\s*\[([^\[\]]+)\]\s*(#.*)?$")
_UNIT = re.compile(r"^(\s*\[)unit\.([A-Za-z0-9_-]+)(?=[\].])")
_BARE = re.compile(r"[A-Za-z0-9_-]+")


def value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(int(v)) if float(v).is_integer() else repr(float(v))
    if isinstance(v, str):
        s = v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
        s = "".join(f"\\u{ord(c):04x}" if ord(c) < 0x20 or ord(c) == 0x7f else c for c in s)
        return f'"{s}"'
    if isinstance(v, list) and all(isinstance(x, str) for x in v):      # step 7: a list of WAVs
        return "[" + ", ".join(value(x) for x in v) + "]"
    if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):  # a requires tree (spec 11.2): one line
        return "[" + ", ".join(value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {value(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"no TOML form for {type(v).__name__}")


def _key(k):
    return k if _BARE.fullmatch(k) else value(k)


def entries(u):
    """[(table, key, value)] the add-on owns, parents before children."""
    top = f"unit.{u['key']}"
    out = [(top, "copy", u["copy"]), (top, "name", u["name"])]
    if u.get("building"):
        out.append((top, "build_at", {"building": u["building"], "slot": int(u.get("slot", 0))}))
    ent = f"{top}.{u['kind']}"
    out.append((ent, "key", u["entity_key"]))
    if u.get("cost"):
        out.append((ent, "cost", u["cost"]))
    mod = f"{ent}.model"
    out += [(mod, "copy", u["model_copy"]), (mod, "name", u["model_name"]), (mod, "mesh", u["mesh"])]
    for k, rel in sorted((u.get("textures") or {}).items()):
        out.append((f"{mod}.textures", k, rel))
    if u.get("anims"):                  # [unit.<key>.soldier.anims] (soldier anims spec, Recipe): file only
        out.append((f"{ent}.anims", "file", u["anims"]))
    return out


def write_unit(path, u):
    """Render the new recipe text (raises RecipeError, writes nothing), then write it."""
    text = render_unit(path, u)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _drop_textures(lines, table):
    """The model's textures are owned as a whole: remove the old table (and a one-line inline
    `textures = ...` in the model table) so each export writes exactly the current set."""
    sec = _section(lines, table)
    if sec:
        kv = re.compile(r"^\s*[A-Za-z0-9_\"-][^=]*=")
        keep = [lines[i] for i in range(sec[0] + 1, sec[1]) if not kv.match(lines[i])]
        lines[sec[0]:sec[1]] = keep          # header and entries go; comments and blank lines stay
    parent = _section(lines, table.rsplit(".", 1)[0])
    if parent:
        pat = re.compile(r"^\s*textures\s*=")
        for i in range(parent[0] + 1, parent[1]):
            if pat.match(lines[i]):
                del lines[i]
                break


# Values the Mod Editor owns once the unit exists (UX audit #10: a Blender export overwrote the editor's name, build
# menu place and cost). With keep_editor_fields an export sets them only for a unit the recipe does not have yet.
EDITOR_OWNED = {"name", "build_at", "cost"}


def render_unit(path, u, keep_editor_fields=False):
    old_text = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            old_text = f.read()
        try:
            old_data = tomllib.loads(old_text)
        except tomllib.TOMLDecodeError:
            raise RecipeError(f"{os.path.basename(path)} is not valid TOML; fix it by hand before exporting.", path)
        lines = old_text.splitlines()
    else:
        old_data = {}
        lines = HEADER.rstrip("\n").splitlines()
    renamed = _rename_unit(lines, u["key"], path)
    ents = entries(u)
    old_unit = (old_data.get("unit") or {}).get(renamed or u["key"])
    if keep_editor_fields and isinstance(old_unit, dict):
        top, ent = f"unit.{u['key']}", f"unit.{u['key']}.{u['kind']}"
        ents = [e for e in ents if not (e[1] in EDITOR_OWNED and e[0] in (top, ent))]
    if u.get("anims"):
        # scope is the modder's: written ("unit", the default) only when the table has none yet
        node = old_data
        for k in ("unit", renamed or u["key"], u["kind"], "anims"):
            node = node.get(k) if isinstance(node, dict) else None
        if not (isinstance(node, dict) and "scope" in node):
            ents.append((f"unit.{u['key']}.{u['kind']}.anims", "scope", "unit"))
    tex_table = f"unit.{u['key']}.{u['kind']}.model.textures"
    keep_tex = u.get("textures") is None          # import-art without --textures: the old table stays (M5)
    if not keep_tex:
        _drop_textures(lines, tex_table)
    for table, key, v in ents:
        _set(lines, table, key, value(v))
    text = "\n".join(lines) + "\n"
    _verify(text, old_data, ents, renamed, u["key"], path, () if keep_tex else tuple(tex_table.split(".")))
    return text


def _fail(path, key):
    raise RecipeError(f"could not update {key} in {os.path.basename(path)} safely "
                      "(is it written over several lines?); edit it by hand to one line", path)


def _verify(text, old_data, ents, renamed, unit_key, path, owned_whole=()):
    try:
        new = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        _fail(path, ents[0][1])
    owned = {owned_whole} if owned_whole else set()
    for table, key, v in ents:
        parts = tuple(table.split(".")) + (key,)
        owned.add(parts)
        node = new
        for part in parts:
            if not isinstance(node, dict) or part not in node:
                _fail(path, key)
            node = node[part]
        if node != v:
            _fail(path, key)

    def contains(o, n, parts):
        for k, ov in o.items():
            p = parts + (k,)
            if p == owned_whole:
                continue
            if k not in n:
                return p
            if p in owned:
                continue
            if isinstance(ov, dict):
                if not isinstance(n[k], dict):
                    return p
                bad = contains(ov, n[k], p)
                if bad:
                    return bad
        return None

    old = dict(old_data)
    if renamed:
        old_unit = old.get("unit", {})
        if renamed in old_unit:
            old["unit"] = {**old_unit}
            old["unit"][unit_key] = old["unit"].pop(renamed)
    bad = contains(old, new, ())
    if bad:
        _fail(path, bad[-1])


def _rename_unit(lines, key, path, category="unit"):
    """One asset file holds one unit (or building): a changed key renames its tables instead of adding a second one.
    Returns the old key when renamed, else None."""
    pat = _UNIT if category == "unit" else re.compile(r"^(\s*\[)" + category + r"\.([A-Za-z0-9_-]+)(?=[\].])")
    keys = []
    for line in lines:
        m = pat.match(line)
        if m and m.group(2) not in keys:
            keys.append(m.group(2))
    if not keys or key in keys:
        return None
    if len(keys) > 1:
        raise RecipeError(f"{os.path.basename(path)} holds several {category}s ({', '.join(keys)}); "
                          f"cannot tell which one becomes {key}.", path)
    old = keys[0]
    for i, line in enumerate(lines):
        m = pat.match(line)
        if m and m.group(2) == old:
            lines[i] = m.group(1) + category + "." + key + line[m.end():]
    return old


def render_building(path, b):
    r"""Text of units\<asset>.toml with the add-on's [building.<key>] keys set (buildings spec 3): copy, name if given, the
    model's copy/name/mesh and its textures table (owned whole; None keeps the old one). Other lines are kept."""
    old_text, old_data = None, {}
    lines = HEADER.rstrip("\n").splitlines()
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            old_text = f.read()
        try:
            old_data = tomllib.loads(old_text)
        except tomllib.TOMLDecodeError:
            raise RecipeError(f"{os.path.basename(path)} is not valid TOML; fix it by hand before exporting.", path)
        lines = old_text.splitlines()
    renamed = _rename_unit(lines, b["key"], path, "building")
    top = f"building.{b['key']}"
    mod = f"{top}.model"
    ents = [(top, "copy", b["copy"])]
    if b.get("name"):
        ents.append((top, "name", b["name"]))
    ents += [(mod, "copy", b["model_copy"]), (mod, "name", b["model_name"]), (mod, "mesh", b["mesh"])]
    keep_tex = b.get("textures") is None
    if not keep_tex:
        _drop_textures(lines, f"{mod}.textures")
        ents += [(f"{mod}.textures", k, rel) for k, rel in sorted(b["textures"].items())]
    for table, key, v in ents:
        _set(lines, table, key, value(v))
    text = "\n".join(lines) + "\n"
    old = dict(old_data)
    if renamed and renamed in old.get("building", {}):
        old["building"] = {**old["building"]}
        old["building"][b["key"]] = old["building"].pop(renamed)
    _verify(text, old, ents, None, b["key"], path, () if keep_tex else tuple(f"{mod}.textures".split(".")))
    return text


def _section(lines, table):
    start = next((i for i, line in enumerate(lines)
                  if (m := _TABLE.match(line)) and m.group(1).strip() == table), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if _TABLE.match(lines[i])), len(lines))
    return start, end


def _set(lines, table, key, text):
    line = f"{_key(key)} = {text}"
    sec = _section(lines, table)
    if sec is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines += [f"[{table}]", line]
        return
    start, end = sec
    pat = re.compile(r"^\s*" + re.escape(_key(key)) + r"\s*=")
    for i in range(start + 1, end):
        if pat.match(lines[i]):
            lines[i] = line
            return
    last = max(i for i in range(start, end) if i == start or lines[i].strip())
    lines.insert(last + 1, line)


def render_gunmesh(path, name, copy, mesh, textures):
    r"""Text of guns\<name>.toml with [gunmesh.<name>] owned keys set (copy, mesh, textures); other lines kept (v4)."""
    lines = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    table = f"gunmesh.{name}"
    _set(lines, table, "copy", value(copy))
    _set(lines, table, "mesh", value(mesh))
    _set(lines, table, "textures", value(textures))
    text = "\n".join(lines) + "\n"
    try:
        tomllib.loads(text)                  # never write a file the loader cannot read
    except tomllib.TOMLDecodeError as e:
        raise RecipeError(f"{path}: the gun recipe would not read back ({e}); fix the hand edit", path) from None
    return text
