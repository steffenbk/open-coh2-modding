"""Build the 'eliteconscripts' test mod: a NEW Soviet squad, buildable from the HQ.

Adds (does not replace):
  elite_conscript_soldier_mp  copy of conscript_soldier_mp, new pbgid, hitpoints 80 -> 160
  elite_conscript_squad_mp    copy of conscript_squad_mp, new pbgid, made of the new soldier
and overrides the Soviet HQ (hq_mp) with one extra build-menu entry for the new squad.

Rules this relies on (measured 2026-10-03):
  - squads reference entities by instance NAME (squad_loadout_ext.unit_list[].type);
  - the PBGO loader rejects duplicate pbgids, so new units need unused ones
    (stock max is 12,800,002; mods use 20,000,000+);
  - a mod archive placed after stock wins for the same path and may add new paths;
  - text fields (screen_name, help_text, ...) are integer string ids looked up in .ucs
    files. The loader merges the mod's Locale\\English\\*.ucs with the game's; a mod file
    must use ids above every game id (game max 11,215,301; mods use 20,000,000+).

Usage: python make_new_unit_mod.py [game_dir]
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "relic_formats"))

import rgd_parser  # noqa: E402
from rgd_parser import RgdEntry, DT_STRING  # noqa: E402
from build_gamemode_sga import build_stripped_attrib_sga, build_data_sga  # noqa: E402
from make_test_mods import write_mod_ini  # noqa: E402

GAME_DIR = next((a for a in sys.argv[1:] if not a.startswith("--")), None) or r"G:\SteamLibrary\steamapps\common\Company of Heroes 2"
ATTRIB = r"C:\tmp\attrib_full"

PBGID_HASH = 0x913614F7          # "pbgid"
SPAWN_ITEMS_HASH = 0xFD9A8BD0    # spawner_ext list of build-menu entries
UI_POSITION_HASH = 0xB72D3D3B    # build-menu grid cell of an entry

SRC_SOLDIER = r"attrib\ebps\races\soviet\soldiers\conscript_soldier\conscript_soldier_mp.rgd"
SRC_SQUAD = r"attrib\sbps\races\soviet\soldiers\conscript_squad\conscript_squad_mp.rgd"
SRC_HQ = r"attrib\ebps\races\soviet\buildings\base_building\hq\hq_mp.rgd"

NEW_SOLDIER = "elite_conscript_soldier_mp"
NEW_SQUAD = "elite_conscript_squad_mp"
NEW_SOLDIER_PATH = rf"attrib\ebps\races\soviet\soldiers\elite_conscript_soldier\{NEW_SOLDIER}.rgd"
NEW_SQUAD_PATH = rf"attrib\sbps\races\soviet\soldiers\elite_conscript_squad\{NEW_SQUAD}.rgd"

NEW_SOLDIER_PBGID = 20_000_001
NEW_SQUAD_PBGID = 20_000_002
for _a in sys.argv:
    if _a.startswith("--pbgid-base="):   # experiment switch: soldier = base, squad = base + 1
        NEW_SOLDIER_PBGID = int(_a.split("=", 1)[1])
        NEW_SQUAD_PBGID = NEW_SOLDIER_PBGID + 1
MOD_TEXT_BASE = 20_000_001        # first string id of this mod's .ucs

# stock string id -> new text. Applied to the squad's squad_ui_ext / soldier's ui_ext.
SQUAD_TEXT = {
    11006679: "Elite Conscript Squad",                                  # screen_name
    11045776: "Elite Conscripts",                                       # short name (0xDAD7139F)
    11007044: "Hardened conscripts with twice the health of a regular squad. "
              "Test unit added by the CoH2 Mod Loader.",               # help_text
    11009064: "Tough troops. Effective when fighting in cover.",        # extra_text
    11038704: "Twice the hitpoints of regular conscripts.",            # 0x2B1FA45D
}
SOLDIER_TEXT = {
    11007040: "Elite conscript: double the hitpoints of a regular conscript.",  # help_text
}
# Icons: string fields in squad_ui_ext. "ModIcons_<domain>_..." classes come from the mod's
# icon SWF (make_icon_swf.py); domain = mod id without "_". Art: tools/art/eliteconscripts/.
ICON_DOMAIN = "eliteconscripts"
SQUAD_ICONS = {   # stock value -> (new class name, art file)
    "Icons_units_unit_soviet_conscript_03": (f"ModIcons_{ICON_DOMAIN}_icon", "icon.png"),
    "Icons_portraits_unit_soviet_conscript_w_portrait": (f"ModIcons_{ICON_DOMAIN}_portrait_w", "portrait_w.png"),
    "Icons_portraits_unit_soviet_conscript_s_portrait": (f"ModIcons_{ICON_DOMAIN}_portrait_s", "portrait_s.png"),
    # symbol: the marker above the squad (Decorators_SquadDecorator symbolIcon), 36x36
    "Icons_symbols_unit_soviet_conscript_03_symbol": (f"ModIcons_{ICON_DOMAIN}_symbol", "symbol.png"),
}
SOLDIER_ICONS = {   # the soldier's own ui_ext uses the _02 variants
    "Icons_units_unit_soviet_conscript_02": SQUAD_ICONS["Icons_units_unit_soviet_conscript_03"],
    "Icons_symbols_unit_soviet_conscript_02_symbol": SQUAD_ICONS["Icons_symbols_unit_soviet_conscript_03_symbol"],
}
# The UI opens icon SWFs through the game file system, which only reads mounted aliases
# ("DATA:..."; loose folders are not mounted for data), so the SWF ships in a data archive.
ICON_SWF = r"ui\modicons\eliteconscripts\icons.swf"   # path inside the data archive
# Model: an own copy of the conscript model at its own path (art spec 2026-10-03-coh2-unit-art-design.md).
# The soldier's model field (0x92B8C01E) names an .abp; its main mesh name picks <name>.rgm/.rgo in
# the same folder, and <folder>\skins\winter\<name>.rgm on winter maps. Stock keeps high/low meshes
# in ArtHigh/ArtLow ([data:art_high]/[data:art_low]) and the rest in ArtSovietEF ([data:common]).
MODEL_FIELD_HASH = 0x92B8C01E
MODEL_SRC_DIR = r"art\armies\soviet\soldiers\conscript"
MODEL_DST_DIR = r"art\armies\soviet\soldiers\elite_conscript"
MODEL_SRC_ABP = "conscript_newrifle.abp"
MODEL_OLD, MODEL_NEW = "conscript", "elite_conscript"   # main mesh / file name prefix
MODEL_ARCHIVES = {          # stock archive -> mod data group
    "ArtSovietEF": "common", "ArtHigh": "art_high", "ArtLow": "art_low",
}
MODEL_ART = {               # texture (relative to the model folder) -> own PNG (art/eliteconscripts/model,
    "elite_conscript_dif.rgt": "elite_conscript_dif.png",               # made by make_model_art.py)
    r"skins\winter\elite_conscript_dif.rgt": "winter_elite_conscript_dif.png",
}
# Own character (glTF, rigged): replaces the body in every mesh copy; None = bulk_up test instead.
# Hat/accessory parts become invisible placeholders; the motion tree drops "basehead" so the stock
# head is not drawn on top of the character's own head (Relic's proxy_newmotiontree does the same).
MODEL_CHARACTER = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--character=")),
                       r"<downloads>\japan-soldier\source\japan soldier.gltf")
if MODEL_CHARACTER.lower() == "none":
    MODEL_CHARACTER = None
MOTION_TREE_SRC = r"art\armies\common\newmotiontree.abp"           # in ArtArmies
MOTION_TREE_DST = r"art\armies\common\elite_newmotiontree.abp"     # same folder: relative paths stay valid
if MODEL_CHARACTER:
    MODEL_ART = {
        "elite_conscript_dif.rgt": "character_dif.png",
        r"skins\winter\elite_conscript_dif.rgt": "character_dif.png",
        "elite_conscript_nrm.rgt": "character_nrm.png",
        r"skins\winter\elite_conscript_nrm.rgt": "character_nrm.png",
    }
NEW_UI_POSITION = 10            # conscripts 12, engineers 11, truck 0. 13 crashed the game
                                  # (HQ build-menu check, 2026-10-03): grid is likely 0-12


def load(rel):
    return rgd_parser.RgdFile.load(os.path.join(ATTRIB, rel))


def root_entry(rgd, h):
    for e in rgd.root.value:
        if e.hash == h:
            return e
    raise KeyError(hex(h))


def set_pbgid(rgd, value):
    entry = root_entry(rgd, PBGID_HASH)
    old = entry.value
    entry.value = value
    return old


ACTION_ID_HASH = 0x3251A3EE      # "id" of an action table
MOD_ACTION_ID_BASE = 0x50000000   # stock action ids are ~0x40000000 + n (max 1,073,776,410)


def renumber_action_ids(rgd, next_id):
    """Give every action in a copied blueprint a fresh id. The game keeps ONE action per
    (blueprint type, id) in a global registry and DELETES the old action when an id is
    loaded again, so a copy that keeps the source's ids frees the source
    unit's actions -> use-after-free. Returns the next free id."""
    def walk(e):
        nonlocal next_id
        if isinstance(e.value, list):
            for c in e.value:
                if c.hash == ACTION_ID_HASH and c.type == rgd_parser.DT_INTEGER:
                    c.value = next_id
                    next_id += 1
                walk(c)
    walk(rgd.root)
    return next_id


