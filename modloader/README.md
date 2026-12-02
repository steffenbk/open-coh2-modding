# CoH2 Mod Loader

Loads one mod into Company of Heroes 2 for offline / private play.
Does nothing unless the game is started with `-usemod <id>`.

While a mod is active the game logs in to a **COMRADE** private server
(https://github.com/koteykaby/comrade, see CREDITS.md) and **cannot reach Relic's live
servers**. Without `-usemod` the game is stock and goes online normally.

## Install (players)

1. Copy `version.dll` and `ModLoader\modloader.ini` into the game folder.
2. Unzip each mod into `Company of Heroes 2\ModLoader\mods\` so you get
   `ModLoader\mods\<id>\mod.ini`.
3. Set up COMRADE once (their README has details):
   - run the server: `python main.py` in the comrade folder,
   - trust its certificate for your Windows user (no admin, Windows asks to confirm):
     `certutil -user -addstore Root "<comrade>\tools\ssl\coh2-api.reliclink.com.pem"`,
   - for skirmish / multiplayer also run their BattleServer (from their Discord).
   - Playing on a friend's server: put their IP in `ModLoader\modloader.ini` (`server = ...`)
     and import THEIR certificate instead. No hosts file edit is needed.
4. Start the game with the mod: Steam -> Company of Heroes 2 -> Properties ->
   Launch Options: `-usemod <id>`. Remove it to play stock (online) again.

Everyone in a match must use the same mod, same version.
If a mod fails to load you get a message box and `ModLoader\modloader.log`.

## Player launcher (play a mod with a friend)

`coh2mod.exe` with no command (or `coh2mod launcher`) opens a small local page. The Mod Editor has an
"Open launcher" button too.

- **Pack** (host's PC): pick the mod, press "Pack player zip". You get `<mod>-<version>-player.zip` on the Desktop:
  the launcher, the mod loader (`version.dll`), the mod and a `package.json` with its fingerprint. Send it to your
  friend.
- **Install** (friend's PC, only CoH2 needed): unzip the whole zip, open `CoH2 Mod Launcher\coh2mod\coh2mod.exe`,
  press "Install from this package". A different `version.dll` already in the game folder is kept as
  `version.dll.bak-<date>`; an existing `ModLoader\modloader.ini` is kept.
- **Host** (needs the private server + BattleServer folders set, like "Test in game"): pick your IP (LAN or VPN
  adapter), press Host. The page shows the text to send your friend (IP, mod, fingerprint, certificate short hash)
  and the firewall command. The launcher never changes the firewall: run that command once yourself in an admin
  PowerShell. If the private server already runs with old settings the page offers "Restart server".
- **Join**: type the host's IP, press Join. The first time (or when the host's certificate changed) the page shows
  the certificate short hash: say OK only when it equals the one on the host's page. Then the game starts with the
  mod; no servers run on your PC.

Both players need the same mod files: the server refuses a join with a different fingerprint.

## Make a mod (modders)

```
ModLoader\mods\mymod\
  mod.ini
  Archives\MyModAttrib.sga     unit/ability stats (.rgd only, TOC name "attribdata", alias "attrib")
```

```ini
[mod]
id      = mymod
name    = My Mod
version = 1.0.0
author  = you

[attrib:common]
archive = Archives\MyModAttrib
```

- Files in your archive replace stock files with the same path, and new paths are added.
- Section names are the ones in the stock `RelicCoH2.module`.
- Check what the game will load without starting it:
  `module_preview.exe "<game folder>" mymod`

## Make a mod with recipes (coh2mod)

`modloader\coh2mod.bat` builds a mod from small text files; it handles pbgids, action ids, text ids,
icons and archives for you.

    coh2mod new MyMod mymod          empty project
    coh2mod dump conscript_squad_mp  every field of a stock blueprint, ready to paste into set
    coh2mod build MyMod              check everything, then write ModLoader\mods\mymod
    coh2mod preview MyMod            build, then open WorldBuilder with the mod loaded

The first run asks for the game folder once (or pass `--game "<folder>"` once); it is kept in
`coh2mod\coh2mod.ini`. A rebuild only replaces a mod folder coh2mod made (`mod.ini` starts with
`; made by coh2mod`), and a crash while packing keeps the old mod folder.

### Preview in WorldBuilder

`coh2mod preview MyMod` starts `WorldBuilder_CoH_2.exe -usemod mymod`. The loader merges the mod
in WorldBuilder the same way as in the game, so the mod's squads and entities show up in the
placement lists with their names and models. Close WorldBuilder before you rebuild (it locks the
mod archives). Log: `ModLoader\modloader_wb.log`. WorldBuilder without `-usemod` stays stock.

A recipe (`MyMod\units\*.toml`):

    [unit.my_squad_mp]
    copy = "conscript_squad_mp"                  # new blueprint; leave copy out to change a stock one
    name = "My Squad"
    icon = "art/my_icon.png"                     # 64x64; portrait_w/portrait_s 152x190; symbol 36x36
    build_at = { building = "hq_mp", slot = 10 } # slots 0-12
    set = { "squad_loadout_ext.unit_list[0].num" = 5 }

    [unit.my_squad_mp.soldier]                   # copy of the squad's soldier, linked automatically
    key = "my_soldier_mp"
    set = { "health_ext.hitpoints" = 160 }
    cost = { manpower = 50 }

    [unit.my_squad_mp.soldier.model]             # own copy of a stock model
    copy = "armies/soviet/soldiers/conscript/conscript_newrifle"
    name = "my_conscript"
    character = "art/my_soldier.gltf"            # rigged glTF (see "Own character from Blender")
    textures = { my_conscript_dif = "art/my_dif.png" }

Keep `mod.lock` with the project: it holds the ids the tool gave out. Full examples:
`coh2mod\examples\eliteconscripts` and `coh2mod\examples\gohtank`.

## Adding new units

Start from `tools/make_new_unit_mod.py` (copies conscripts into a new buildable squad). Rules:

- give every new blueprint a unique `pbgid` (use 20,000,000 and up),
- **renumber every action `id`** in a copied blueprint (use 0x50000000 and up) - copies that
  keep the original's action ids crash the game at load,
- add the squad to a building's `spawner_ext` build menu (a free `ui_position`, e.g. 10).

## Unit names and tooltips

Text fields in blueprints (`screen_name`, `help_text`, ...) are string ids. Ship your own text:

```
ModLoader\mods\mymod\Locale\English\mymod.English.ucs
```

```ini
[locale:English]
folder = Locale\English
```

- `.ucs` format: UTF-16LE with BOM, one `id<TAB>text` line per string, CRLF line ends.
- Ids must be above every game id (game max 11,215,301). Use 20,000,000 and up.
  The game silently skips a file whose id range overlaps another; the loader stops with a message instead.
- Do not name the file like a game file (`RelicCoH2.English.ucs`).
- Other installed languages get your English text unless you add `[locale:German]` etc.

## Unit icons and portraits

Icon fields in blueprints (`icon_name`, portraits) are class names. Your own icons:

1. Build a SWF with `tools/make_icon_swf.py`: `build_icon_swf(path, {"ModIcons_mymod_icon": image, ...})`.
   Class names must be `ModIcons_<mod id without _>_<anything>`. Unit icon 64x64, portraits 152x190,
   symbol (marker above the squad) 36x36.
2. Put it in a data archive at `ui\modicons\<mod id>\icons.swf`
   (`build_gamemode_sga.build_data_sga`) and add it to the module and mod.ini:

```ini
[mod]
icons = ui\modicons\mymod\icons.swf

[data:common:01]
archive = Archives\MyModData
```

3. Set the blueprint field to the class name, e.g. `icon_name = ModIcons_mymod_icon`.

`modloader.log` shows `[ICONS] UI opens 'DATA:...': ok` when the file is found.

## Unit look: own model copy and textures

A soldier's look is the model blueprint in its `0x92B8C01E` field (e.g.
`armies\soviet\soldiers\conscript\conscript_newrifle`, an `.abp` without extension). To give a unit
its own look, copy the model to its own folder and point that field at the copy:

```
art\armies\soviet\soldiers\mymodel\
  mymodel.abp                     parts list; the one entry in its `model` list without a folder is the main mesh -> mymodel.rgm/.rgo
  mymodel.rgm / mymodel.rgo       high detail in an archive under [data:art_high:01],
                                  low detail in one under [data:art_low:01]
  mymodel.mua/.muax/.sua, mymodel_*.rgt     in an archive under [data:common:01]
  skins\winter\mymodel.rgm + _dif/_nrm.rgt  winter look (same split)
```

- The mesh names its textures by full path (5 names: `_dif _alp _nrm _gls _spc`; only `_dif`
  and `_nrm` exist as files). `tools/relic_chunky.py` `retexture()` rewrites them to the new folder.
- `tools/rgt.py` reads/writes `.rgt` (DXT1 / DXT5 + mips): `Rgt.parse(stock).replace_image(png)`
  keeps the stock format. Start from the stock texture: `Rgt.parse(...).image()` gives a PNG.
- Example: `tools/make_new_unit_mod.py` `copy_model()`, art in `tools/art/eliteconscripts/model/`
  (made by `make_model_art.py`).

## Own character from Blender

For new work use the Blender add-on (section "Blender add-on" below): it starts from a stock unit and
exports into a mod project. The steps here are the older manual route of the example scripts.

1. `python tools/rgm_to_gltf.py <stock soldier .rgm> coh2_rig.gltf <dif.png>` and import it in Blender:
   armature `coh2_armature` with the game's metarig_* bones in the game's pose.
2. Fit your model to it, weight it to those bones (keep the names, do not move the bones).
3. Put armature + meshes in a collection `CoH2_export` and export it with the retired script in
   `tools/blender/`. New work: the add-on's Export to mod (section "Blender add-on" below) replaces
   steps 1-4.
4. `python tools/make_new_unit_mod.py --character=<exported .gltf>`.

A rigged glTF with other bone names needs a bone map (see `BONE_MAP_JAPAN` in `tools/char_import.py`).
CoH2 is left-handed; the tools mirror X on the way in and out, so nothing to do in Blender.

## Vehicles (first test)

`tools/make_goh_tank_mod.py` builds test mod `gohtank`: the stock T-34/76 with a Gates of Hell body
(`tools/goh_model.py` reads GoH .mdl/.ply). Same copy-the-model route as soldiers; parts are put 100%
on the stock vehicle bones (turret, mantlet, barrel, wheels, hatches).

## Sounds and effects (coh2mod)

Replace a stock sound or effect by its path, in any recipe `.toml`:

```toml
[sounds]   # path under sound\wav\, no extension
"weapons/m9130/fire/m9130_rifle_01" = "audio/shot.wav"                          # your WAV
"weapons/m9130/fire/m9130_rifle_04" = "stock:weapons/katyusha/v1/katyusha_1_m"  # another stock wave

[fx]       # path under art\fx\, no extension
"fx_weapons/muzzles/rifle_mosin_nagant_muzzle" = "stock:fx_explosion/75mm_dirt_explosion_combo_00"
```

- WAV: mono or stereo, any rate, 8/16/24/32-bit or float. The tool makes the high-quality copy
  (16-bit 44.1 kHz) and the low-quality copy (IMA ADPCM 22.05 kHz) the game wants.
- Finding a path: a weapon's sound and muzzle flash are named in its model `.rgo` (event `fire`);
  waves are in `SoundHigh.sga`, effects in `Data.sga` under `art\fx`. A stock sound is often several
  waves (the Mosin has 7); replace all of them or the game mixes old and new.
- `[sounds]`/`[fx]` replace a stock sound for every unit. For one new unit only, use `[gun.*]` below.
- Example: `coh2mod\examples\soundfx` (launcher `Play Sound FX Test.bat`).

### Own gun sound, flash and look for one new unit

```toml
[weapon.my_cons_rifle_mp]
copy = "mosin_nagant_rifle_conscript_mp"
look = "conscript_ppsh-41_sub_machine_gun_mp"   # looks, animates and flashes like that weapon; stats stay

[gun.my_cons_rifle_mosin_nagant]
copy = "rifle_mosin_nagant"      # stock gun model (bare name, or armies/soviet/weapons/... path form)
unit = "my_cons"                 # a new unit of this project
sounds = { "aud_act_mosin_nagant_rifle_fire[0]" = "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire", "aud_act_mosin_nagant_rifle_fire[1]" = "sounds/far.wav" }
fx = { "fx_rifle_mosin_nagant_fire[0]" = "fx_explosion/75mm_dirt_explosion_combo_00" }
```

- `look` copies the `weapon_bag.anim_table.*` and `weapon_bag.fx_*` fields of another stock weapon whose gun is in
  the soldier's gear. A look that changes the poses also drops the soldier's spawn action `RoleVariation`
  (proven in game: otherwise rifle run/crouch poses with an SMG). `set` and `look` may not change the same field.
- `[gun.*]` copies the stock gun model for that unit only and changes its slots: a stock sound event (path under
  `sound\`, no extension), your WAV in the project's `sounds` folder, or a stock effect (path under `art\fx`).
  Slot keys are `<action>[<entry>]`; an action with two entries (near and far shot) needs the index. One gun line
  is written inside one table line (TOML 1.0), or use `[gun.x.sounds]` sub-tables. The editor writes all of this.
- Several WAVs for one sound slot: `"aud_act_mosin_nagant_rifle_fire[0]" = ["sounds/a.wav", "sounds/b.wav"]`. A stock
  shot event plays one or more random layers at once (the Mosin shot: a bolt layer and a shot layer); each random
  layer takes your WAVs in turn, so the game picks one of them per layer and shot. The build warns when the event has
  fewer variations than WAVs (the extra ones never play). Editor: Change -> tick your WAVs -> Use ticked WAVs.

### Own gun model from Blender

In Blender (CoH2 panel, "Start from stock gun" box): Load stock guns -> search and pick a gun (57 soldier guns;
team weapons like HMGs and mortars are not in the list) -> type a Gun name -> Start. The gun opens with its
markers as empties (muzzle flash, shell eject, ...) on its bones. Change the mesh and its PNG textures; move a
marker when the flash or eject spot should move (keep its name). Only colour (diffuse, `*_dif`) PNGs are built;
an edited normal map is warned about and stays stock. A gun whose colour texture is shared (MG42: `tex_ax_mg42_dif`)
gets its own copy for your unit only. `pistol_nagant` opens without texture (its stock material names a missing
file). Check, then Export: this writes
`guns\<name>.toml` and the glTF under `art\guns\<name>\`:

```toml
[gunmesh.long_mosin]
copy = "rifle_mosin_nagant"                       # stock gun it started from (skeleton, marker list)
mesh = "art/guns/long_mosin/long_mosin.gltf"
textures = { rifle_mosin_nagant_dif = "<sha1>" }  # unchanged textures stay stock; edited ones are built in
```

Then give it to a new unit's gun (Mod Editor: Sound & look -> Model -> Change, or by hand):

```toml
[gun.my_cons_rifle_mosin_nagant]
copy = "rifle_mosin_nagant"
unit = "my_cons"
model = "long_mosin"             # a [gunmesh] name of this project; its copy must be this gun
```

Stock units and other units keep the stock gun. A gunmesh no gun uses is reported and not built.

### Own effect (repaint)

Mod Editor: open a new unit's weapon -> Sound & look -> on an effect row (muzzle flash, tracer) press **Repaint**.
The editor copies that stock effect for this unit and exports its textures as PNG to `effects\<key>\`. Paint the
PNGs (keep the size; colour and alpha both count) -> Build. Only textures you changed are built as new files;
unchanged ones stay stock. The row then lists each texture as painted / not painted.

```toml
[gun.my_cons_rifle_mosin_nagant.fx]
"fx_rifle_mosin_nagant_fire[0]" = "my_cons_fx_rifle_mosin_nagant_fire_0"   # an [effect] key instead of a stock path

[effect.my_cons_fx_rifle_mosin_nagant_fire_0]
copy = "fx_weapons/muzzles/rifle_mosin_nagant_muzzle"   # stock effect under art\fx, no extension

[effect.my_cons_fx_rifle_mosin_nagant_fire_0.textures]
mosin_nagant_muzzle = "effects/my_cons_fx_rifle_mosin_nagant_fire_0/mosin_nagant_muzzle.png"
```

- Stock units and other units keep the stock effect. An effect no gun slot uses is reported and not built.
- Texture formats DXT1, DXT5 and format 24 (most muzzle flashes) can be repainted (format 24 proven in game,
  2026-10-08). Repaint is greyed, with the reason, for effects of another file layout (shell casings, combo
  explosions) and for textures that cannot be read.
- Back to stock (or picking another effect, which asks first) removes the `[effect]` table when no other slot uses
  it; the PNGs stay, and a later Repaint of the same slot keeps them.

## Blender add-on

The add-on takes a stock unit (Conscripts, a T-34) into Blender, you edit the model, and one click
exports it into a mod project. Design: `docs/superpowers/specs/2026-10-04-coh2-blender-addon-design.md`.

### Install (modders)

1. Blender 4.2: Edit > Preferences > Add-ons > Install from Disk > `coh2_tools-0.3.1.zip` > tick "CoH2 Tools".
   The engine ships inside the zip; no Python needed.
2. In the add-on preferences set: Company of Heroes 2 folder, Mod projects folder. For Play also the private
   server folder (has `server.exe`) and the BattleServer folder (has `BattleServer.exe`); left empty, Play uses
   the folders the engine stored last (`coh2mod play --server ... --battleserver ...`, or the Mod Editor's Play).
3. 3D view > sidebar (N) > tab CoH2.

The engine keeps its own files (coh2mod.ini, engine.log, the stock list cache) in `%APPDATA%\coh2mod`, so
installing a newer zip keeps them. Long buttons (Load stock list, Start from stock, Build) run in the
background: Blender stays usable and the status bar shows what the engine is doing.

### Make the zip (developers)

    python packaging\make_zip.py              (freezes the engine with PyInstaller, then zips)
    python packaging\make_zip.py --no-freeze  (zips the engine frozen last time)

Output: `dist\coh2_tools-<version>.zip`. The frozen engine alone: `build\pyinstaller\dist\coh2mod\coh2mod.exe`.

### Claude (MCP server coh2-blender)

`modloader\mcp\coh2_blender\server.py`, own venv `modloader\mcp\.venv` (`pip install -r mcp\requirements.txt`).
Engine tools work with Blender closed. Blender tools need "Link with Mod Editor" ticked in the add-on
preferences (127.0.0.1:9877, on by default since 0.10.9; the Mod Editor's Open in Blender uses it too); they press the panel's buttons, nothing else.

### From source (developers)

The engine can also run from Python (part A2 way, `COH2MOD_ENGINE` or the Engine command preference).

**Install.** Copy the folder `modloader\blender_addon\coh2_tools` into Blender's `scripts\addons`
(Blender 4.2), then switch on "CoH2 Tools" in Edit > Preferences > Add-ons. In the add-on's
preferences set:

- Company of Heroes 2 folder (the game folder),
- Mod projects folder (each project is a subfolder, e.g. `projects\mymod`),
- Engine command: `"<python.exe>" -m coh2mod`, and start Blender with the environment variable
  `PYTHONPATH=<modloader folder>` so Python finds the `coh2mod` package. Left empty, the add-on looks for
  `engine\coh2mod.exe` inside its own folder (that is what the A3 zip will ship). Instead of the
  preference you may set the environment variable `COH2MOD_ENGINE` to the same command; with the
  preference empty the add-on uses it before the shipped engine.

**Panel flow** (3D view, sidebar tab "CoH2"):

1. Project: type the project's folder name (a subfolder of the mod projects folder) in the Project
   field, or make a new one: type its id in the box next to "New mod" and press "New mod" (the mod's
   name is the id; change it later in `mod.toml`).
2. Start from stock: load the stock list once (about 30 s, then cached), search by in-game name, pick a
   squad, press "Start from stock". Its model (mesh, skeleton, textures) appears in a new collection
   named after the unit. Several assets may sit in one .blend.
3. Edit the mesh. Soldier bones are locked (no rename, add or delete); vehicle bones may not be added or
   deleted. Bone moves are reported, not written yet.
4. Unit box: unit key, in-game name, building and slot (pre-filled from the stock unit). Costs and other
   stats are set in the Mod Editor (`coh2mod editor`); Export keeps a cost the recipe already has.
5. Check: plain-word problems, each with a button that selects the object or bone. Export refuses on errors.
6. Export to mod: writes the glTF and PNGs into `<project>\art\<asset>\` and the recipe lines into
   `<project>\units\<asset>.toml`. Your own lines and comments in that file stay.
7. Build + preview: builds the mod and opens WorldBuilder (the game and WorldBuilder must be closed
   first). Play: builds and starts the private server, BattleServer and the game with the mod.

**Engine commands** (all take `--json`: one JSON object per output line, exit 0 ok, 1 errors reported,
2 engine bug with the traceback in `engine.log`). One example each:

```
coh2mod catalog
coh2mod open conscript_squad_mp projects\mymod\art\my_conscript\my_conscript_stock.gltf
coh2mod check my_conscript.gltf --textures projects\mymod\art\my_conscript
coh2mod import-art projects\mymod my_conscript.gltf --asset my_conscript --unit my_conscripts_mp --name "My Conscripts" --cost manpower=45 --building hq_mp --slot 3 --textures projects\mymod\art\my_conscript
coh2mod play projects\mymod --server "<ageLANServer folder>" --battleserver "<BattleServer folder>"
```

- `catalog`: stock squads with in-game name, faction and model (cached per game build).
- `open`: stock model to glTF + PNG textures.
- `check`: the panel's Check button; names every problem by object or bone.
- `import-art`: checks the glTF, copies it and the PNGs into the project and writes the recipe lines.
- `play`: build, then server + BattleServer + game. The two server folders are asked once and stored in
  `coh2mod.ini`. The add-on's Play passes its two folder preferences when set, else the engine uses the
  stored ones.

The project keeps the glTF and PNGs; `build` makes the game files from them through the recipe key
`mesh` (written by the add-on). The model's `textures` table in the recipe belongs to the add-on and is
replaced on each export.

Example project for the in-game check: `coh2mod\examples\blenderflow` (Conscripts with big hats, T-34
with a raised turret), made by `coh2mod\tests\blender_scripts\make_blenderflow_example.py`. The hat
edit scales about the model origin, not the hat, so the hats are 2x and float about 1.5-2 m above
the heads; that is the expected look of this example.

## Mod Editor

    coh2mod editor MyMod             opens the editor page in your browser (127.0.0.1 only)

Pick a unit, change its stats (the stock value stays beside each field), make a new unit from a stock squad
in a free build-menu slot, then Build or Test in game. The editor writes the same recipes as by hand and the
Blender add-on; your own lines and comments stay. A recipe changed outside the page (hand edit, Blender
export) is never overwritten: reload the unit. Costs are per soldier/vehicle. Changing a stock unit's soldier
changes it for every squad that uses it.

Weapons tab: lists the weapons the soldier/vehicle spawns with (one row per weapon, naming its slots). On a
new unit, the first saved change of a weapon field makes the unit's own copy `[weapon.<unit>_<weapon>]` and
links every slot that holds that weapon; later saves change only that copy. "Back to stock weapon" removes the
copy and its links. Stock units are read-only here (a stock weapon is shared by every unit that uses it).
The build refuses a weapon slot that names neither a stock weapon nor a `[weapon]` key of the project.

Weapons from items and upgrades: for soldier squads the list also shows weapons the squad hands out as items,
at spawn (`at spawn (item ...)`, e.g. MG42 Grenadiers) or through its own upgrades (`upgrade ... (item ...)`,
e.g. the Grenadier LMG, the Conscript PPSh). On a new unit the first saved change also makes the unit's own
`[slot_item.<unit>_<item>_item]` (it hands out the weapon copy) and, for an upgrade, `[upgrade.<unit>_<upgrade>_upgrade]`
(every action and requirement that names the item points at the item copy), and links them in the squad's `set`.
A rule in the upgrade copy that names the upgrade itself points at the copy too. Copies already made for the unit
are reused. "Back to stock weapon" removes them again (an item or upgrade copy with anything you added by hand
stays, only its weapon goes back to stock); it refuses when another recipe uses one of them. Not covered: items
from abilities, commanders, veterancy, vehicles and team weapons. Build report: "<upgrade copy>: hands out ...",
and a warning when another upgrade of the same squad (stock, or another copy) still checks for the stock item or
names the stock upgrade, e.g. the Grenadier veteran squad leader "not with the LMG" rule: that rule does not see
the copy, so fix it by hand if it matters.
The build refuses a slot item whose weapon is neither a stock weapon nor a `[weapon]` key of the project.

Open in Blender (top bar): shows the open project in the CoH2 panel of a Blender that has the add-on's listener
ticked, or starts Blender on the project. A new unit exported from Blender on this PC also gets "Open its model in
Blender": it opens the .blend it was exported from with its model picked (a Blender with another file open is left
alone; a second Blender starts). Which .blend made which unit is kept in `%APPDATA%\coh2mod\blend_files.json`
(written by Export, never in the project). The project must be inside the add-on's mod projects folder. Blender is
found in the Steam / Blender Foundation folders; else add `[blender]` `exe = <path to blender.exe>` to `coh2mod.ini`.

Field help text and limits come from Relic's CoH2 Tools when installed (`--relic-tools "<folder>"` once, or
next to the game folder). Abilities are not in the editor yet.

Sound & look (under the weapon fields, on a new unit's own weapon copy): "Look like" picks another weapon whose
gun the soldier carries; the slot table lists the gun's sounds and effects (shot, far shot, muzzle flash, shell
eject, tracer, ...). Change opens a browser of every stock sound event and effect (search, folders, Play for
sounds, which guns use it); a sound slot also takes your WAV from the project's `sounds` folder. "Back to stock"
per slot, "Back to stock gun" for all. Changing the look asks first when you have picks: they belong to the old
gun and are removed. The first open reads the game's sounds once (a minute or two), then it is cached.
Model (same place): Change lists the project's own gun models made from this gun in Blender (vertices, edited
or not); pick one, or "Back to stock" for the stock model. Changing the look also removes the gun model.

## Build (developers)

```
python build.py          # version.dll
python build.py test     # unit tests + module_preview.exe
python build.py deploy   # tests, build, copy into the game folder
```

Design and verified engine facts: `docs/superpowers/specs/2026-10-03-coh2-mod-loader-design.md`.
Credits: `CREDITS.md`.
