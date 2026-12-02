import json

from coh2mod.ids import Lock, PBGID_BASE, ACTION_BASE, ACTION_BLOCK, TEXT_BASE


def test_hands_out_and_keeps_ids(tmp_path):
    path = str(tmp_path / "mod.lock")
    lock = Lock(path)
    assert lock.pbgid("a") == PBGID_BASE
    assert lock.pbgid("b") == PBGID_BASE + 1
    assert lock.pbgid("a") == PBGID_BASE
    assert lock.action_base("a") == ACTION_BASE
    assert lock.action_base("b") == ACTION_BASE + ACTION_BLOCK
    assert lock.text_id("a:screen_name") == TEXT_BASE
    lock.save()
    again = Lock(path)
    assert again.pbgid("b") == PBGID_BASE + 1
    assert again.pbgid("c") == PBGID_BASE + 2
    assert again.action_base("b") == ACTION_BASE + ACTION_BLOCK
    assert again.text_id("a:screen_name") == TEXT_BASE


def test_prefilled_lock_is_respected(tmp_path):
    path = tmp_path / "mod.lock"
    path.write_text(json.dumps({"pbgid": {"x": 20_000_003}, "action_block": {"x": 2}, "text": {}}))
    lock = Lock(str(path))
    assert lock.pbgid("x") == 20_000_003
    assert lock.pbgid("y") == 20_000_004
    assert lock.action_base("x") == ACTION_BASE + 2 * ACTION_BLOCK
    assert lock.action_base("y") == ACTION_BASE + 3 * ACTION_BLOCK
