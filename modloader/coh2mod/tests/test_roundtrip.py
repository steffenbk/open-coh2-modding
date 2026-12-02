import csv

from coh2mod import roundtrip
from coh2mod.tests.test_model_gltf import CONSCRIPT, SIGN, T34, stock


ACCEPTED = ("used lists differ", "bone triangle lists differ", "boxes differ")   # user, 2026-10-04


def clean_or_accepted(row):
    """Mesh data equal; only diffs the user accepted (spec "Round-trip results") may remain."""
    return row["result"] in ("identical", "same-data") or (
        row["result"] == "fail" and all(any(a in note for a in ACCEPTED) for note in row["detail"].split("; ")))


def test_compare_stock_with_itself_is_identical(fs):
    assert roundtrip.compare(stock(fs, SIGN), stock(fs, SIGN))[0] == "identical"


def test_compare_spots_moved_vertex(fs):
    import numpy as np
    from coh2mod import _deps  # noqa: F401
    import rgm_mesh
    cf = stock(fs, SIGN)
    big = rgm_mesh.find(cf)
    mesh = rgm_mesh.MergedMesh(big.data)
    p = mesh.positions()
    p[0, 0] += 1.0
    mesh.set_positions(p)
    big.data = mesh.to_bytes()
    result, detail = roundtrip.compare(stock(fs, SIGN), cf)
    assert result == "fail" and "position" in detail


def test_compare_names_the_small_block_section(fs):
    # the per-part used-slot list is the one section we cannot always rebuild (rule fits 98.6% of
    # parts, 2026-10-04), so the table must say when only that differs
    from coh2mod import model_gltf
    cf = stock(fs, CONSCRIPT)
    m = model_gltf.merged_meshes(cf)[0][0]
    small = min((c for c in m.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))
    data = bytearray(small.data)
    data[-1] = (data[-1] + 1) % 256             # last used slot of the last part
    small.data = bytes(data)
    result, detail = roundtrip.compare(stock(fs, CONSCRIPT), cf)
    assert result == "fail" and "used lists differ in 1/" in detail


def _mutate(fs, rel, fn):
    from coh2mod import model_gltf
    cf = stock(fs, rel)
    fn(model_gltf.merged_meshes(cf)[0])
    return roundtrip.compare(stock(fs, rel), cf)


def test_compare_sees_boxes_bone_lists_part_info_and_normal_byte4(fs):
    # final review 2026-10-04: these were never compared, so a change there still read "same-data"
    def box(mm):
        b = next(c for c in mm[0].children if c.tag == b"BVOL")
        b.data = b.data[:-1] + bytes([(b.data[-1] + 1) % 256])

    def idxl(mm):
        bimp = next(c for c in mm[0].children if c.tag == b"BIMP")
        x = bimp.children[0]
        x.data = x.data[:-1] + bytes([(x.data[-1] + 1) % 256])

    def part(what):
        def fn(mm):
            mesh = mm[2]
            if what == "flag":
                mesh.parts[0][3] ^= 1
            elif what == "center":
                c = list(mesh.parts[0][2])
                c[0] += 0.5
                mesh.parts[0][2] = tuple(c)
            else:
                o = mesh.offset(3) + 3
                mesh.vertices[0, o] ^= 1
            mm[1].data = mesh.to_bytes()
        return fn

    for fn, word in ((box, "boxes"), (idxl, "bone triangle lists"), (part("flag"), "flag"),
                     (part("center"), "center"), (part("n4"), "normal")):
        result, detail = _mutate(fs, CONSCRIPT, fn)
        assert result == "fail" and word in detail, (word, detail)


def test_check_one_rows(fs, tmp_path):
    for rel, kind in ((CONSCRIPT, "soldier"), (T34, "vehicle"), (SIGN, "prop")):
        row = roundtrip.check_one(fs, "ArtHigh", rel, str(tmp_path))
        assert row["kind"] == kind
        assert clean_or_accepted(row), row


def test_unknown_vertex_elements_ride_through(fs, tmp_path):
    # usages 14 (4 packed bytes), 10, 6 (RGBA-like): 2,337 + 523 + 163 props and 82 soldier/vehicle
    # rows of the 2026-10-04 table failed with "cannot write vertex element usage N"
    for rel in (r"art\armies\common\base\female_hair_hat\skins\winter\female_hair_hat.rgm",
                r"art\armies\german\projectiles\stuka_rocket\stuka_rocket.rgm",
                r"art\armies\aef\structures\aef_barracks\aef_barracks.rgm"):
        archive = next(a for a in ("ArtHighXP2", "ArtHighXP1", "ArtHigh") if rel.lower() in fs.index(a))
        row = roundtrip.check_one(fs, archive, rel, str(tmp_path))
        assert clean_or_accepted(row), row


def test_wide_unknown_vertex_element_rides_through(fs, tmp_path):
    # usage 14 is 16 bytes on 2 soldiers + 2 vehicles of the 2026-10-04 table (fallshirmjager, pak_40)
    for rel in (r"art\armies\german\soldiers\fallshirmjager\fallshirmjager.rgm",
                r"art\armies\german\vehicles\pak_40\pak_40\pak_40.rgm"):
        row = roundtrip.check_one(fs, "ArtHigh", rel, str(tmp_path))
        assert row["result"] in ("identical", "same-data") or "used lists" in row["detail"], row


def test_zero_normals_stay_zero(fs, tmp_path):
    # bren_carrier mrgm 1 has 14 normals of length 0.007 (bytes 128,127,127): they must not be rescaled
    rel = r"art\armies\british\vehicles\bren_carrier\bren_carrier.rgm"
    archive = next(a for a in ("ArtHighXP2", "ArtHighXP1", "ArtHigh") if rel.lower() in fs.index(a))
    row = roundtrip.check_one(fs, archive, rel, str(tmp_path))
    assert row["result"] in ("identical", "same-data") or "used lists" in row["detail"], row


def test_broken_model_is_a_fail_line_not_a_crash(fs, tmp_path, monkeypatch):
    monkeypatch.setattr(roundtrip.model_gltf, "to_rgm", lambda *a: (_ for _ in ()).throw(KeyError("boom")))
    row = roundtrip.check_one(fs, "ArtHigh", SIGN, str(tmp_path))
    assert row["result"] == "fail" and "KeyError" in row["detail"]


def test_cli_writes_table_with_checksum(game, tmp_path, capsys):
    out = tmp_path / "r.tsv"
    assert roundtrip.main(["--out", str(out), "--match", "sign_shop_06", "--game", game]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8"), delimiter="\t"))
    assert len(rows) == 4            # 2 sign_shop_06 models x ArtHigh + ArtLow (measured 2026-10-04)
    text = capsys.readouterr().out
    assert "total 4" in text and "sum 4" in text
