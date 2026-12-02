"""Opening a map building (buildings spec 6.3 / 7): kind 'building', and every texture its .rgm names opens as PNG,
although they live in the set's shared_textures folder, not beside the model."""
import os

from coh2mod import model_gltf, open_cmd

MODEL = r"art\environment\buildings\ardenes_rural\buildings\multisub_3x3x2_01\multisub_3x3x2_01\multisub_3x3x2_01"


def test_open_building_writes_its_shared_textures(fs, game, tmp_path):
    out = tmp_path / "house" / "house.gltf"
    info = open_cmd.open_stock(fs, game, MODEL + ".rgm", str(out))
    extras = model_gltf.read_gltf(str(out))[0]
    assert extras["kind"] == "building" and extras["bones"] == "locked"
    # 18 textures named; the ones the game has as .rgt open, the rest are listed missing: 18 in all
    assert len(info["textures"]) + len(info["missing_textures"]) == 18
    assert "substance_ardenes_rural_dif" in info["textures"]
    assert os.path.isfile(out.parent / "substance_ardenes_rural_dif.png")
    assert extras["copy"] == MODEL[4:].replace("\\", "/")


def test_open_building_by_its_blueprint_name(fs, game, catalog_dir, tmp_path):
    """plaster01_med_2x2x2_01 uses model plaster01_2x2_01 (names differ): extras keep the blueprint name."""
    out = tmp_path / "b" / "b.gltf"
    info = open_cmd.open_stock(fs, game, "plaster01_med_2x2x2_01", str(out), cache_dir=catalog_dir)
    extras = model_gltf.read_gltf(str(out))[0]
    assert info["building"] == extras["building"] == "plaster01_med_2x2x2_01"
    assert extras["kind"] == "building" and extras["unit"] is None
    assert extras["copy"] == "environment/buildings/ardenes_rural/buildings/plaster01_2x2_01/plaster01_2x2_01/plaster01_2x2_01"


def test_model_kind_building_only_for_map_buildings():
    low = r"art\environment\buildings\ardenes_rural\accessories\chimney_01\chimney_01.rgm"
    assert model_gltf.kind_of_path(MODEL + ".rgm") == "building"
    assert model_gltf.kind_of_path(low) == "prop"
    assert model_gltf.kind_of_path(r"art\armies\soviet\soldiers\conscript\conscript.rgm") == "soldier"
