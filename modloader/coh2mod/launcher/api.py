"""The launcher page's state object (spec sections 4-6). Each method is one page action; deps holds the module
functions so tests swap them (nothing here starts a process or touches the network itself)."""
import configparser
import os
import sys

from .. import VERSION, config
from ..errors import RecipeError
from . import gamefind, host, install, join, mods, pack


MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def open_launcher(run=None, frozen=None, exe=None):
    """The Mod Editor's "Open launcher" button: start `coh2mod launcher` as its own process (own page, own port)."""
    from .. import play
    frozen = config.FROZEN if frozen is None else frozen
    if frozen:
        exe = exe or sys.executable
        argv, cwd = [exe, "launcher"], os.path.dirname(exe)
    else:
        argv, cwd = [sys.executable, "-m", "coh2mod", "launcher"], MODLOADER
    (run or play._start)(argv, cwd, False)
    return {"opened": True}


def _deps():
    return {"find": gamefind.find, "ips": host.ips, "game_running": mods.game_running, "peek": join.peek,
            "join": join.join, "pack": pack.pack, "install": install.install, "host_start": host.start,
            "apply_config": host.apply_config, "needs_restart": host.needs_restart, "restart": host.restart_server}


class Launcher:
    def __init__(self, ini=None, here=None, deps=None):
        self.ini = ini or config.INI
        # parent of the running exe's folder: a player package keeps package.json there (spec section 5)
        self.here = here or os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
        self.deps = {**_deps(), **(deps or {})}

    # [launcher] in coh2mod.ini: game, host_ip, join_ip
    def _cp(self):
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(self.ini)
        return cp

    def _get(self, key):
        return self._cp().get("launcher", key, fallback=None)

    def _set(self, **kv):
        cp = self._cp()
        if not cp.has_section("launcher"):
            cp.add_section("launcher")
        for k, v in kv.items():
            cp.set("launcher", k, v)
        config._write(cp, self.ini)

    def _game(self):
        g = self._get("game")
        if g and os.path.isfile(os.path.join(g, "RelicCoH2.exe")):
            return g
        return self.deps["find"]()

    def _need_game(self):
        g = self._game()
        if not g:
            raise RecipeError("set the Company of Heroes 2 folder first")
        return g

    def _mod(self, game, mod_id):
        for m in mods.list_mods(game):
            if m["id"] == mod_id:
                return m
        raise RecipeError(f"no mod {mod_id!r} in {os.path.join(game, 'ModLoader', 'mods')}")

    def _play_dirs(self):
        try:
            return config.play_dirs(ini=self.ini, ask=None)
        except RecipeError:
            return None

    def state(self):
        game = self._game()
        package = install.read_package(self.here)
        want = package.get("version_dll_sha256") if isinstance(package, dict) else None
        dirs, box = self._play_dirs(), None
        if dirs:
            box = {"ips": self.deps["ips"](), "ip": self._get("host_ip"), "cert_short": host.cert_sha(dirs[0])[:16],
                   "firewall": host.firewall_command()}
        return {"version": VERSION, "game": game, "mods": mods.list_mods(game) if game else [],
                "loader": gamefind.loader_state(game, want) if game else None, "package": package, "host": box,
                "join_ip": self._get("join_ip")}

    def set_game(self, d):
        self._set(game=config._check((d or "").strip().strip('"')))
        return self.state()

    def pack(self, mod_id):
        game = self._need_game()
        desktop = os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), "Desktop")
        return self.deps["pack"](game, mod_id, desktop, pack.launcher_dir())

    def install(self, replace):
        if install.read_package(self.here) is None:
            raise RecipeError("no player package next to this launcher - Install works from the unzipped package")
        try:
            return self.deps["install"](self.here, self._need_game(), replace=bool(replace))
        except install.NeedsConfirm as e:
            return {"confirm": str(e)}

    def host(self, ip, mod_id):
        game = self._need_game()
        dirs = self._play_dirs()
        if not dirs:
            raise RecipeError("Host needs the private server and BattleServer folders (Mod Editor / add-on settings)")
        if self.deps["game_running"]():
            raise RecipeError("close the game first (it reads modloader.ini only at start)")
        ip = (ip or "").strip()
        if ip not in [r["ip"] for r in self.deps["ips"]()]:
            raise RecipeError(f"{ip or 'empty'}: not an IP of this PC - pick one from the list")
        mod = self._mod(game, mod_id)
        res = self.deps["apply_config"](dirs[0], ip)
        self._set(host_ip=ip)
        if self.deps["needs_restart"](res["changed"]):
            return {"restart": True}
        self.deps["host_start"](game, mod_id, *dirs)
        return {"started": True, "friend": host.friend_text(ip, mod, host.cert_sha(dirs[0]))}

    def restart_server(self):
        dirs = self._play_dirs()
        if not dirs:
            raise RecipeError("no private server folder set")
        self.deps["restart"](dirs[0])
        return {"restarted": True}

    def join(self, ip, mod_id, sha=None):
        ip = join.check_ip(ip)
        game = self._need_game()
        self._mod(game, mod_id)
        if not sha:
            p = self.deps["peek"](game, ip)
            if not p["known"]:
                return {"confirm_cert": p["cert_sha"][:16], "cert_sha": p["cert_sha"]}
            sha = p["cert_sha"]
        res = self.deps["join"](game, ip, mod_id, expect_sha=sha)
        self._set(join_ip=ip)
        return {**res, "cert_short": res["cert_sha"][:16]}