def retext(table, mapping, ucs):
    """Point every integer field in table whose value is a key of mapping at a new mod
    string id, and record id -> text in ucs. Returns how many fields changed."""
    changed = 0

    def walk(e):
        nonlocal changed
        for c in e.value:
            if isinstance(c.value, list):
                walk(c)
            elif c.type == rgd_parser.DT_INTEGER and c.value in mapping:
                new_id = MOD_TEXT_BASE + len(ucs)
                ucs[new_id] = mapping[c.value]
                c.value = new_id
                changed += 1
    walk(table)
    return changed


def reicon(table, mapping):
    """Swap stock icon names (string fields) for mod icon class names. Returns count."""
    changed = 0

    def walk(e):
        nonlocal changed
        for c in e.value:
            if isinstance(c.value, list):
                walk(c)
            elif c.type == DT_STRING and c.value in mapping:
                c.value = mapping[c.value][0]
                changed += 1
    walk(table)
    return changed


def write_icon_swf(path):
    from PIL import Image
    from make_icon_swf import build_icon_swf
    art = os.path.join(HERE, "art", "eliteconscripts")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    icons = {cls: Image.open(os.path.join(art, png))
             for cls, png in list(SQUAD_ICONS.values()) + list(SOLDIER_ICONS.values())}
    return build_icon_swf(path, icons)


