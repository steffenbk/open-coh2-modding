"""mod.lock: the ids a mod handed out, kept between builds so they never change."""
import json
import os

PBGID_BASE = 20_000_001       # stock max 12,800,002; PBGO loader rejects duplicates
ACTION_BASE = 0x50000000      # stock action ids ~0x40000000 + n; copies MUST get new ones
ACTION_BLOCK = 0x1000         # action ids reserved per new blueprint
TEXT_BASE = 20_000_001        # stock English max 11,215,301
SERVER_ITEM_BASE = 990_001    # mod commanders' server item ids (stock max 400,000,031, none in 990000-9999999)
SERVER_ITEM_END = 999_999


class Lock:
    def __init__(self, path):
        self.path = path
        data = {}
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        self.pbgids = dict(data.get("pbgid", {}))
        self.blocks = dict(data.get("action_block", {}))
        self.texts = dict(data.get("text", {}))
        self.server_items = dict(data.get("server_item", {}))

    def pbgid(self, key):
        if key not in self.pbgids:
            self.pbgids[key] = max(self.pbgids.values(), default=PBGID_BASE - 1) + 1
        return self.pbgids[key]

    def action_base(self, key):
        if key not in self.blocks:
            self.blocks[key] = max(self.blocks.values(), default=-1) + 1
        return ACTION_BASE + self.blocks[key] * ACTION_BLOCK

    def text_id(self, name):
        if name not in self.texts:
            self.texts[name] = max(self.texts.values(), default=TEXT_BASE - 1) + 1
        return self.texts[name]

    def server_item(self, key, taken=()):
        """Server item id of a mod commander: kept per key; new ones skip ids in taken (stock / other keys)."""
        if key not in self.server_items:
            used = set(taken) | set(self.server_items.values())
            n = SERVER_ITEM_BASE
            while n in used:
                n += 1
            if n > SERVER_ITEM_END:
                raise ValueError("no free server item id left (990001-999999)")
            self.server_items[key] = n
        return self.server_items[key]

    def save(self):
        data = {"pbgid": self.pbgids, "action_block": self.blocks, "text": self.texts,
                "server_item": self.server_items}
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=1, sort_keys=True)
            f.write("\n")
