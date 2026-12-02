"""coh2mod launcher: the player launcher's local page (spec section 4). Same server and rules as the editor."""
import os

from .. import webpage

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
GET = {"state": lambda la, q: la.state()}
POST = {"set_game": lambda la, b: la.set_game(b["dir"]),
        "pack": lambda la, b: la.pack(b["mod"]),
        "install": lambda la, b: la.install(b.get("replace", False)),
        "host": lambda la, b: la.host(b["ip"], b["mod"]),
        "restart_server": lambda la, b: la.restart_server(),
        "join": lambda la, b: la.join(b["ip"], b["mod"], b.get("sha"))}


def make_server(launcher, port=0):
    return webpage.make_server(launcher, GET, POST, STATIC, port, bug_name="launcher")


def run(launcher, open_browser=True, out=None):
    webpage.run(make_server(launcher), "Mod Launcher", open_browser, out)
