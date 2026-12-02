"""The example projects must build what the old hand-made scripts built (golden files from
tests/make_golden.py). Allowed differences are listed here; anything else fails."""
import os
import shutil

import pytest

from coh2mod import build
from coh2mod.stock import parse_rgd
from coh2mod.parts.stats import PBGID_HASH

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(HERE, "..", "examples")
GOLDEN = os.path.normpath(os.path.join(HERE, "..", "..", "build", "golden"))
# old t26_unit.py put the squad in the vehicle's folder; the tool uses <key minus _mp>
RENAMES = {r"attrib\sbps\races\soviet\vehicles\goh_t26\goh_t26_squad_mp.rgd":
           r"attrib\sbps\races\soviet\vehicles\goh_t26_squad\goh_t26_squad_mp.rgd"}


def ucs(path):
    if not os.path.isfile(path):
        return {}
    text = open(path, "rb").read()[2:].decode("utf-16-le")
    return {int(i): t for i, t in (line.split("\t", 1) for line in text.split("\r\n") if line)}


def files(root):
    out = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            full = os.path.join(d, f)
            out[os.path.relpath(full, root).lower()] = full
    return out


def tree_diffs(a, b, ta, tb, path, out):
    if (a.hash, a.type, a.ref) != (b.hash, b.type, b.ref):
        out.append(f"{path}: {a.name}/{a.type} vs {b.name}/{b.type}")
        return
    if isinstance(a.value, list):
        if len(a.value) != len(b.value):
            out.append(f"{path}: {len(a.value)} vs {len(b.value)} entries")
            return
        for i, (x, y) in enumerate(zip(a.value, b.value)):
            tree_diffs(x, y, ta, tb, f"{path}.{x.name}[{i}]", out)
    elif a.hash != PBGID_HASH and a.value in ta and b.value in tb:
        if ta[a.value] != tb[b.value]:
            out.append(f"{path}: text {ta[a.value]!r} vs {tb[b.value]!r}")
    elif a.value != b.value:
        out.append(f"{path}: {a.value!r} vs {b.value!r}")


def compare(mod, game, tmp_path):
    golden = os.path.join(GOLDEN, mod)
    if not os.path.isdir(golden):
        pytest.skip(f"no golden files for {mod}: run coh2mod\\tests\\make_golden.py")
    proj = tmp_path / mod
    shutil.copytree(os.path.join(EXAMPLES, mod), proj)
    res = build.build(str(proj), game, out_root=str(tmp_path / "mods"), check_game=False)
    old_text = ucs(os.path.join(golden, "Locale", "English", f"{mod}.English.ucs"))
    new_text = ucs(os.path.join(res.mod_dir, "Locale", "English", f"{mod}.English.ucs"))
    diffs = []
    for stage in ("attrib", "common", "art_high", "art_low"):
        old = files(os.path.join(golden, stage))
        new = files(os.path.join(str(proj), ".build", stage))
        old = {RENAMES.get(k, k): v for k, v in old.items()}
        for k in sorted(set(old) ^ set(new)):
            diffs.append(f"{stage}: only in {'old' if k in old else 'new'}: {k}")
        for k in sorted(set(old) & set(new)):
            a, b = open(old[k], "rb").read(), open(new[k], "rb").read()
            if k.endswith(".rgd"):
                tree_diffs(parse_rgd(a).root, parse_rgd(b).root, old_text, new_text, k, diffs)
            elif a != b:
                diffs.append(f"{stage}: bytes differ: {k}")
    return diffs


def missing_art(mod):
    """Outside art files a recipe points at (absolute `character = "..."` paths) that are not on this PC."""
    import re
    out = []
    for d, _, fs in os.walk(os.path.join(EXAMPLES, mod, "units")):
        for f in fs:
            if f.endswith(".toml"):
                text = open(os.path.join(d, f), encoding="utf-8").read()
                out += [p for p in re.findall(r'^\s*character\s*=\s*"([^"]+)"', text, re.M)
                        if os.path.isabs(p) and not os.path.isfile(p)]
    return out


def test_eliteconscripts_matches_old(game, tmp_path):
    if missing_art("eliteconscripts"):
        pytest.skip(f"art not on this PC: {missing_art('eliteconscripts')[0]}")
    diffs = compare("eliteconscripts", game, tmp_path)
    assert not diffs, "\n".join(diffs[:40])


def test_gohtank_matches_old(game, tmp_path):
    diffs = compare("gohtank", game, tmp_path)
    assert not diffs, "\n".join(diffs[:40])
