"""The v3 editor page's script, as the page loads it: the files named by index.html's <script src="/v3/...">
tags, in that order (static\\v3\\js\\NN-*.js since app.js was split, 2026-11-14)."""
import os
import re

from coh2mod.editor import server

V3 = os.path.join(server.STATIC, "v3")


def script_paths():
    with open(os.path.join(V3, "index.html"), encoding="utf-8") as f:
        html = f.read()
    return [os.path.join(server.STATIC, *src.split("/")) for src in re.findall(r'<script src="/(v3/[^"]+\.js)"', html)]


def script_text():
    out = []
    for path in script_paths():
        with open(path, encoding="utf-8") as f:
            out.append(f.read())
    return "\n".join(out)
