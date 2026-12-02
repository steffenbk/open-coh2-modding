import ast
import os

import coh2mod

ADDON = os.path.join(os.path.dirname(os.path.dirname(coh2mod.__file__)), "blender_addon", "coh2_tools", "__init__.py")


def test_engine_version_equals_addon_version():
    tree = ast.parse(open(ADDON, encoding="utf-8").read())
    v = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "bl_info":
            v = ast.literal_eval(node.value)["version"]
    assert v is not None and coh2mod.VERSION == ".".join(str(n) for n in v)
