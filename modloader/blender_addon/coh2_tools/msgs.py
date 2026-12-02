"""Every message a CoH2 button shows also goes into MESSAGES, so the MCP listener can hand the
button's words back to Claude (spec section 4). No bpy here."""
MESSAGES = []
# What the last button said, drawn in the panel: Blender's status bar forgets a report after a few seconds
# (UX audit 2026-10-24). Per button: its first error wins over a later info line.
LAST = {}


def say(op, level, text):
    """level: "INFO", "WARNING" or "ERROR" (Blender report types)."""
    name = getattr(getattr(op, "bl_rna", None), "name", "") or getattr(op, "bl_label", "")
    if not (LAST.get("level") == "error" and LAST.get("op") == id(op)):
        LAST.clear()
        LAST.update({"button": name, "level": level.lower(), "msg": text, "op": id(op)})
    MESSAGES.append({"level": level.lower(), "msg": text})
    del MESSAGES[:-200]                  # small; the listener clears it before each command
    op.report({level}, text)
