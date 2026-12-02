"""v3 editor logic: labels, recipe values for sound/look picks (spec 4, 5)."""
import ntpath
import os


def label(slot, same_action):
    """same_action: the slots of the same action, in order. Sounds are named by what they play, not by entry
    number (browser test 2026-10-07: PPSh fire[1] is a shell-casing sound, its far sound is fire[2])."""
    p = slot["path"].lower()
    name = p.rsplit("\\", 1)[-1]
    if slot["kind"] == "sound":
        if "dist" in name:
            return "far shot"
        sounds = [s for s in same_action if s["kind"] == "sound"]
        if slot is sounds[0] and ("fire" in name or "shot" in name):
            return "shot"
    else:
        for part, label_ in (("\\muzzles\\", "muzzle flash"), ("shell_casings", "shell eject"),
                             ("tracer_beams", "tracer")):
            if part in "\\" + p:
                return label_
    return slot["key"]


def labelled(slots):
    out, seen = [], {}
    for s in slots:
        same = [x for x in slots if x["key"].rsplit("[", 1)[0] == s["key"].rsplit("[", 1)[0]]
        name = label(s, same)
        seen[name] = seen.get(name, 0) + 1
        out.append({**s, "label": name if seen[name] == 1 else f"{name} {seen[name]}"})
    return out


def gun_key(unit_key, stock_gun):
    return f"{unit_key}_{ntpath.basename(stock_gun)}".lower()


def wav_value(project_dir, value):
    """'sounds/x.wav' inside the project's sounds folder -> the recipe value; else ValueError."""
    full = os.path.normpath(os.path.join(project_dir, value))
    base = os.path.normpath(os.path.join(project_dir, "sounds"))
    if not os.path.normcase(full).startswith(os.path.normcase(base) + os.sep):
        raise ValueError("put the WAV in the project's sounds folder")
    if not os.path.isfile(full):
        raise ValueError(f"file not found: {value}")
    return os.path.relpath(full, project_dir).replace("\\", "/")
