"""Animator lists (.abp, Lua-like text): model = { "<path>", ... }; '--' starts a comment; '\\\\' in the file is one
backslash (read 2026-10-06, conscript_newrifle.abp / sovietcommongear.abp). Paths are relative to the .abp's folder;
'.abp' entries are other lists, the rest name models (no extension)."""
import ntpath
import re

_BLOCK = re.compile(rb"model\s*=\s*\{(.*?)\}", re.S)
_ENTRY = re.compile(rb'"([^"]*)"')


def _active_lines(text):
    """[(start, end, line)] of lines inside model = {...} blocks, comments cut off."""
    out = []
    for m in _BLOCK.finditer(text):
        pos = m.start(1)
        for line in m.group(1).split(b"\n"):
            code = line.split(b"--", 1)[0]
            out.append((pos, pos + len(line), code))
            pos += len(line) + 1
    return out


def entries(text):
    return [e.decode("latin-1").replace("\\\\", "\\") for _, _, code in _active_lines(text)
            for e in _ENTRY.findall(code)]


def resolve(abp_rel, entry):
    return ntpath.normpath(ntpath.join(ntpath.dirname(abp_rel), entry))


def replace_entry(text, old, new):
    esc_old = old.replace("\\", "\\\\").encode("latin-1")
    hits = [(s, e, code) for s, e, code in _active_lines(text) if b'"' + esc_old + b'"' in code]
    if len(hits) != 1:
        raise ValueError(f"{old} is not in the model list" if not hits else f"{old} is in the model list {len(hits)} times")
    s, e, _ = hits[0]
    line = text[s:e].replace(b'"' + esc_old + b'"', b'"' + new.replace("\\", "\\\\").encode("latin-1") + b'"', 1)
    return text[:s] + line + text[e:]


def guns_in(read, top_rel, is_gun, depth=0):
    """Gun model paths (art\\...\\x\\x, no extension) reached from top_rel. read(rel) -> bytes or None;
    is_gun(path) -> True when path + '.rgo' exists. Sub-lists are followed 4 deep at most."""
    text = read(top_rel)
    if text is None:
        raise KeyError(top_rel)
    out = []
    for e in entries(text):
        p = resolve(top_rel, e)
        if p.lower().endswith(".abp"):
            if depth < 4 and read(p) is not None:
                out += guns_in(read, p, is_gun, depth + 1)
        elif "\\weapons\\" in p.lower() and is_gun(p):
            out.append(p)
    return out
