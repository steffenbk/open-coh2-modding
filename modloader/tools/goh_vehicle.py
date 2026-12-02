"""Put a Gates of Hell vehicle body onto a stock CoH2 vehicle model (copy at a new path).

Generalises make_goh_tank_mod.py (T-34, wheels paired 1:1) for vehicles whose wheel layout differs:
  - scale: fixed CoH2 vehicle scale (1.213, fitted on the T-34 pair) so the GoH tank keeps its real
    size relative to other CoH2 vehicles; axis swap GoH (x fwd, y left-negative, z up) -> CoH2 (y, z, x)
  - position: centred on the stock hull in x/z, wheels on the ground (min y of the stock hull mesh)
  - turret and gun subtrees are shifted so their GoH pivots sit on the CoH2 turret / mantlet bones
    (they rotate about those bones in game)
  - each GoH part goes 100% onto one CoH2 bone: rules by GoH bone name, wheels to the nearest CoH2
    wheel/roller bone on the same side, everything else on the chassis
  - GoH tracks replace the geometry of the stock tread meshes (static on the chassis bone)
"""
import os

import numpy as np

import relic_chunky as rc
import rgm_mesh
import rgm_build
import goh_model

COH2_SCALE = 1.213


def _meshes(cf):
    out = []
    for mr in (c for c in cf.walk() if c.tag == b"MRGM"):
        big = max((c for c in mr.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))
        out.append(rgm_mesh.MergedMesh(big.data))
    return out


def _part_bones(mesh):
    skin = [b[0] for b in mesh.skin_bones()]
    bi, bw = mesh.bones()
    res = {}
    for name, idx, _, _ in mesh.parts:
        v = np.unique(idx)
        res[name] = skin[int(np.bincount(bi[v, bw[v].argmax(1)]).argmax())]
    return res


def _rigid(name, pos, nrm, uv, tri, slot):
    n = len(pos)
    return dict(name=name, positions=pos, normals=nrm, uv=np.clip(np.nan_to_num(uv), 0, 1), indices=tri,
                bones=np.tile([slot, 1, 1, 1], (n, 1)).astype(np.uint8),
                weights=np.tile([255, 0, 0, 0], (n, 1)).astype(np.uint8))


def _merge(geo, name, slot):
    pos, nrm, uv, tri, base = [], [], [], [], 0
    for g in geo:
        pos.append(g[0]); nrm.append(g[1]); uv.append(g[2]); tri.append(g[3] + base)
        base += len(g[0])
    return _rigid(name, np.concatenate(pos), np.concatenate(nrm), np.concatenate(uv), np.concatenate(tri), slot)


def _placeholder(name, at, slot):
    return _rigid(name, np.zeros((3, 3)) + at, np.tile([0.0, 1, 0], (3, 1)), np.zeros((3, 2)),
                  np.array([[0, 1, 2]]), slot)