MODEL_BULK = 1.35            # body vertices pushed out from their main bone by this factor
MODEL_BULK_PARTS = ("conscript", "conscript_LOD1", "conscript_LOD2")


def bulk_up(cf, factor, part_names):
    """Mesh edit test: move every vertex of the named parts away from its dominant bone's segment
    (bone -> its children in the skeleton) by factor. Limbs get thicker but stay on their bones,
    so animation must still look right. Returns the number of vertices moved."""
    import numpy as np
    import rgm_mesh
    chunk = rgm_mesh.find(cf)
    mesh = rgm_mesh.MergedMesh(chunk.data)
    skin = mesh.skin_bones()
    names = [b[0] for b in skin]
    bpos = np.array([b[1][3] for b in skin])
    skel = rgm_mesh.skeleton(cf)
    parent_of = {n: (skel[p][0] if p >= 0 else None) for n, p, _ in skel}
    seg_end = []
    for i, n in enumerate(names):
        kids = [names.index(c) for c, par in parent_of.items() if par == n and c in names]
        seg_end.append(bpos[kids].mean(0) if kids else bpos[i])
    seg_end = np.array(seg_end)
    verts = np.unique(np.concatenate([idx for name, idx, _, _ in mesh.parts if name in part_names]))
    assert len(verts), f"no parts named {part_names}"
    pos = mesh.positions()
    bi, bw = mesh.bones()
    dom = bi[np.arange(len(bi)), bw.argmax(1)][verts]
    a, b, P = bpos[dom], seg_end[dom], pos[verts]
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", P - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-9), 0, 1)
    axis = a + t[:, None] * ab
    pos[verts] = axis + (P - axis) * factor
    mesh.set_positions(pos)
    chunk.data = mesh.to_bytes()
    return len(verts)


