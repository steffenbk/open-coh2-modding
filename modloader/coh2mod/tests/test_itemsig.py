import json
import os

import pytest

from coh2mod import itemsig

STOCK = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "third_party", "ageLANServer", "server", "resources",
                     "responses", "coh2", "itemDefinitions.json")


@pytest.fixture(scope="module")
def key(game):
    return itemsig.relic_key(game)


@pytest.fixture(scope="module")
def stock():
    if not os.path.isfile(STOCK):
        pytest.skip("ageLANServer source list not found")
    return open(STOCK, "rb").read()


def test_stock_passes(stock, key):
    assert itemsig.check(stock, key)


def test_add_items_keeps_signature_and_passes(stock, key):
    out = itemsig.add_items(stock, [{"id": 990001, "name": "a_cmdr", "copy_of": 5922},
                                    {"id": 990002, "name": "b_cmdr", "copy_of": 5922}], key)
    assert itemsig.check(out, key)
    assert json.loads(out)["dataSignature"] == json.loads(stock)["dataSignature"]
    defs = {d["id"]: d for d in json.loads(out)["itemDefinitions"]}
    assert defs[990001]["name"] == "a_cmdr" and defs[990002]["categoryIDs"] == defs[5922]["categoryIDs"]
    assert len(defs) == len(json.loads(stock)["itemDefinitions"]) + 2


def test_control_edit_without_fix_fails(stock, key):
    out = itemsig.add_items(stock, [{"id": 990001, "name": "a_cmdr", "copy_of": 5922}], key)
    assert not itemsig.check(out.replace(b'"id":990001', b'"id":990009', 1), key)


def test_add_items_refuses_taken_id_and_unknown_copy(stock, key):
    with pytest.raises(ValueError, match="already"):
        itemsig.add_items(stock, [{"id": 5922, "name": "x", "copy_of": 5922}], key)
    with pytest.raises(ValueError, match="no item"):
        itemsig.add_items(stock, [{"id": 990001, "name": "x", "copy_of": 123456789}], key)


@pytest.mark.parametrize("name", ["kv1_unlock", "supply_item"])
def test_add_items_refuses_name_of_a_stock_item(stock, key, name):
    # review F1: stock item names the build allows as a commander key. kv1_unlock (after 5922 in the list) gave
    # a second item of that name; supply_item (before 5922) crashed fix_crc with AssertionError.
    with pytest.raises(ValueError, match=f"name '{name}' is already"):
        itemsig.add_items(stock, [{"id": 990001, "name": name, "copy_of": 5922}], key)


def test_add_items_empty_is_stock(stock, key):
    assert itemsig.add_items(stock, [], key) == stock
