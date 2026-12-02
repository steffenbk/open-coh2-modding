"""Build the 'gohtank' test mod: the stock Soviet T-34/76 gets a Gates of Hell T-34/76 (1942) body.

Copies the CoH2 t34_76 model to art\\armies\\soviet\\vehicles\\goh_t34_76 (like the conscript copy in
make_new_unit_mod.py), rebuilds the HEALTHY mesh (1 of 5 MRGMs; treads, wreck and broken-tread meshes
stay stock) from the GoH parts, and points t_34_76_mp's 4 art paths at the copy.

GoH -> CoH2 (measured 2026-10-03): after GoH's basis bone the tank faces +X, up +Z, left track -Y,
the same handedness as CoH2 (front +Z, up +Y, left -X) -> axis swap (y, z, x), no mirror.
Scale/offset fitted on the 14 road wheels + turret pivot: uniform 1.213, residual 6-10 cm.
Each GoH part goes 100% onto one CoH2 bone (like Relic's vehicle parts), see BONE_RULES.
GoH tank textures are not in the user's backup -> plain olive texture for now (TEXTURE_RGB).

Usage: python make_goh_tank_mod.py [goh_mdl]
"""
import os
import shutil
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "relic_formats"))

import rgd_parser  # noqa: E402
import relic_chunky as rc  # noqa: E402
import rgm_mesh  # noqa: E402
import rgm_build  # noqa: E402
import rgt  # noqa: E402
import goh_model  # noqa: E402
import make_new_unit_mod as unit  # noqa: E402
from build_gamemode_sga import build_stripped_attrib_sga, build_data_sga  # noqa: E402
from make_test_mods import write_mod_ini  # noqa: E402
from PIL import Image  # noqa: E402

GOH_MDL = next((a for a in sys.argv[1:] if a.endswith(".mdl")),
               r"E:\3D modeller backups\Gates of hell\-vehicle\ussr\tank_medium\t3476_42\t3476_42.mdl")
MOD_ID = "gohtank"
SRC_DIR, SRC = r"art\armies\soviet\vehicles\t34_76", "t34_76"
DST_DIR, DST = r"art\armies\soviet\vehicles\goh_t34_76", "goh_t34_76"
EBPS = r"attrib\ebps\races\soviet\vehicles\t_34\t_34_76_mp.rgd"
HULL_PART = "T34_76_Hull"         # the healthy mesh is the MRGM holding this part (ArtHigh: 2nd, ArtLow: 3rd)
ARCHIVES = {"ArtSovietEF": "common", "ArtHigh": "art_high", "ArtLow": "art_low"}
TEXTURE_RGB = (78, 86, 52)        # Soviet 4BO-ish green until the GoH textures are available
STOCK_PAIRS = [(f"wheel{s}{i}", f"bone_{s}_wheel_0{i}") for s in "lr" for i in range(1, 8)] + \
              [("turret", "bone_turret")]
# first GoH bone name in a part's chain (part bone -> root) that matches decides the CoH2 bone
BONE_RULES = [("gun", "bone_barrel"), ("gun_rot", "bone_mantlet"), ("mgun1", "bone_mantlet"),
              ("mgun", "bone_mg_barrel"), ("mgun_rot", "bone_mg_turret"), ("cover_driver", "bone_76_gunner_hatch"),
              ("turret", "bone_turret")] + \
             [(f"wheel{s}{i}", f"bone_{s}_wheel_0{i}") for s in "lr" for i in range(1, 8)]
SKIP = ("trackl", "trackr")       # CoH2's own animated tread meshes stay


def healthy_index(cf):
    for i, mr in enumerate(c for c in cf.walk() if c.tag == b"MRGM"):
        big = max((c for c in mr.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))
        if any(p[0] == HULL_PART for p in rgm_mesh.MergedMesh(big.data).parts):
            return i, rgm_mesh.MergedMesh(big.data)
    raise ValueError(f"no merged mesh with part {HULL_PART}")


