"""Where the game is: asked once, kept in coh2mod.ini in the config folder (HOME).
HOME: COH2MOD_HOME if set; the frozen coh2mod.exe uses %APPDATA%\\coh2mod (the add-on folder is replaced
on every add-on update and may be read-only); a source run keeps the package folder (as before)."""
import configparser
import os
import sys

from .errors import RecipeError

FROZEN = bool(getattr(sys, "frozen", False))


def home(env=None, frozen=None, package=os.path.dirname(os.path.abspath(__file__))):
    env = os.environ if env is None else env
    frozen = FROZEN if frozen is None else frozen
    if env.get("COH2MOD_HOME"):
        return os.path.abspath(env["COH2MOD_HOME"])
    if frozen:
        return os.path.join(env.get("APPDATA") or os.path.expanduser("~"), "coh2mod")
    return package


HOME = home()                                     # config folder: coh2mod.ini, catalog cache, engine.log
INI = os.path.join(HOME, "coh2mod.ini")
LOG = os.path.join(HOME, "engine.log")


def _write(cp, ini):
    """Write the ini, making its folder first (first run of the frozen engine)."""
    os.makedirs(os.path.dirname(os.path.abspath(ini)), exist_ok=True)
    with open(ini, "w") as f:
        cp.write(f)


def _check(d):
    if not os.path.isfile(os.path.join(d, "RelicCoH2.exe")):
        raise RecipeError(f"{d}: no RelicCoH2.exe here - not the Company of Heroes 2 folder")
    return d


def game_dir(override=None, ini=None, ask=input):
    ini = ini or INI                     # resolved at call time so a patched config.INI is honoured
    cp = configparser.ConfigParser()
    cp.read(ini)
    stored = cp.get("game", "dir", fallback=None)
    if override:
        d = _check(override)
        if stored:              # --game for one run never replaces the stored folder
            return d
    elif stored:
        return _check(stored)
    else:
        if ask is None:      # --json: the add-on has no console, a prompt would hang it
            raise RecipeError('Game folder not set. Run once with --game "<Company of Heroes 2 folder>"')
        try:
            answer = ask("Company of Heroes 2 folder: ")
        except EOFError:   # no console input (started from a .bat, GUI or pipe)
            raise RecipeError('Game folder not set. Run once with --game "<Company of Heroes 2 folder>"') from None
        d = _check(answer.strip().strip('"'))
    cp["game"] = {"dir": d}
    _write(cp, ini)
    return d


PLAY = (("server", "server.exe", "private server folder (ageLANServer, has server.exe)"),
        ("battleserver", "BattleServer.exe", "BattleServer folder (has BattleServer.exe)"))


def play_dirs(server=None, battleserver=None, ini=None, ask=input):
    """(server folder, BattleServer folder): given, stored in [play], or asked once."""
    ini = ini or INI                     # resolved at call time so a patched config.INI is honoured
    cp = configparser.ConfigParser()
    cp.read(ini)
    found = []
    for (key, exe, label), given in zip(PLAY, (server, battleserver)):
        d = given or cp.get("play", key, fallback=None)
        if not d:
            if ask is None:
                raise RecipeError(f'{label} not set. Run once with --{key} "<folder>" '
                                  "(Blender: set it in the CoH2 Tools add-on preferences)")
            try:
                d = ask(f"{label}: ").strip().strip('"')
            except EOFError:
                raise RecipeError(f'{label} not set. Run once with --{key} "<folder>"') from None
        if not os.path.isfile(os.path.join(d, exe)):
            raise RecipeError(f"{d}: no {exe} here")
        found.append(d)
    cp["play"] = {"server": found[0], "battleserver": found[1]}
    _write(cp, ini)
    return tuple(found)
