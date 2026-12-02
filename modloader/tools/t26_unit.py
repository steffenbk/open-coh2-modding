"""T-26 light tank: a NEW Soviet vehicle unit (clone of the T-70M) with a Gates of Hell T-26 (1939) body.

Added to the eliteconscripts test mod (both change the Soviet HQ build menu; one mod per launch).
  ebps goh_t26_mp       <- t_70m_mp      pbgid 20,000,003, action ids from 0x50002000
  sbps goh_t26_squad_mp <- t-70m_mp      pbgid 20,000,004, action ids from 0x50003000
  art  art\\armies\\soviet\\vehicles\\goh_t26 <- t70m_light_tank (healthy + tread meshes from GoH)
  HQ   build-menu slot 9 (stock HQ uses 0, 10, 11, 12; 13 crashed the game)
Icons stay the T-70's for now. GoH textures are not available -> plain olive texture.
"""
import os

import numpy as np
from PIL import Image

import rgd_parser
import relic_chunky as rc
import rgt
import goh_vehicle
import goh_t26_cfg
import make_new_unit_mod as u

SRC_EBPS = r"attrib\ebps\races\soviet\vehicles\t_70m\t_70m_mp.rgd"
SRC_SBPS = r"attrib\sbps\races\soviet\vehicles\t-70m\t-70m_mp.rgd"
NEW_EBPS_NAME, NEW_SBPS_NAME = "goh_t26_mp", "goh_t26_squad_mp"
NEW_EBPS = rf"attrib\ebps\races\soviet\vehicles\goh_t26\{NEW_EBPS_NAME}.rgd"
NEW_SBPS = rf"attrib\sbps\races\soviet\vehicles\goh_t26\{NEW_SBPS_NAME}.rgd"
EBPS_PBGID, SBPS_PBGID = 20_000_003, 20_000_004
UI_POSITION = 9
SRC_DIR, SRC = r"art\armies\soviet\vehicles\t70m_light_tank", "t70m_light_tank"
DST_DIR, DST = r"art\armies\soviet\vehicles\goh_t26", "goh_t26"
ARCHIVES = {"ArtSovietEF": "common", "ArtHigh": "art_high", "ArtLow": "art_low"}
TEXTURE_RGB = (78, 86, 52)
TRACK_RGB = (52, 50, 46)          # dark steel, opaque
SQUAD_TEXT = {11006768: "T-26 Light Tank", 11038613: "T-26",
              11006869: "Interwar Soviet light tank with a 45 mm gun. Test unit: Gates of Hell model "
                        "on the CoH2 T-70 skeleton, added by the CoH2 Mod Loader.",
              11140720: "Fast and cheap, thin armour."}
EBPS_TEXT = {11038225: "T-26 Light Tank", 11038226: "Interwar Soviet light tank with a 45 mm gun.",
             11049246: "T-26 Light Tank", 11049083: "Fast and cheap, thin armour."}


def _replace_strings(rgd, old, new):
    n = 0

    def walk(e):
        nonlocal n
        for c in e.value:
            if isinstance(c.value, list):
                walk(c)
            elif c.type == rgd_parser.DT_STRING and old in c.value:
                c.value = c.value.replace(old, new)
                n += 1
    walk(rgd.root)
    return n


def build_attrib(stage, ucs):
    ebps = u.load(SRC_EBPS)
    u.set_pbgid(ebps, EBPS_PBGID)
    n_ids = u.renumber_action_ids(ebps, 0x50002000) - 0x50002000
    n_art = _replace_strings(ebps, SRC_DIR[len("art\\"):] + "\\" + SRC, DST_DIR[len("art\\"):] + "\\" + DST)
    assert n_art >= 3, f"expected the t70m art paths in {SRC_EBPS}, changed {n_art}"
    n_txt = u.retext(ebps.root["ui_ext"], EBPS_TEXT, ucs)
    u.save(ebps, stage, NEW_EBPS)
    print(f"t26 ebps: pbgid {EBPS_PBGID}, {n_ids} action ids, {n_art} art paths, {n_txt} texts")
    sbps = u.load(SRC_SBPS)
    u.set_pbgid(sbps, SBPS_PBGID)
    n_ids = u.renumber_action_ids(sbps, 0x50003000) - 0x50003000
    swapped = 0
    for unit in sbps.root["squad_loadout_ext"]["unit_list"].value:
        for f in unit.value:
            if f.name == "type" and f.value == "t_70m_mp":
                f.value = NEW_EBPS_NAME
                swapped += 1
    assert swapped == 1, swapped
    n_txt = u.retext(sbps.root["squad_ui_ext"], SQUAD_TEXT, ucs)
    u.save(sbps, stage, NEW_SBPS)
    print(f"t26 sbps: pbgid {SBPS_PBGID}, {n_ids} action ids, loadout -> {NEW_EBPS_NAME}, {n_txt} texts")


def add_hq_entry(items):
    template = next(i for i in items.value
                    if any(f.name == "squad" and f.value == "conscript_squad_mp" for f in i.value))
    entry = u.clone(template)
    for f in entry.value:
        if f.name == "squad":
            f.value = NEW_SBPS_NAME
        elif f.hash == u.UI_POSITION_HASH:
            f.value = UI_POSITION
    items.value.append(entry)


def build_art(stages):
    veh = goh_vehicle.GohVehicle(goh_t26_cfg.GOH_T26)
    for archive, group in ARCHIVES.items():
        for rel, data in u.stock_files(archive, SRC_DIR).items():
            name = os.path.basename(rel)
            dst = os.path.join(DST_DIR, DST + name[len(SRC):])
            if name.endswith(".rgm"):
                cf = rc.ChunkyFile.parse(data)
                rc.retexture(cf, os.path.join(SRC_DIR, SRC), os.path.join(DST_DIR, DST), keep_foreign=True)
                rep = veh.apply(cf)
                print(f"t26 {archive} {os.path.basename(dst)}: {rep['vertices']} vertices, turret shifted "
                      f"{rep['turret_shift_m']:.2f} m, gun {rep['gun_shift_m']:.2f} m, {len(rep['bones_used'])} bones")
                data = cf.to_bytes()
            elif name in (SRC + "_dif.rgt", SRC + "_nrm.rgt", SRC + "_treads_dif.rgt"):
                # treads: the stock tread sheet is 27% transparent (track-link gaps, format 22 = DXT1 with
                # 1-bit alpha); with GoH uvs that cut random holes into the tracks (2026-10-03) -> opaque
                tex = rgt.Rgt.parse(data)
                if name.endswith("_dif.rgt"):
                    rgb = TRACK_RGB if "_treads_" in name else TEXTURE_RGB
                    noise = np.random.default_rng(2).normal(0, 6, (512, 512, 1))
                    img = np.clip(np.array(rgb, float) + noise, 0, 255)
                    img = Image.fromarray(np.dstack([img, np.full((512, 512), 255)]).astype(np.uint8), "RGBA")
                else:
                    med = np.median(np.asarray(tex.image()).reshape(-1, 4), 0).astype(np.uint8)
                    img = Image.new("RGBA", (512, 512), tuple(int(x) for x in med))
                tex.replace_image(img, "tool:" + dst[:-4] + ".tga")
                data = tex.to_bytes()
            elif name.endswith(".abp"):
                assert data.count(f'"{SRC}"'.encode()) == 1
                data = data.replace(f'"{SRC}"'.encode(), f'"{DST}"'.encode())
            out = os.path.join(stages[group], dst)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(data)