def move_bones(cf, new_world):
    """Move bones (rest pose) to new world positions, rotation unchanged: FOLD SKEL DATA BONE local
    position (row vectors: world = local x parent) and the bind / inverse-bind rows of every merged
    mesh's skin table. Used so wheels spin about their own centre (the game spins a wheel about its
    bone). Returns {name: shift in m}."""
    import struct
    skel = next(c for c in cf.walk() if c.tag == b"SKEL")
    bones = [b for b in skel.children if b.tag == b"BONE"]
    names = [b.name.rstrip(b"\0").decode() for b in bones]
    world, out = [], {}
    for b in bones:                                   # rest world matrices (4x4, row vectors)
        parent = struct.unpack_from("<i", b.data, 0)[0]
        f = struct.unpack_from("<12f", b.data, 8)
        loc = np.eye(4)
        loc[:3, :3] = np.array(f[:9]).reshape(3, 3)
        loc[3, :3] = f[9:12]
        world.append(loc if parent < 0 else loc @ world[parent])
    for name, pos in new_world.items():
        k = names.index(name)
        parent = struct.unpack_from("<i", bones[k].data, 0)[0]
        w = world[k].copy()
        out[name] = float(np.linalg.norm(np.asarray(pos) - w[3, :3]))
        w[3, :3] = pos
        loc = w @ np.linalg.inv(world[parent]) if parent >= 0 else w
        d = bytearray(bones[k].data)
        struct.pack_into("<3f", d, 8 + 36, *loc[3, :3])
        bones[k].data = bytes(d)
    for mr in (c for c in cf.walk() if c.tag == b"MRGM"):
        big = max((c for c in mr.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))
        mesh = rgm_mesh.MergedMesh(big.data)
        r = bytearray(mesh.rest)
        if len(r) < 12 or struct.unpack_from("<I", r, 0)[0] != 3:
            continue
        p = 8 + struct.unpack_from("<I", r, 4)[0]
        n = struct.unpack_from("<I", r, p)[0]
        p += 4
        for _ in range(n):
            f = np.array(struct.unpack_from("<24f", r, p), np.float64)
            ln = struct.unpack_from("<I", r, p + 96)[0]
            name = bytes(r[p + 100:p + 100 + ln]).decode()
            if name in new_world:
                R = f[:9].reshape(3, 3)
                pos = np.asarray(new_world[name], float)
                inv_R = np.linalg.inv(R)
                f[9:12] = pos
                f[12:21] = inv_R.ravel()
                f[21:24] = -pos @ inv_R
                struct.pack_into("<24f", r, p, *f)
            p += 100 + ln
        mesh.rest = bytes(r)
        big.data = mesh.to_bytes()
    return out