def stock_files(archive, folder):
    """{rel path: bytes} of the files directly in folder (case-insensitive) of a stock archive."""
    from sga_extract import read_header, read_data_header, build_file_paths, extract_file
    path = os.path.join(GAME_DIR, "CoH2", "Archives", archive + ".sga")
    out = {}
    with open(path, "rb") as f:
        hdr = read_header(f)
        parsed = read_data_header(f, hdr)
        for i, rel in enumerate(build_file_paths(parsed)):
            if os.path.dirname(rel).lower() == folder.lower():
                out[rel] = extract_file(f, parsed["files"][i], hdr["data_offset"])
    return out


def character_art():
    """Write the character's texture atlas (toned to the stock conscript) + normal map into art/eliteconscripts/model."""
    import relic_chunky
    import rgm_mesh
    import char_import
    from PIL import Image
    folder = os.path.join(HERE, "art", "eliteconscripts", "model")
    os.makedirs(folder, exist_ok=True)
    rgm = stock_files("ArtHigh", MODEL_SRC_DIR)[os.path.join(MODEL_SRC_DIR, MODEL_OLD + ".rgm")]
    skin = rgm_mesh.MergedMesh(rgm_mesh.find(relic_chunky.ChunkyFile.parse(rgm)).data).skin_bones()
    ch = char_import.Character(MODEL_CHARACTER, {b[0]: b[1][3].astype(float) for b in skin})
    import normal_map
    import rgt
    ref = rgt.Rgt.parse(stock_files("ArtSovietEF", MODEL_SRC_DIR)[os.path.join(MODEL_SRC_DIR, MODEL_OLD + "_dif.rgt")]).image()
    atlas = normal_map.match_tone(ch.atlas(), ref)     # stock-dark, see match_tone
    atlas.save(os.path.join(folder, "character_dif.png"))
    normal_map.from_diffuse(atlas).save(os.path.join(folder, "character_nrm.png"))


def put_character(cf):
    """Replace the body parts of a conscript mesh copy with MODEL_CHARACTER (retargeted onto this
    mesh's skeleton); other parts (hat, accessories) become invisible placeholders."""
    import rgm_mesh
    import rgm_build
    import char_import
    mesh = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
    skin = mesh.skin_bones()
    names = [b[0] for b in skin]
    coh2 = {b[0]: b[1][3].astype(float) for b in skin}
    ch = char_import.Character(MODEL_CHARACTER, coh2)
    ch.retarget()
    ch.coh2_weights(names)
    ch.atlas()
    parts = [ch.coh2_part(name) if name.lower().startswith(MODEL_OLD) else
             char_import.placeholder_part(name, coh2["metarig_pelvis"], names.index("metarig_pelvis"))
             for name, _, _, _ in mesh.parts]
    rgm_build.build(cf, parts)
    return sum(len(p["positions"]) for p in parts), [p["name"] for p in parts if len(p["indices"]) > 1]