def healthy_mesh(cf):
    return healthy_index(cf)[1]


def fit(goh_bones, coh2_bones):
    gb = {b["name"]: b["world"][:3, 3] / goh_model.UNITS_PER_M for b in goh_bones}
    G = np.array([gb[a][[1, 2, 0]] for a, _ in STOCK_PAIRS])
    C = np.array([coh2_bones[b] for _, b in STOCK_PAIRS])
    Gc, Cc = G - G.mean(0), C - C.mean(0)
    s = (Gc * Cc).sum() / (Gc ** 2).sum()
    t = C.mean(0) - s * G.mean(0)
    return s, t, np.linalg.norm(s * G + t - C, axis=1)


def goh_parts(cf):
    """GoH geometry grouped onto the stock healthy part names (one per CoH2 bone)."""
    mesh = healthy_mesh(cf)
    skin = [b[0] for b in mesh.skin_bones()]
    coh2 = {b[0]: b[1][3].astype(float) for b in mesh.skin_bones()}
    bones, parts = goh_model.load(GOH_MDL)
    s, t, res = fit(bones, coh2)
    bi, bw = mesh.bones()
    part_of_bone = {}                 # CoH2 bone -> first stock healthy part on it
    for name, idx, _, _ in mesh.parts:
        v = np.unique(idx)
        b = skin[int(np.bincount(bi[v, bw[v].argmax(1)]).argmax())]
        part_of_bone.setdefault(b, name)
    groups = {}
    for p in parts:
        chain, k = [], p["bone"]
        while k >= 0:
            chain.append(bones[k]["name"])
            k = bones[k]["parent"]
        if chain[0] in SKIP:
            continue
        target = next((cb for nm in chain for gb, cb in BONE_RULES if nm == gb), "bone_chassis_shaker")
        pos = s * p["positions"][:, [1, 2, 0]] + t
        nrm = p["normals"][:, [1, 2, 0]]
        groups.setdefault(target, []).append((pos, nrm, p["uv"], p["indices"]))
    out = []
    for name, idx, _, _ in mesh.parts:
        bone = next((b for b, n in part_of_bone.items() if n == name), None)
        slot = skin.index(bone) if bone else skin.index("bone_chassis_shaker")
        geo = groups.pop(bone, None) if bone else None
        if not geo:
            out.append(dict(name=name, positions=np.zeros((3, 3)) + coh2["bone_chassis_shaker"],
                            normals=np.tile([0, 1, 0], (3, 1)), uv=np.zeros((3, 2)),
                            bones=np.tile([slot, 1, 1, 1], (3, 1)).astype(np.uint8),
                            weights=np.tile([255, 0, 0, 0], (3, 1)).astype(np.uint8), indices=np.array([[0, 1, 2]])))
            continue
        pos, nrm, uv, tri, base = [], [], [], [], 0
        for g in geo:
            pos.append(g[0]); nrm.append(g[1]); uv.append(g[2]); tri.append(g[3] + base)
            base += len(g[0])
        n = base
        out.append(dict(name=name, positions=np.concatenate(pos), normals=np.concatenate(nrm),
                        uv=np.clip(np.nan_to_num(np.concatenate(uv)), 0, 1), indices=np.concatenate(tri),
                        bones=np.tile([slot, 1, 1, 1], (n, 1)).astype(np.uint8),
                        weights=np.tile([255, 0, 0, 0], (n, 1)).astype(np.uint8)))
    assert not groups, f"GoH parts for bones without a stock part: {list(groups)}"
    return out, s, res


