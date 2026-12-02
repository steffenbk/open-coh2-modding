"""Item-weapons review minors M2, M3, M4, M6 (review.md 2026-10-08), fixed 2026-10-09 on the user's request.
M5 (copy key clash between units) stays: test_key_taken_refused_nothing_written wants that refusal (ledger ruling)."""
import pytest

from coh2mod import project as projectmod
from coh2mod.editor import recipe_stats, weapons
from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_api import _slot, ed  # noqa: F401  (fixture)

UP = "squad_upgrade_ext.upgrades[0]"


def _new(ed, squad, key):
    return ed.new_unit(squad, key, "", "hq_mp", _slot(ed, "hq_mp"))


def _rows_for(ed, key, upgrade):
    return [g for g in ed.weapons(key)["weapons"] if any(r["upgrade"] == upgrade for r in g["items"])]


# M2: an upgrade the modder links by hand in the squad's set is listed too (spec 3: "stock or own copy as built")
def test_hand_linked_stock_upgrade_listed_and_editable(ed):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    sq = ed.unit("it_gren_mp")["squad"]
    recipe_stats.save(sq["file"], sq["table"], sets={UP: "pioneer_flamethrower_mp"})
    lmg = next(g for g in ed.weapons("it_gren_mp")["weapons"] if g["weapon"] == "grenadier_mg42lmg_mp")
    assert lmg["linked"] == "pioneer_flamethrower_mp"                   # stock row stays read-only (Focus 5)
    (g,) = _rows_for(ed, "it_gren_mp", "pioneer_flamethrower_mp")
    assert g["linked"] is None and g["copy"] is None
    w = ed.weapon("it_gren_mp", g["weapon"])
    assert w["readonly"] is False
    w = ed.save_weapon("it_gren_mp", g["weapon"], {"weapon_bag.damage.max": "99"}, w["etags"])
    gk = "it_gren_mp_pioneer_flamethrower_mp_upgrade"
    assert ed.unit("it_gren_mp")["squad"] and w["copy"] is not None
    with open(sq["file"], "rb") as f:
        import tomllib
        d = tomllib.load(f)
    assert d["unit"]["it_gren_mp"]["set"][UP] == gk and gk in d["upgrade"]


# M3: a name with 2+ stock blueprints of that kind is an error naming the path, not a silent skip
def test_ambiguous_upgrade_name_is_an_error():
    root = _Root({"squad_upgrade_ext.upgrades[0]": "twice"})

    def load(kind, name):
        return weapons.AMBIGUOUS if name == "twice" else None
    with pytest.raises(RecipeError, match=r"squad_upgrade_ext\.upgrades\[0\].*'twice'.*more than one stock upgrade"):
        weapons.item_sources(root, load)


def test_ambiguous_item_name_is_an_error():
    root = _Root({"squad_action_apply_ext.actions[0].slot_item": "twice"})

    def load(kind, name):
        return weapons.AMBIGUOUS if kind == "slot_item" else None
    with pytest.raises(RecipeError, match=r"'twice'.*more than one stock slot item"):
        weapons.item_sources(root, load)


class _Root:
    """Stand-in blueprint root for paths.leaves: {path: value}."""
    def __init__(self, leaves):
        self._leaves = leaves


@pytest.fixture(autouse=True)
def _fake_leaves(monkeypatch):
    from coh2mod import paths
    real = paths.leaves

    def leaves(root, *a, **k):
        if isinstance(root, _Root):
            return [(p, type("E", (), {"value": v})()) for p, v in root._leaves.items()]
        return real(root, *a, **k)
    monkeypatch.setattr(paths, "leaves", leaves)


# M4: hand-typed set keys match whatever their letter case (the build matches them that way too)
def test_item_rows_read_hand_keys_any_case():
    src = [{"path": UP, "upgrade": "up", "items": {"it": "w"}, "refs": {"upgrade_bag.actions[0].slot_item": "it"}}]
    own = {"mycopy": {"key": "mycopy", "category": "upgrade", "source": "up",
                      "set": {"Upgrade_Bag.Actions[0].Slot_Item": "myitem"}},
           "myitem": {"key": "myitem", "category": "slot_item", "source": "it", "set": {}}}
    (row,) = weapons.item_rows(src, {"Squad_Upgrade_Ext.Upgrades[0]": "mycopy"}, own)
    assert row["upgrade_copy"] == "mycopy" and row["item_copies"] == {"it": "myitem"} and row["linked"] is None


def test_save_keeps_hand_key_spelling(tmp_path):
    p = tmp_path / "r.toml"
    p.write_text('[upgrade.x]\ncopy = "y"\n\n[upgrade.x.set]\n"Upgrade_Bag.Actions[0].Slot_Item" = "old"\n',
                 encoding="utf-8")
    recipe_stats.save(str(p), "upgrade.x", sets={"upgrade_bag.actions[0].slot_item": "new"})
    import tomllib
    assert tomllib.loads(p.read_text(encoding="utf-8"))["upgrade"]["x"]["set"] == {
        "Upgrade_Bag.Actions[0].Slot_Item": "new"}


# M6: one project load per state of the project files, not several per click
def test_project_loaded_once_until_a_file_changes(ed, monkeypatch):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    calls = []
    real = projectmod.load
    monkeypatch.setattr(projectmod, "load", lambda d: calls.append(d) or real(d))
    ed.weapons("it_gren_mp")
    ed.weapon("it_gren_mp", "grenadier_mg42lmg_mp")
    assert len(calls) <= 1
    w = ed.weapon("it_gren_mp", "grenadier_mg42lmg_mp")
    w = ed.save_weapon("it_gren_mp", "grenadier_mg42lmg_mp", {"weapon_bag.damage.max": "99"}, w["etags"])
    assert w["copy"] == "it_gren_mp_grenadier_mg42lmg_mp"                # the change is seen (cache refreshed)
