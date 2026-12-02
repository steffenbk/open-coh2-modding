"""Line-level write of the Mod Editor's keys into a recipe (editor spec section 5): owned keys change, every
other line and comment stays; render, verify, then write (atomic replace). Helpers shared with recipe_edit
(the Blender add-on's writer)."""
import hashlib
import os
import re
import tomllib

from ..errors import RecipeError
from ..recipe_edit import _TABLE, _key, _section, _set, value

HEADER = "# Written by the CoH2 Mod Editor. Your own lines and comments are kept.\n"
_INLINE_SET = re.compile(r"^\s*set\s*=\s*(\{.*\})\s*(#.*)?$")
_MISSING = object()


def etag(path):
    if not os.path.isfile(path):
        return ""
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _remove(lines, table, key):
    sec = _section(lines, table)
    if not sec:
        return
    pat = re.compile(r"^\s*" + re.escape(_key(key)) + r"\s*=")
    for i in range(sec[0] + 1, sec[1]):
        if pat.match(lines[i]):
            del lines[i]
            return


def _inline_set_to_table(lines, table, path):
    sec = _section(lines, table)
    if not sec:
        return
    for i in range(sec[0] + 1, sec[1]):
        if re.match(r"^\s*set\s*=", lines[i]):
            m = _INLINE_SET.match(lines[i])
            data = None
            if m:
                try:
                    data = tomllib.loads("x = " + m.group(1))["x"]
                except tomllib.TOMLDecodeError:
                    data = None
            if not isinstance(data, dict):
                raise RecipeError(f"set in [{table}] is not one line like set = {{ ... }}; edit it by hand", path, i + 1)
            del lines[i]
            for k, v in data.items():
                _set(lines, f"{table}.set", k, value(v))
            return


def _get(d, parts):
    for p in parts:
        if not isinstance(d, dict) or p not in d:
            return _MISSING
        d = d[p]
    return d


def _has_unowned(d, parts, owned):
    for k, v in d.items():
        p = parts + (k,)
        if p in owned:
            continue
        if not isinstance(v, dict) or _has_unowned(v, p, owned):
            return True
    return False


def _diff(o, n, parts, owned):
    """First path whose data changed outside the owned keys, or None."""
    for k in set(o) | set(n):
        p = parts + (k,)
        if p in owned:
            continue
        if k not in o or k not in n:
            side = n.get(k, o.get(k))
            if isinstance(side, dict) and not _has_unowned(side, p, owned):
                continue                       # a table that only holds owned keys appeared/vanished
            return p
        if isinstance(o[k], dict) and isinstance(n[k], dict):
            bad = _diff(o[k], n[k], p, owned)
            if bad:
                return bad
        elif o[k] != n[k]:
            return p
    return None


def _verify(text, old, table, top, sets, path):
    name = os.path.basename(path)
    try:
        new = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise RecipeError(f"could not update [{table}] in {name} safely (a key written twice, maybe with "
                          "other quotes?); edit it by hand", path) from None
    t = tuple(table.split("."))
    owned = {t + (k,): v for k, v in top.items()}
    owned.update({t + ("set", k): v for k, v in sets.items()})
    for parts, v in owned.items():
        got = _get(new, parts)
        if (v is None and got is not _MISSING) or (v is not None and got != v):
            raise RecipeError(f"could not update {parts[-1]} in {name} safely; edit it by hand", path)
    bad = _diff(old, new, (), set(owned))
    if bad:
        raise RecipeError(f"saving would change {'.'.join(bad)} in {name}; nothing written", path)


def _read(path, expect):
    """(old data, lines) of the recipe, or (None, None) when there is no file; refuses a file changed since
    the page read it (etag)."""
    name = os.path.basename(path)
    raw = None
    if os.path.isfile(path):
        with open(path, "rb") as f:
            raw = f.read()                     # one read: the etag check and the parse see the same bytes
    if expect is not None and (hashlib.sha256(raw).hexdigest() if raw is not None else "") != expect:
        raise RecipeError(f"{name} changed on disk since you opened it (Blender export or a hand "
                          "edit); reload the unit", path)
    if raw is None:
        return None, None
    try:
        old_text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RecipeError(f"{name} is not UTF-8 text; fix it by hand first", path) from None
    try:
        return tomllib.loads(old_text), old_text.splitlines()
    except tomllib.TOMLDecodeError as e:
        raise RecipeError(f"{name} is not valid TOML ({e}); fix it by hand first", path) from None


def _write(path, text):
    if ".packs" in os.path.abspath(path).split(os.sep):
        raise RecipeError(f"{os.path.basename(path)} comes from a pack this mod depends on, so it is read-only: "
                          "copy the pack into your project first (Packs page)", path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return etag(path)


def save(path, table, top=None, sets=None, expect=None):
    top, sets = dict(top or {}), dict(sets or {})
    name = os.path.basename(path)
    old, lines = _read(path, expect)
    if old is None:
        old, lines = {}, HEADER.rstrip("\n").splitlines()
    have = _get(old, tuple(table.split(".")) + ("set",))
    if isinstance(have, dict):                 # the build reads set paths in any case: keep the hand spelling (M4)
        spell = {q.lower(): q for q in have}
        sets = {spell.get(k.lower(), k): v for k, v in sets.items()}
    try:
        _inline_set_to_table(lines, table, path)
        for k, v in top.items():
            _remove(lines, table, k) if v is None else _set(lines, table, k, value(v))
        for k, v in sets.items():
            _remove(lines, f"{table}.set", k) if v is None else _set(lines, f"{table}.set", k, value(v))
    except (TypeError, ValueError):
        raise RecipeError(f"a value in [{table}] of {name} has a form the editor cannot write (a list?); "
                          "edit it by hand", path) from None
    text = "\n".join(lines) + "\n"
    _verify(text, old, table, top, sets, path)
    return _write(path, text)


def drop_table(path, table, expect=None):
    """Remove [table] and its sub-tables ([table.set], ...) with every line under them; all other lines and
    comments stay. Refuses (nothing written) when the table is written another way (inline / dotted keys)."""
    name = os.path.basename(path)
    old, lines = _read(path, expect)
    if old is None:
        raise RecipeError(f"{name} is not there any more; reload the unit", path)
    out, skip, tail = [], False, []           # tail: comment/blank run at the end of a dropped range
    for line in lines:
        m = _TABLE.match(line)
        if m:
            t = m.group(1).strip()
            was, skip = skip, t == table or t.startswith(table + ".")
            if was and not skip:
                out.extend(tail)                 # a comment right above the next table belongs to that table
            tail = []
        if not skip:
            out.append(line)
        elif not m:
            s = line.strip()
            tail = tail + [line] if not s or s.startswith("#") else []
    text = "\n".join(out) + "\n"
    parts = tuple(table.split("."))
    try:
        new = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        new = None
    if new is None or _get(new, parts) is not _MISSING or _diff(old, new, (), {parts}):
        raise RecipeError(f"could not remove [{table}] from {name} safely; edit it by hand", path)
    return _write(path, text)