def build_art(stages):
    written = {g: [] for g in stages}
    for archive, group in ARCHIVES.items():
        for rel, data in unit.stock_files(archive, SRC_DIR).items():
            name = os.path.basename(rel)
            new = DST + name[len(SRC):]
            dst = os.path.join(DST_DIR, new)
            if name.endswith(".rgm"):
                cf = rc.ChunkyFile.parse(data)
                rc.retexture(cf, os.path.join(SRC_DIR, SRC), os.path.join(DST_DIR, DST), keep_foreign=True)
                parts, s, res = goh_parts(cf)
                rgm_build.build(cf, parts, which=healthy_index(cf)[0])
                nv = sum(len(p["positions"]) for p in parts)
                print(f"{archive} {new}: healthy mesh from GoH, {nv} vertices, scale {s:.3f}, "
                      f"fit residual max {res.max() * 100:.1f} cm")
                data = cf.to_bytes()
            elif name in (SRC + "_dif.rgt", SRC + "_nrm.rgt"):
                tex = rgt.Rgt.parse(data)
                w = h = 512
                if name.endswith("_dif.rgt"):
                    noise = np.random.default_rng(1).normal(0, 6, (h, w, 1))
                    img = np.clip(np.array(TEXTURE_RGB, float) + noise, 0, 255)
                    img = Image.fromarray(np.dstack([img, np.full((h, w), 255)]).astype(np.uint8), "RGBA")
                else:   # flat: stock vehicle nrm medians
                    med = np.median(np.asarray(tex.image()).reshape(-1, 4), 0).astype(np.uint8)
                    img = Image.new("RGBA", (w, h), tuple(int(x) for x in med))
                tex.replace_image(img, "tool:" + dst[:-4] + ".tga")
                data = tex.to_bytes()
            elif name.endswith(".abp"):
                assert data.count(f'"{SRC}"'.encode()) == 1
                data = data.replace(f'"{SRC}"'.encode(), f'"{DST}"'.encode())
            out = os.path.join(stages[group], dst)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(data)
            written[group].append(new)
    return written


def build_attrib(stage):
    ebps = unit.load(EBPS)
    old = SRC_DIR[len("art\\"):] + "\\" + SRC
    new = DST_DIR[len("art\\"):] + "\\" + DST
    n = 0

    def walk(e):
        nonlocal n
        for c in e.value:
            if isinstance(c.value, list):
                walk(c)
            elif c.type == rgd_parser.DT_STRING and old in c.value:
                c.value = c.value.replace(old, new)
                n += 1
    walk(ebps.root)
    assert n == 4, f"expected 4 t34_76 art paths in {EBPS}, changed {n}"
    unit.save(ebps, stage, EBPS)
    print(f"ebps: {n} art paths -> {new}")


if __name__ == "__main__":
    mod_dir = os.path.join(unit.GAME_DIR, "ModLoader", "mods", MOD_ID)
    build_dir = os.path.join(HERE, "..", "build")
    stages = {g: os.path.join(build_dir, f"stage_{MOD_ID}_{g}") for g in ("common", "art_high", "art_low")}
    attrib = os.path.join(build_dir, f"stage_{MOD_ID}_attrib")
    for d in list(stages.values()) + [attrib]:
        shutil.rmtree(d, ignore_errors=True)
    for g, files in build_art(stages).items():
        print(f"[{g}] {sorted(files)}")
    build_attrib(attrib)
    os.makedirs(os.path.join(mod_dir, "Archives"), exist_ok=True)
    names = {"common": "GohTankData", "art_high": "GohTankArtHigh", "art_low": "GohTankArtLow"}
    for g, n in names.items():
        build_data_sga(stages[g], os.path.join(mod_dir, "Archives", n + ".sga"), n.lower())
    build_stripped_attrib_sga(attrib, os.path.join(mod_dir, "Archives", "GohTankAttrib.sga"))
    write_mod_ini(mod_dir, f"[mod]\nid = {MOD_ID}\nname = GoH T-34/76 test\nversion = 1\nauthor = modloader\n\n"
                           "[attrib:common]\narchive = Archives\\GohTankAttrib\n\n"
                           "[data:common:01]\narchive = Archives\\GohTankData\n\n"
                           "[data:art_high:01]\narchive = Archives\\GohTankArtHigh\n\n"
                           "[data:art_low:01]\narchive = Archives\\GohTankArtLow\n")
    print(f"{MOD_ID} -> {mod_dir}")
