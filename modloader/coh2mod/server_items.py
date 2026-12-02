"""Before play: make the local server's item list, the game's cached copy and the player files know exactly the
mod's own commander ids (2e spec 6). Mod ids 990000-999999; everything else stays stock. Never kills a process.
Proven in game 2026-10-09 (gate commander_gate): list + cache + player file together make a new commander show."""
import glob
import json
import os
import re
import shutil
import struct
import time
import zlib

from . import itemsig
from . import play as playmod
from .errors import RecipeError

CACHE_NAME = "ItemCategoryCache-coh2-coh2.dat"
CACHE_VERSION = 4                            # u32 at the start of the real cache (measured 2026-10-08)
MOD_LO, MOD_HI = 990_000, 999_999
PLAYER_ID_BASE = 2_000_000_000
NAME = re.compile(r"[a-z0-9_]+")             # commander keys (project.py EFFECT_KEY)


def default_cache_dir():
    return os.path.join(os.path.expanduser("~"), "Documents", "My Games", "Company of Heroes 2")


def _mod_items(mod_dir):
    """The mod's items, checked: the file may be hand-edited or come with someone else's mod, and its text goes
    into the server list as is."""
    p = os.path.join(mod_dir, "server_items.json")
    if not os.path.isfile(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            items = json.load(f)["items"]
        ok = isinstance(items, list) and all(
            isinstance(it, dict) and set(it) == {"id", "name", "copy_of"}
            and type(it["id"]) is int and MOD_LO < it["id"] <= MOD_HI
            and isinstance(it["name"], str) and NAME.fullmatch(it["name"])
            and type(it["copy_of"]) is int for it in items)
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise RecipeError(f"{p}: not a server_items.json coh2mod writes (items with id {MOD_LO + 1}-{MOD_HI}, "
                          "name of a-z 0-9 _, copy_of); rebuild the mod")
    return items


def _unpacked(dat):
    """The list bytes in a game cache file, or None when the file is cut or broken (then it is rewritten)."""
    try:
        return zlib.decompress(dat[8:])
    except zlib.error:
        return None


def _ours(i):
    return MOD_LO <= i <= MOD_HI


def _backup(p, stamp, done):
    b = f"{p}.bak-2e-{stamp}"
    if not os.path.exists(b):
        shutil.copy2(p, b)
    done.append(b)


def apply(mod_dir, server_dir, game_dir, cache_dir=None, running=playmod.running, stamp=None):
    items = _mod_items(mod_dir)
    lst = os.path.join(server_dir, "resources", "responses", "coh2", "itemDefinitions.json")
    if not os.path.isfile(lst):
        if items:
            raise RecipeError(f"{lst} not found: this mod adds commanders and needs the private server's item list")
        return ["server items: none"]
    raw = open(lst, "rb").read()
    have_ours = any(_ours(d["id"]) for d in json.loads(raw)["itemDefinitions"])
    if not items and not have_ours and not os.path.isfile(lst + ".stock"):
        return ["server items: none"]
    key = itemsig.relic_key(game_dir)
    stock_p = lst + ".stock"
    if os.path.isfile(stock_p):
        stock = open(stock_p, "rb").read()
    elif itemsig.check(raw, key) and not have_ours:
        stock = raw
    else:
        raise RecipeError("server item list is not stock and no stock copy exists "
                          f"({stock_p}); put the original itemDefinitions.json back")
    try:
        wanted = itemsig.add_items(stock, items, key)
    except ValueError as e:
        raise RecipeError(f"server item list: {e}") from None
    cache_dir = cache_dir or default_cache_dir()
    cache = os.path.join(cache_dir, CACHE_NAME)
    want_ids = {it["id"] for it in items}
    players = sorted(glob.glob(os.path.join(server_dir, "resources", "userData", "coh2", "*.json")))
    new_players = {}
    for p in players:
        praw = open(p, "rb").read()
        tail = praw[len(praw.rstrip()):]         # the server's Go encoder ends the file with "\n" (measured)
        u = json.loads(praw)
        inv = u["data"]["items"]["data"]
        drop = [k for k, v in inv.items() if _ours(v["DefinitionId"]) and v["DefinitionId"] not in want_ids]
        owned = {v["DefinitionId"] for v in inv.values()}
        add = [it for it in items if it["id"] not in owned]
        if not drop and not add:
            continue
        for k in drop:
            del inv[k]
        for it in add:
            tpl = next((v for v in inv.values() if v["DefinitionId"] == it["copy_of"]), None)
            new = dict(tpl) if tpl else {"Metadata": {}, "DurabilityCount": 1,
                                         "CreationDate": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                         "TradeId": -1, "PermissionFlags": 63, "MaxCharges": -1}
            pid = PLAYER_ID_BASE + it["id"]
            if str(pid) in inv:
                raise RecipeError(f"{p}: item id {pid} is taken by another item")
            new.update(Id=pid, DefinitionId=it["id"])
            inv[str(pid)] = new
        new_players[p] = (json.dumps(u, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + tail,
                          len(add), len(drop))
    cache_old = open(cache, "rb").read() if os.path.isfile(cache) else None
    cache_new = None
    if cache_old is not None and _unpacked(cache_old) != wanted:
        ver = struct.unpack("<I", cache_old[:4])[0] if len(cache_old) >= 4 else CACHE_VERSION
        cache_new = struct.pack("<II", ver, len(wanted)) + zlib.compress(wanted)
    server_change = raw != wanted or bool(new_players)
    if server_change and running("server.exe"):
        raise RecipeError("the private server is running and its item list must change: close the server window, "
                          "then play again")
    if (server_change or cache_new) and running("RelicCoH2.exe"):
        raise RecipeError("Company of Heroes 2 is running; close it first")
    stamp = stamp or time.strftime("%Y%m%d-%H%M")
    backups = []
    lines = []
    if not os.path.isfile(stock_p):              # first run only; never overwritten
        with open(stock_p, "wb") as f:
            f.write(stock)
    if raw != wanted:
        _backup(lst, stamp, backups)
        with open(lst, "wb") as f:
            f.write(wanted)
        lines.append(f"server item list: {len(items)} mod item(s), crc kept, check passed")
    else:
        lines.append("server item list: already right")
    if cache_old is None:
        lines.append("game cache: none (the game downloads the list)")
    elif cache_new:
        _backup(cache, stamp, backups)
        with open(cache, "wb") as f:
            f.write(cache_new)
        lines.append("game cache: rewritten to the same list")
    else:
        lines.append("game cache: already right")
    if new_players:
        for p, (data, a, d) in new_players.items():
            _backup(p, stamp, backups)
            with open(p, "wb") as f:
                f.write(data)
        lines.append(f"player files: {len(new_players)} changed")
    else:
        lines.append("player files: already right")
    return lines