class GohVehicle:
    """cfg keys: mdl, hull_part (stock part name in the healthy mesh), tread_parts (stock tread part
    names), rules [(goh bone, coh2 bone)], turret (goh, coh2), gun_pivot (goh, coh2),
    wheel_bones {coh2 bone: role} with role "wheel"/"roller", wheel_roles {goh bone prefix-free name: role},
    track_bones (goh bone names of the tracks)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.bones, self.parts = goh_model.load(cfg["mdl"])
        self.by = {b["name"]: i for i, b in enumerate(self.bones)}

    def chain(self, k):
        out = []
        while k >= 0:
            out.append(self.bones[k]["name"])
            k = self.bones[k]["parent"]
        return out

    def _fit(self, hull_mesh):
        P = hull_mesh.positions().astype(float)
        G = np.concatenate([p["positions"][:, [1, 2, 0]] for p in self.parts]) * COH2_SCALE
        lo, hi = P.min(0), P.max(0)
        glo, ghi = G.min(0), G.max(0)
        t = np.array([(lo[0] + hi[0]) / 2 - (glo[0] + ghi[0]) / 2, lo[1] - glo[1],
                      (lo[2] + hi[2]) / 2 - (glo[2] + ghi[2]) / 2])
        return t

    def apply(self, cf):
        """Rebuild the healthy and tread meshes of cf in place. Returns a report dict."""
        cfg = self.cfg
        meshes = _meshes(cf)
        hi = next(i for i, m in enumerate(meshes) if any(p[0] == cfg["hull_part"] for p in m.parts))
        hull = meshes[hi]
        skin = [b[0] for b in hull.skin_bones()]
        cb = {b[0]: b[1][3].astype(float) for b in hull.skin_bones()}
        t = self._fit(hull)

        def to_coh2(p):
            return p[:, [1, 2, 0]] * COH2_SCALE + t
        gpos = {n: to_coh2(self.bones[i]["world"][:3, 3][None] / goh_model.UNITS_PER_M)[0] for n, i in self.by.items()}
        d_turret = cb[cfg["turret"][1]] - gpos[cfg["turret"][0]]
        d_gun = cb[cfg["gun_pivot"][1]] - (gpos[cfg["gun_pivot"][0]] + d_turret)

        groups, tracks, wheels, moved = {}, [], [], {}
        side_of = {}
        wheel_bones = {b: r for b, r in cfg["wheel_bones"].items() if b in cb}   # low detail may lack some
        for b in wheel_bones:
            side_of[b] = "l" if cb[b][0] < 0 else "r"
        for p in self.parts:
            ch = self.chain(p["bone"])
            pos = to_coh2(p["positions"])
            if cfg["turret"][0] in ch:
                pos = pos + d_turret
            if cfg["gun_pivot"][0] in ch:
                pos = pos + d_gun
            nrm = p["normals"][:, [1, 2, 0]]
            geo = (pos, nrm, p["uv"], p["indices"])
            if ch[0] in cfg["track_bones"]:
                tracks.append((ch[0], geo))
                continue
            target = next((cbn for nm in ch for gb, cbn in cfg["rules"] if nm == gb), None)
            role = cfg["wheel_roles"].get(ch[0])
            if target is None and role:
                wheels.append((role, (pos.min(0) + pos.max(0)) / 2, geo))
                continue
            groups.setdefault(target or "bone_chassis_shaker", []).append(geo)

        # wheels: the game spins a wheel about its BONE, so each wheel bone takes the nearest GoH wheel
        # of its role/side and is moved onto that wheel's centre; leftover GoH wheels (the T-26 has 8 road
        # wheels per side, the T-70 5 bones) are fixed to the chassis (2026-10-03: wheels orbiting bones
        # 9-58 cm away looked wrong in game).
        free = list(range(len(wheels)))
        for b, role in sorted(wheel_bones.items()):
            cand = [k for k in free if wheels[k][0] == role and ("l" if wheels[k][1][0] < 0 else "r") == side_of[b]]
            if not cand:
                continue
            k = min(cand, key=lambda k: np.linalg.norm(wheels[k][1] - cb[b]))
            free.remove(k)
            moved[b] = wheels[k][1]
            groups.setdefault(b, []).append(wheels[k][2])
        for k in free:
            groups.setdefault("bone_chassis_shaker", []).append(wheels[k][2])

        owner = {}                    # coh2 bone -> first stock part on it
        for name, bone in _part_bones(hull).items():
            owner.setdefault(bone, name)
        out, used = [], set()
        for name, idx, _, _ in hull.parts:
            bone = _part_bones(hull)[name]
            slot = skin.index(bone)
            if owner.get(bone) == name and bone in groups:
                out.append(_merge(groups[bone], name, slot))
                used.add(bone)
            else:
                out.append(_placeholder(name, cb["bone_chassis_shaker"], skin.index("bone_chassis_shaker")))
        missing = set(groups) - used
        assert not missing, f"GoH parts for CoH2 bones without a stock part: {missing}"
        rgm_build.build(cf, out, which=hi)

        # treads: GoH track per side into the stock tread mesh of that side
        for ti, m in enumerate(_meshes(cf)):
            names = [p[0] for p in m.parts]
            if len(names) != 1 or names[0] not in cfg["tread_parts"]:
                continue
            tskin = [b[0] for b in m.skin_bones()]
            side = "l" if np.mean(m.positions()[:, 0]) < 0 else "r"
            geo = [g for b, g in tracks if (np.mean(g[0][:, 0]) < 0) == (side == "l")]
            rgm_build.build(cf, [_merge(geo, names[0], tskin.index("bone_chassis_shaker"))], which=ti)
        shifts = move_bones(cf, moved)
        return {"turret_shift_m": float(np.linalg.norm(d_turret)), "gun_shift_m": float(np.linalg.norm(d_gun)),
                "vertices": sum(len(p["positions"]) for p in out), "bones_used": sorted(used),
                "wheel_bones_moved": len(shifts), "wheel_bone_shift_max_m": max(shifts.values(), default=0),
                "static_wheels": len(free)}
