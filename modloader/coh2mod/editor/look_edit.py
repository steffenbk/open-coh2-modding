"""A weapon's sounds, effects and gun model, and the sound / effect / wav pickers.
Moved out of api.py (improvement plan 2026-11-11 Task 5); Editor mixes it in."""
import ntpath
import os
import shutil

from .. import audio_codec, paths, soundevent, soundfx_index
from ..errors import RecipeError
from ..parts import guns
from ..parts import effects as fx_build
from . import gunmeshes, recipe_stats, routes, soundfx
from . import effects as fx_edit
from .common import _etag, _gear, _is_own_wav


class LookEdit:
    # sound & look (v3) ---------------------------------------------------------
    def _sfx(self):
        if self._sfx_idx is None:
            self._sfx_idx = soundfx_index.load(self.fs, self.game, cache_dir=self.cache_dir)
        return self._sfx_idx

    def _gun_of(self, rgd_root, soldier_rel):
        """(stock gun model shown for weapon rgd_root, the soldier's gear). Visible names compared lower case,
        common guns skipped (Task 2 rule, the build's _look check)."""
        try:
            vis = str(paths.resolve(rgd_root, "weapon_bag.anim_table.visibility_name").value).lower()
        except paths.PathError:
            vis = ""
        anim = "art\\" + str(paths.resolve(self.bps.load(soldier_rel).root,
                                           "entity_blueprint_ext.animator").value).replace("/", "\\") + ".abp"
        try:
            gear = _gear(self.fs, anim)
        except KeyError:
            gear = []
        return self._gun_in(vis, gear), gear

    def _gun_in(self, vis, gear):
        """The one gun model of gear that shows visible name vis, else None."""
        gun_vis = self._sfx()["gun_vis"]
        hit = [g for g in gear if vis and vis.lower() in gun_vis.get(g.lower(), [])]
        return hit[0] if len(hit) == 1 else None

    def _look_options(self, gear, stock_gun):
        """same_gun: the look shows the same gun model, so own sound/effect picks still fit it."""
        idx = self._sfx()
        vis = {v for g in gear for v in idx["gun_vis"].get(g.lower(), [])}
        return [{"weapon": w, "gun": v, "same_gun": bool(stock_gun) and
                 (self._gun_in(v, gear) or "").lower() == stock_gun.lower()}
                for w, v in sorted(idx["weapon_vis"].items()) if v.lower() in vis]

    @routes.get("sound_look", "key", "weapon")
    def sound_look(self, key, weapon):
        w = self.weapon(key, weapon)
        p = self.unit(key)["entity"]
        r = self._recipe(w["copy"]) if w["copy"] else None
        look = r.look if r is not None else None
        shown = self.bps.load(self._pick(look, "weapon") if look else w["part"]["rel"]).root
        stock_gun, gear = self._gun_of(shown, p["rel"])
        stock_same = True
        if look:                                       # would going back to the stock look keep the gun model?
            back = self._gun_of(self.bps.load(w["part"]["rel"]).root, p["rel"])[0]
            stock_same = bool(stock_gun) and (back or "").lower() == stock_gun.lower()
        g = None
        if stock_gun:
            for x in self._proj().guns:
                try:
                    same = guns.find_gun(self.fs, x.copy).lower() == stock_gun.lower()
                except LookupError:
                    same = False
                if x.unit.lower() == key.lower() and same:
                    g = x
                    break
        slots = self._sfx()["guns"].get(stock_gun.lower(), {}).get("slots", []) if stock_gun else []
        picks = {}
        if g is not None:
            for k, v in list(g.sounds.items()) + list(g.fx.items()):
                picks[k.lower() if "[" in k else f"{k}[0]".lower()] = v
        rows = [{**s, "stock": s["path"], "pick": picks.get(s["key"].lower()),
                 "own_wav": _is_own_wav(picks.get(s["key"].lower()))}
                for s in soundfx.labelled(slots)]
        files = {w["part"]["file"], p["file"]} | ({g.file} if g else set())
        proj = self._proj()
        for r in rows:
            if r["kind"] != "fx":
                continue
            own = fx_build.by_key(proj, r["pick"]) if r["pick"] else None
            r["effect"] = fx_edit.state(self.fs, own, self.project_dir) if own else None
            r["repaint"] = self._can_repaint(r["pick"] or r["stock"]) if not own else {"ok": False, "why": "repainted"}
        files |= {e.file for e in proj.effects}
        return {"key": key, "weapon": weapon, "copy": w["copy"], "readonly": w["readonly"] or w["copy"] is None,
                "look": look, "look_options": self._look_options(gear, stock_gun), "stock_same_gun": stock_same,
                "gun": {"table": f"gun.{g.key}", "key": g.key, "stock": stock_gun} if g else None,
                "stock_gun": stock_gun, "slots": rows,
                "model": {"current": g.model if g else None,
                          "options": gunmeshes.options(self._proj(), self.fs, stock_gun)},
                "etags": {f: recipe_stats.etag(f) for f in files}}

    def _sound_look_write(self, key, weapon):
        if self.unit(key)["mode"] != "new":
            raise RecipeError("make a new unit to change its sound and look")
        s = self.sound_look(key, weapon)
        if s["copy"] is None:
            raise RecipeError("change one weapon field first (that makes the unit's own copy), then its sound and look")
        if s["readonly"]:
            raise RecipeError(f"{s['copy']} is shared or linked by hand; change it in the recipe file")
        return s

    def _gun_rec(self, s):
        return next(g for g in self._proj().guns if g.key == s["gun"]["key"])

    def _can_repaint(self, stock_path):
        try:
            texs = fx_edit.textures(self.fs, str(stock_path).replace("/", "\\"))
        except (KeyError, ValueError) as e:
            return {"ok": False, "why": str(e)}
        if not texs:
            return {"ok": False, "why": "this effect has no textures"}
        bad = next((t for t in texs if not t["ok"]), None)
        if bad:
            return {"ok": False, "why": f"cannot read texture {bad['name']} ({bad['why']})"}
        return {"ok": True, "why": ""}

    def _effect_users(self, ek, skip=None):
        return [(g, k) for g in self._proj().guns for k, v in g.fx.items()
                if str(v).lower() == ek.lower() and (g.key, k.lower()) != skip]

    def _drop_effects(self, keys):
        for ek in keys:
            e = fx_build.by_key(self._proj(), ek)
            if e is not None and not self._effect_users(e.key):
                recipe_stats.drop_table(e.file, f"effect.{e.key}", expect=recipe_stats.etag(e.file))
                self._proj()

    @routes.post("repaint", "key", "weapon", "slot", "etags", record="Repainted {slot} for weapon {weapon} of {key}")
    def repaint(self, key, weapon, slot, etags):
        s = self._sound_look_write(key, weapon)
        row = next((x for x in s["slots"] if x["key"].lower() == str(slot).lower() and x["kind"] == "fx"), None)
        if row is None:
            raise RecipeError(f"no effect slot {slot} on this gun")
        if row["effect"]:
            raise RecipeError(f"{row['label']} is already repainted ({row['effect']['key']})")
        if not row["repaint"]["ok"]:
            raise RecipeError(f"cannot repaint {row['label']}: {row['repaint']['why']}; nothing written")
        stock = str(row["pick"] or row["stock"]).replace("/", "\\")
        ek = fx_edit.free_key(fx_edit.effect_key(key, row["key"]), {e.key for e in self._proj().effects})
        texs = fx_edit.textures(self.fs, stock)
        if s["gun"] is None:
            gk = soundfx.gun_key(key, s["stock_gun"])
            if self._recipe(gk) is not None or any(g.key.lower() == gk for g in self._proj().guns):
                raise RecipeError(f"'{gk}' is already used in this project; rename that one by hand")
            file, table, top = self.unit(key)["entity"]["file"], f"gun.{gk}", {"copy": ntpath.basename(s["stock_gun"]),
                                                                             "unit": key}
        else:
            g = self._gun_rec(s)
            file, table, top = g.file, s["gun"]["table"], {}
        folder = os.path.join(self.project_dir, "effects", ek)
        made_folder = not os.path.isdir(folder)
        saved = self._backup({file})
        try:
            pngs = fx_edit.export(self.fs, texs, folder, self.project_dir)
            tag = recipe_stats.save(file, table, top=top, expect=_etag(etags, file)) if top else _etag(etags, file)
            tag = recipe_stats.save(file, f"{table}.fx", top={row["key"]: ek}, expect=tag)
            tag = recipe_stats.save(file, f"effect.{ek}", top={"copy": stock.replace("\\", "/")}, expect=tag)
            recipe_stats.save(file, f"effect.{ek}.textures", top=pngs, expect=tag)
            self._proj()
        except Exception:
            self._restore(saved)
            if made_folder:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        return self.sound_look(key, weapon)

    @routes.post("save_look", "key", "weapon", ("look", None), "etags", lambda b: bool(b.get("drop_gun")),
                 record="Look of weapon {weapon} of {key}")
    def save_look(self, key, weapon, look, etags, drop_gun=False):
        s = self._sound_look_write(key, weapon)
        if look is not None and look not in {o["weapon"] for o in s["look_options"]}:
            raise RecipeError(f"{look} cannot be shown by this soldier")
        same = s["stock_same_gun"] if look is None else next(o["same_gun"] for o in s["look_options"]
                                                             if o["weapon"] == look)
        if s["gun"] is not None and not same and not drop_gun:
            raise RecipeError("this gun has own sound/effect picks or an own gun model; they belong to the old gun. "
                              "Drop them and change the look?")
        r = self._recipe(s["copy"])
        g = self._gun_rec(s) if s["gun"] and not same else None
        saved = self._backup({r.file} | ({g.file} if g else set()))
        try:
            tag = recipe_stats.save(r.file, f"{self._category(r)}.{r.key}", top={"look": look},
                                    expect=_etag(etags, r.file))
            if g is not None:
                recipe_stats.drop_table(g.file, s["gun"]["table"],
                                        expect=tag if g.file == r.file else _etag(etags, g.file))
            self._proj()
        except Exception:
            self._restore(saved)
            raise
        return self.sound_look(key, weapon)

    @routes.post("pick", "key", "weapon", "slot", ("value", None), "etags", lambda b: bool(b.get("drop_effect")),
                 record="Picked {slot} for weapon {weapon} of {key}")
    def pick(self, key, weapon, slot, value, etags, drop_effect=False):
        s = self._sound_look_write(key, weapon)
        row = next((x for x in s["slots"] if x["key"].lower() == str(slot).lower()), None)
        if row is None:
            raise RecipeError(f"no slot {slot} on this gun")
        old = fx_build.by_key(self._proj(), row["pick"]) if row["kind"] == "fx" and row["pick"] else None
        if old is not None and value is not None and not drop_effect:
            raise RecipeError(f"this drops your repaint link ({old.key}); the PNGs stay. Go on?")
        sub = "sounds" if row["kind"] == "sound" else "fx"
        if isinstance(value, list):                      # step 7: several own WAVs, one picked at random per shot
            if sub != "sounds":
                raise RecipeError("a WAV goes into a sound slot")
            if not value:
                raise RecipeError("pick at least one WAV")
            if not all(isinstance(v, str) and v.lower().endswith(".wav") for v in value):
                raise RecipeError("a list holds WAVs only (sounds/<name>.wav)")
            try:
                value = [soundfx.wav_value(self.project_dir, v) for v in value]
            except ValueError as e:
                raise RecipeError(str(e)) from None
            if len({v.lower() for v in value}) < len(value):
                raise RecipeError("a WAV is in the list twice")
            if len(value) == 1:
                value = value[0]
        elif value is not None:
            if str(value).lower().endswith(".wav"):
                if sub != "sounds":
                    raise RecipeError("a WAV goes into a sound slot")
                try:
                    value = soundfx.wav_value(self.project_dir, value)
                except ValueError as e:
                    raise RecipeError(str(e)) from None
            else:
                value = str(value).replace("\\", "/").strip("/")
                rel = value.replace("/", "\\")             # refuse now, not at the next build (same checks)
                if sub == "sounds" and not self.fs.has("data", f"sound\\{rel}.bsc"):
                    raise RecipeError(f"no sound event sound\\{rel}")
                if sub == "fx" and not self.fs.has("data", f"art\\fx\\{rel}.bfx"):
                    raise RecipeError(f"no effect art\\fx\\{rel}")
        if s["gun"] is None:
            if value is None:
                return s
            gk = soundfx.gun_key(key, s["stock_gun"])
            if self._recipe(gk) is not None or any(g.key.lower() == gk for g in self._proj().guns):
                raise RecipeError(f"'{gk}' is already used in this project; rename that one by hand")
            file, table = self.unit(key)["entity"]["file"], f"gun.{gk}"
            top = {"copy": ntpath.basename(s["stock_gun"]), "unit": key}
        else:
            g = self._gun_rec(s)
            file, table, top = g.file, s["gun"]["table"], {}
        saved = self._backup({file} | {e.file for e in self._proj().effects})
        try:
            tag = recipe_stats.save(file, table, top=top, expect=_etag(etags, file)) if top else _etag(etags, file)
            recipe_stats.save(file, f"{table}.{sub}", top={row["key"]: value}, expect=tag)
            g = next(x for x in self._proj().guns if f"gun.{x.key}" == table)
            if not g.sounds and not g.fx and not g.model:      # last slot back to stock: no empty gun table
                recipe_stats.drop_table(file, table, expect=recipe_stats.etag(file))
                self._proj()
            if old is not None:
                self._drop_effects([old.key])
        except Exception:
            self._restore(saved)
            raise
        return self.sound_look(key, weapon)

    @routes.post("gun_to_stock", "key", "weapon", "etags",
                 record="Sounds and effects of weapon {weapon} of {key} back to the game's")
    def gun_to_stock(self, key, weapon, etags):
        s = self._sound_look_write(key, weapon)
        if s["gun"] is None:
            raise RecipeError("this weapon has no own sound/effect picks")
        g = self._gun_rec(s)
        keys = list(g.fx.values())
        saved = self._backup({g.file} | {e.file for e in self._proj().effects})
        try:
            if g.model:                  # v4 Review Focus 1: the own gun model stays, only the picks go
                tag = _etag(etags, g.file)
                for sub in ("sounds", "fx"):
                    if getattr(g, sub):
                        tag = recipe_stats.drop_table(g.file, f"{s['gun']['table']}.{sub}", expect=tag)
            else:
                recipe_stats.drop_table(g.file, s["gun"]["table"], expect=_etag(etags, g.file))
            self._proj()
            self._drop_effects(keys)
        except Exception:
            self._restore(saved)
            raise
        return self.sound_look(key, weapon)

    @routes.post("set_model", "key", "weapon", "name", "etags", record="Gun model {name} for weapon {weapon} of {key}")
    def set_model(self, key, weapon, name, etags):
        s = self._sound_look_write(key, weapon)
        if not s["stock_gun"]:
            raise RecipeError("the gun model of this weapon is not in the soldier's gear")
        gm = next((m for m in self._proj().gunmeshes if m.key == name), None)
        if gm is None:
            raise RecipeError(f"no gun model '{name}' in this project (export one from Blender)")
        made = gunmeshes.stock_of(self.fs, gm)
        if not made or made.lower() != s["stock_gun"].lower():
            raise RecipeError(f"{name} is made from {ntpath.basename(made or gm.copy)}, but this weapon shows "
                              f"{ntpath.basename(s['stock_gun'])}")
        if s["gun"] is None:
            gk = soundfx.gun_key(key, s["stock_gun"])
            if self._recipe(gk) is not None or any(g.key.lower() == gk for g in self._proj().guns):
                raise RecipeError(f"'{gk}' is already used in this project; rename that one by hand")
            file, table = self.unit(key)["entity"]["file"], f"gun.{gk}"
            top = {"copy": ntpath.basename(s["stock_gun"]), "unit": key, "model": name}
        else:
            g = self._gun_rec(s)
            file, table, top = g.file, s["gun"]["table"], {"model": name}
        saved = self._backup({file})
        try:
            recipe_stats.save(file, table, top=top, expect=_etag(etags, file))
            self._proj()
        except Exception:
            self._restore(saved)
            raise
        return self.sound_look(key, weapon)

    @routes.post("model_to_stock", "key", "weapon", "etags",
                 record="Gun model of weapon {weapon} of {key} back to the game's")
    def model_to_stock(self, key, weapon, etags):
        s = self._sound_look_write(key, weapon)
        if s["gun"] is None or not s["model"]["current"]:
            raise RecipeError("this weapon uses the stock gun model")
        g = self._gun_rec(s)
        saved = self._backup({g.file})
        try:
            if g.sounds or g.fx:
                recipe_stats.save(g.file, s["gun"]["table"], top={"model": None}, expect=_etag(etags, g.file))
            else:
                recipe_stats.drop_table(g.file, s["gun"]["table"], expect=_etag(etags, g.file))
            self._proj()
        except Exception:
            self._restore(saved)
            raise
        return self.sound_look(key, weapon)

    @routes.get("wavs")
    def wavs(self):
        """The project's WAVs (sounds folder and below) as recipe values, for picking several into one slot."""
        base = os.path.join(self.project_dir, "sounds")
        out = []
        for root, _, names in os.walk(base):
            out += [os.path.relpath(os.path.join(root, n), self.project_dir).replace("\\", "/")
                    for n in names if n.lower().endswith(".wav")]
        return sorted(out, key=str.lower)

    @routes.get("browse", "kind", ("q", ""), ("folder", ""))
    def browse(self, kind, q="", folder=""):
        if kind not in ("sound", "fx"):
            raise RecipeError(f"browse kind is sound or fx, not {kind}")
        idx = self._sfx()
        rows = idx["events"] if kind == "sound" else idx["effects"]
        used = idx["used_by"]
        f = folder.lower().replace("/", "\\").strip("\\")
        depth = len(f.split("\\")) if f else 0
        sub = sorted({r["path"].split("\\")[depth] for r in soundfx_index.search(rows, "", folder, limit=10 ** 9)
                      if r["path"].count("\\") > depth})
        return {"rows": [{**r, "used_by": used.get(r["path"].lower(), [])}
                         for r in soundfx_index.search(rows, q, folder)],
                "folders": sub}

    def sound_audio(self, path):
        import random
        p = str(path).replace("/", "\\").strip("\\")
        rel = f"sound\\{p}.bsc"
        if not p or not self.fs.has("data", rel):
            raise RecipeError(f"no sound event {path}")
        ws = soundevent.waves(self.fs.read_group("data", rel),
                              lambda t: self.fs.has("sound_high", f"sound\\wav\\{t}.smf"))
        if not ws:
            raise RecipeError("cannot play this one (no waves)")
        smf = audio_codec.parse_smf(self.fs.read_group("sound_high", f"sound\\wav\\{random.choice(ws)}.smf"))
        # SoundHigh formats measured 2026-10-07: 0 = RIFF WAV, 2 = MP3 frames
        return smf.wav, {0: "audio/wav", 2: "audio/mpeg"}.get(smf.format, "application/octet-stream")