def copy_model(stages):
    """Copy the conscript model files to MODEL_DST_DIR under the new name. stages maps a data
    group ("common", "art_high", "art_low") to its stage folder. Returns {group: [rel, ...]}."""
    def is_model_file(name):   # conscript.rgm, conscript_dif.rgt, ... (not conscript_newrifle.abp)
        stem = name.lower()
        return (stem.startswith(MODEL_OLD + ".") or stem.startswith(MODEL_OLD + "_")) and \
            not stem.endswith(".abp") and not stem.startswith((MODEL_OLD + "_hat_", MODEL_OLD + "_head_"))
            # hat/head textures belong to shared gear, not to this mesh (its 5 texture paths)

    import relic_chunky
    import rgt
    from PIL import Image
    if MODEL_CHARACTER:
        character_art()
    written = {g: [] for g in stages}
    retextured = 0
    for archive, group in MODEL_ARCHIVES.items():
        for sub in ("", r"skins\winter"):
            src = os.path.join(MODEL_SRC_DIR, sub) if sub else MODEL_SRC_DIR
            dst_dir = os.path.join(MODEL_DST_DIR, sub) if sub else MODEL_DST_DIR
            for rel, data in stock_files(archive, src).items():
                name = os.path.basename(rel)
                if not is_model_file(name):
                    continue
                new_name = MODEL_NEW + name[len(MODEL_OLD):]
                dst = os.path.join(dst_dir, new_name)
                if name.lower().endswith(".rgm"):   # mesh -> textures in the new folder
                    cf = relic_chunky.ChunkyFile.parse(data)
                    n = len(relic_chunky.retexture(cf, os.path.join(src, MODEL_OLD),
                                                   os.path.join(dst_dir, MODEL_NEW)))
                    assert n == 5, f"{rel}: expected 5 texture paths, changed {n}"
                    if MODEL_CHARACTER:
                        nv, body = put_character(cf)
                        print(f"model: {archive} {dst}: character in {body}, {nv} vertices")
                    else:
                        moved = bulk_up(cf, MODEL_BULK, MODEL_BULK_PARTS)
                        print(f"model: {archive} {dst}: {moved} body vertices bulked x{MODEL_BULK}")
                    data = cf.to_bytes()
                    retextured += 1
                art = MODEL_ART.get(os.path.join(sub, new_name))
                if art:                             # own pixels, same format/mips as stock
                    tex = rgt.Rgt.parse(data)
                    tex.replace_image(Image.open(os.path.join(HERE, "art", "eliteconscripts", "model", art)),
                                      "tool:" + dst[:-4] + ".tga")
                    data = tex.to_bytes()
                    written.setdefault("own_textures", []).append(dst)
                out = os.path.join(stages[group], dst)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with open(out, "wb") as f:
                    f.write(data)
                written[group].append(dst)
    # model blueprint: same parts, main mesh renamed. Relative paths stay valid (same folder depth).
    abp = stock_files("ArtSovietEF", MODEL_SRC_DIR)[os.path.join(MODEL_SRC_DIR, MODEL_SRC_ABP)]
    old_line = f'"{MODEL_OLD}"'.encode()
    assert abp.count(old_line) == 1, f"expected one main mesh line in {MODEL_SRC_ABP}"
    abp = abp.replace(old_line, f'"{MODEL_NEW}"'.encode())
    if MODEL_CHARACTER:   # own motion tree without the stock head
        tree_ref = b"NewMotionTree.abp"
        assert abp.count(tree_ref) == 1, "expected one NewMotionTree reference"
        abp = abp.replace(tree_ref, os.path.basename(MOTION_TREE_DST).encode())
        tree = stock_files("ArtArmies", os.path.dirname(MOTION_TREE_SRC))[MOTION_TREE_SRC]
        head = b'"base\\\\basehead\\\\basehead",'
        assert tree.count(head) == 1, "expected one basehead line in newmotiontree.abp"
        out = os.path.join(stages["common"], MOTION_TREE_DST)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as f:
            f.write(tree.replace(head, b"--" + head + b"  -- own head in the character mesh"))
        written["common"].append(MOTION_TREE_DST)
    dst = os.path.join(MODEL_DST_DIR, MODEL_NEW + ".abp")
    with open(os.path.join(stages["common"], dst), "wb") as f:
        f.write(abp)
    written["common"].append(dst)
    assert retextured == 4, f"expected 4 meshes (high/low x summer/winter), retextured {retextured}"
    assert len(written.get("own_textures", [])) == len(MODEL_ART), written.get("own_textures")
    return written


