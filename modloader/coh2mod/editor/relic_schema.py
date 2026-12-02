"""Relic's attribute templates from the CoH2 Tools (assets\\data\\attributes\\templates\\*.xml): help text and
limits per blueprint field (editor spec section 2). Stock VALUES never come from here: the game files are the
truth (the Tools XML may be older than the patch)."""
import os
import re
import xml.etree.ElementTree as ET

TEMPLATES = os.path.join("assets", "data", "attributes", "templates")
_STEP = re.compile(r"([^.\[\]]*)((?:\[\d+\])*)")
_CONTAINERS = ("template", "list", "group", "template_reference")


def default_tools_dir(game_dir):
    d = os.path.join(os.path.dirname(os.path.abspath(game_dir)), "Company of Heroes 2 Tools")
    return d if os.path.isdir(os.path.join(d, TEMPLATES)) else None


def ref_key(ref):
    """'ebpextensions\\health_ext.lua' -> 'ebpextensions\\health_ext'."""
    r = str(ref).replace("/", "\\").strip("\\").lower()
    return r[:-4] if r.endswith(".lua") else r


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if abs(f) < 1e30 else None          # 3.402823E+38 (float max) means "no limit"


def _steps(path):
    out = []
    for raw in path.split("."):
        m = _STEP.fullmatch(raw)
        if not m or not (m.group(1) or m.group(2)):
            return None
        if m.group(1):
            out.append(("key", m.group(1)))
        out += [("index", int(i)) for i in re.findall(r"\[(\d+)\]", m.group(2))]
    return out


class Schema:
    def __init__(self, tools_dir):
        self.root = os.path.join(tools_dir, TEMPLATES)
        if not os.path.isdir(self.root):
            raise FileNotFoundError(f"{self.root}: no Relic attribute templates here")
        self.files = {}
        for d, _, names in os.walk(self.root):
            for n in names:
                if n.lower().endswith(".xml"):
                    full = os.path.join(d, n)
                    self.files[os.path.relpath(full, self.root)[:-4].replace("/", "\\").lower()] = full
        self._base = {}
        for rel in self.files:
            self._base.setdefault(rel.rsplit("\\", 1)[-1], []).append(rel)
        self._parsed = {}

    def template(self, key):
        """Root element of templates\\<key>.xml (full key or a unique base name), or None."""
        key = key.lower()
        if key not in self.files:
            hits = self._base.get(key.rsplit("\\", 1)[-1], [])
            if len(hits) != 1:
                return None
            key = hits[0]
        if key not in self._parsed:
            try:
                self._parsed[key] = ET.parse(self.files[key]).getroot()
            except ET.ParseError:
                self._parsed[key] = None
        return self._parsed[key]

    def _child(self, node, name, depth=0):
        """Child named `name`; also looks inside flat template_references (export_flat), whose fields appear
        directly in the dump (real case: action\\ui_unit_modifier_action -> tables\\ui_info.hotkey_name)."""
        hit = next((c for c in node if (c.get("name") or "").lower() == name), None)
        if hit is not None or depth >= 4:
            return hit
        for c in node:
            if c.tag == "template_reference" and (c.get("export_flat") or "").lower() == "true" and c.get("default"):
                t = self.template(ref_key(c.get("default")))
                hit = self._child(t, name, depth + 1) if t is not None else None
                if hit is not None:
                    return hit
        return None

    def field(self, path, refs=None, root=None):
        """Help for one dump path ('health_ext.hitpoints') or None. refs: {table path: $REF value} of the same
        blueprint (fields.refs_of); a table with a $REF switches to that template (extensions, list items).
        root: template of the whole blueprint when its first path part is a child of it, not a template name
        (weapon blueprints: templates\\weapon.xml holds weapon_bag)."""
        refs = refs or {}
        steps = _steps(path)
        if not steps or steps[0][0] != "key":
            return None
        node, prefix = None, ""
        if root is not None:
            node = self.template(root)
            if node is None:
                return None
        for i, (kind, v) in enumerate(steps):
            if kind == "key":
                prefix = f"{prefix}.{v}" if prefix else v
                nxt = None if node is None else self._child(node, v.lower())
            else:
                prefix = f"{prefix}[{v}]"
                kids = list(node) if node is not None else []
                nxt = kids[0] if len(kids) == 1 else None
            if prefix in refs:
                nxt = self.template(ref_key(refs[prefix]))
            elif i == 0 and root is None:
                nxt = self.template(v)
            if nxt is None:
                return None
            node = nxt
        if len(node) or node.tag in _CONTAINERS:
            return None
        return {"tag": node.tag, "description": node.get("description") or "",
                "min": _num(node.get("min")), "max": _num(node.get("max")), "default": node.get("default")}