def write_ucs(path, ucs):
    """Same format as the game's RelicCoH2.English.ucs: UTF-16LE with BOM, id TAB text CRLF."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = "".join(f"{i}\t{t}\r\n" for i, t in sorted(ucs.items()))
    with open(path, "wb") as f:
        f.write(b"\xff\xfe" + text.encode("utf-16-le"))


def clone(entry):
    new = RgdEntry(hash_val=entry.hash, type_id=entry.type, value=entry.value, name=entry.name, ref=entry.ref)
    if isinstance(entry.value, list):
        new.value = [clone(c) for c in entry.value]
    return new


def save(rgd, stage, rel):
    data = rgd.to_bytes()
    rgd_parser.RgdFile.parse(data)  # must re-parse
    out = os.path.join(stage, rel)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)


def build(stage, parts=("soldier", "squad", "hq"), ucs=None):
    ucs = {} if ucs is None else ucs
    # 1. soldier: new pbgid, double health
    if "soldier" not in parts:
        print("soldier: skipped")
    soldier = load(SRC_SOLDIER)
    old = set_pbgid(soldier, NEW_SOLDIER_PBGID)
    hp = soldier.root["health_ext"]["hitpoints"]
    print(f"soldier: pbgid {old} -> {NEW_SOLDIER_PBGID}, hitpoints {hp.value} -> {hp.value * 2}")
    hp.value = hp.value * 2
    first = MOD_ACTION_ID_BASE
    after = renumber_action_ids(soldier, first)
    print(f"soldier: {after - first} action ids renumbered from {first:#x}")
    n = retext(soldier.root["ui_ext"], SOLDIER_TEXT, ucs)
    print(f"soldier: {n} text fields -> mod string ids")
    n = reicon(soldier.root["ui_ext"], SOLDIER_ICONS)
    assert n == len(SOLDIER_ICONS), f"expected {len(SOLDIER_ICONS)} soldier icon fields, changed {n}"
    print(f"soldier: {n} icon fields -> mod icons")
    old_model = rf"armies\soviet\soldiers\conscript\{MODEL_SRC_ABP[:-4]}"
    new_model = MODEL_DST_DIR[len("art\\"):] + "\\" + MODEL_NEW
    n = 0
    for e in soldier.root.value:
        if isinstance(e.value, list):
            for c in e.value:
                if c.hash == MODEL_FIELD_HASH and c.value == old_model:
                    c.value = new_model
                    n += 1
    assert n == 1, f"expected 1 model field, changed {n}"
    print(f"soldier: model {old_model} -> {new_model}")
    if "--empty-kill-actions" in sys.argv:   # experiment switch
        for e in soldier.root["combat_ext"].value:
            if e.hash == 0xD89D829D:          # "kill_actions"
                print(f"soldier: kill_actions emptied ({len(e.value)} entries removed)")
                e.value = []
    if "soldier" in parts:
        save(soldier, stage, NEW_SOLDIER_PATH)

    # 2. squad: new pbgid, loadout -> new soldier
    squad = load(SRC_SQUAD)
    old = set_pbgid(squad, NEW_SQUAD_PBGID)
    swapped = 0
    for unit in squad.root["squad_loadout_ext"]["unit_list"].value:
        for field in unit.value:
            if field.name == "type" and field.type == DT_STRING and field.value == "conscript_soldier_mp":
                field.value = NEW_SOLDIER
                swapped += 1
    assert swapped == 1, f"expected 1 loadout entry, changed {swapped}"
    print(f"squad: pbgid {old} -> {NEW_SQUAD_PBGID}, loadout -> {NEW_SOLDIER}")
    first = MOD_ACTION_ID_BASE + 0x1000
    after = renumber_action_ids(squad, first)
    print(f"squad: {after - first} action ids renumbered from {first:#x}")
    n = retext(squad.root["squad_ui_ext"], SQUAD_TEXT, ucs)
    assert n == len(SQUAD_TEXT), f"expected {len(SQUAD_TEXT)} squad text fields, changed {n}"
    print(f"squad: {n} text fields -> mod string ids")
    n = reicon(squad.root["squad_ui_ext"], SQUAD_ICONS)
    assert n == len(SQUAD_ICONS), f"expected {len(SQUAD_ICONS)} squad icon fields, changed {n}"
    print(f"squad: {n} icon fields -> mod icons")
    if "squad" in parts:
        save(squad, stage, NEW_SQUAD_PATH)

    # 3. HQ: add a build-menu entry for the new squad
    if "hq" not in parts:
        print("hq: skipped")
        return
    hq = load(SRC_HQ)
    items = None
    for e in hq.root["spawner_ext"].value:
        if e.hash == SPAWN_ITEMS_HASH:
            items = e
    template = next(i for i in items.value
                    if any(f.name == "squad" and f.value == "conscript_squad_mp" for f in i.value))
    entry = clone(template)
    for f in entry.value:
        if f.name == "squad":
            f.value = NEW_SQUAD
        elif f.hash == UI_POSITION_HASH:
            f.value = NEW_UI_POSITION
    items.value.append(entry)
    import t26_unit
    t26_unit.add_hq_entry(items)
    print(f"hq: build menu now {[next(f.value for f in i.value if f.name == 'squad') for i in items.value]}")
    save(hq, stage, SRC_HQ)


if __name__ == "__main__":
    mod_dir = os.path.join(GAME_DIR, "ModLoader", "mods", "eliteconscripts")
    stage = os.path.join(HERE, "..", "build", "stage_eliteconscripts")
    shutil.rmtree(stage, ignore_errors=True)
    parts = tuple(a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--parts="))
    ucs = {}
    build(stage, parts[0] if parts else ("soldier", "squad", "hq"), ucs)
    import t26_unit
    t26_unit.build_attrib(stage, ucs)
    locale = os.path.join(mod_dir, "Locale", "English")
    shutil.rmtree(locale, ignore_errors=True)
    write_ucs(os.path.join(locale, "eliteconscripts.English.ucs"), ucs)
    print(f"text: {len(ucs)} strings, ids {min(ucs)}-{max(ucs)}")
    data_stage = os.path.join(HERE, "..", "build", "stage_eliteconscripts_data")
    shutil.rmtree(data_stage, ignore_errors=True)
    size = write_icon_swf(os.path.join(data_stage, ICON_SWF))
    print(f"icons: {ICON_SWF} ({size:,} bytes), classes {[c for c, _ in SQUAD_ICONS.values()]}")
    art_stages = {"common": data_stage}
    for group in ("art_high", "art_low"):
        art_stages[group] = os.path.join(HERE, "..", "build", f"stage_eliteconscripts_{group}")
        shutil.rmtree(art_stages[group], ignore_errors=True)
    model = copy_model(art_stages)
    for group, rels in model.items():
        print(f"model [{group}]: {len(rels)} files: {sorted(os.path.basename(r) for r in rels)}")
    assert all(model.values()), "a model data group got no files"
    t26_unit.build_art(art_stages)
    shutil.rmtree(os.path.join(mod_dir, "UI"), ignore_errors=True)   # old loose-file layout
    os.makedirs(os.path.join(mod_dir, "Archives"), exist_ok=True)
    build_data_sga(data_stage, os.path.join(mod_dir, "Archives", "EliteConscriptsData.sga"), "eliteconscriptsdata")
    build_data_sga(art_stages["art_high"], os.path.join(mod_dir, "Archives", "EliteConscriptsArtHigh.sga"),
                   "eliteconscriptsarthigh")
    build_data_sga(art_stages["art_low"], os.path.join(mod_dir, "Archives", "EliteConscriptsArtLow.sga"),
                   "eliteconscriptsartlow")
    build_stripped_attrib_sga(stage, os.path.join(mod_dir, "Archives", "EliteConscriptsAttrib.sga"))
    write_mod_ini(mod_dir, "[mod]\nid = eliteconscripts\nname = Elite Conscripts (new unit test)\n"
                           "version = 1\nauthor = modloader\n"
                           f"icons = {ICON_SWF}\n\n"
                           "[attrib:common]\narchive = Archives\\EliteConscriptsAttrib\n\n"
                           "[data:common:01]\narchive = Archives\\EliteConscriptsData\n\n"
                           "[data:art_high:01]\narchive = Archives\\EliteConscriptsArtHigh\n\n"
                           "[data:art_low:01]\narchive = Archives\\EliteConscriptsArtLow\n\n"
                           "[locale:English]\nfolder = Locale\\English\n")
    print("eliteconscripts ->", mod_dir)
