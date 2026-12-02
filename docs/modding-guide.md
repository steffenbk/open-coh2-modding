# Making a CoH2 mod, step by step

A walk through every feature, made on a fresh demo project "My First Mod" (2026-11-19, editor 0.10.28).
Every picture is a real screenshot of that run. The Blender part (own models) is still to come.

Contents: 1 Start - 2 New unit - 3 Stats - 4 Weapon - 5 Sound - 6 Muzzle flash (effect) - 7 Model -
8 Abilities - 9 Upgrades and requirements - 10 Commanders - 11 Check and test - 12 Other pages - 13 Share and play
with a friend.

---

## 1. Start

Open the Mod Editor with `Mod Editor.bat` in the `Coh2 modding` folder (or `coh2mod editor <project>`). A new, empty
project looks like this. The bar at the top is the whole pipeline: 1 Blender, 2 Mod Editor, 3 Engine (build),
4 Launcher (play with a friend).

![Empty project](guide_img/01_editor_empty.png)

New project: in Blender's CoH2 panel ("New mod"), or `coh2mod new <folder> <id>`.

## 2. Make a new unit

Press **Make a new unit**. Every new unit starts as a copy of a game unit. Pick one in the library
(here: Conscript Infantry Squad) and press **Use as base**.

![Pick a base unit](guide_img/02_new_unit_wizard.png)
![Base picked](guide_img/03_pick_base.png)

Give it an in-game name (the key is made for you), pick the building that builds it and a free cell in its
build menu. Letters are the game's hotkeys; grey cells are taken. Then **Create unit**.

![Name and build menu](guide_img/04_name_and_cell.png)

## 3. Stats

The left column is the unit's checklist (Base, Name, Stats, Weapons, Model, Test). Change a value: the game value
stays beside it, with the difference in percent. Here: manpower 40 -> 45, hitpoints 80 -> 100.
**Save and go to Weapons** (or Ctrl+S).

![Stats step](guide_img/05_stats_step.png)
![Stats changed](guide_img/06_stats_changed.png)

## 4. Weapon

Pick a weapon. Your first saved change makes this unit its own copy of the weapon; other units keep the game
weapon. Here damage 12 -> 15-18. **Back to game weapon** undoes the copy.

![Weapons step](guide_img/07_weapons_step.png)
![Weapon changed](guide_img/08_weapon_changed.png)

## 5. Sound

On the weapon, open the **Sound & look** tab. "Look like" borrows the gun and animations of another weapon.
The table lists every sound and effect slot of the gun (shot, far shot, shell eject, muzzle flash, tracer).

![Sound & look tab](guide_img/09_sound_look.png)
![Slot table](guide_img/10_slots_table.png)

**Change** on a sound slot opens the browser: every game sound (search, folders, play button), or your own WAV.
Put WAV files in the project's `sounds` folder ("Open sounds folder"), tick one or several (the game picks one at
random per shot), press **Use ticked WAVs**.

![Sound browser](guide_img/11_sound_browser.png)
![Own WAV on the shot](guide_img/12_sound_own_wav.png)

Only this unit gets the new sound. (To change a sound for every unit, see `[sounds]` in the README.)

## 6. Muzzle flash and other effects

**Change** on an effect slot swaps in another game effect. **Repaint** makes this unit its own copy of the effect
and puts its textures as PNG into `effects\<name>\`. Paint them (keep the size; colour and alpha both count), then
build. Only the PNGs you changed are built.

![Repaint pressed](guide_img/13_repaint_started.png)

Here the muzzle flash was painted green (left: game, right: painted):

![Before and after](guide_img/14_paint_before_after.png)

The row then shows which textures are painted:

![Painted](guide_img/15_repaint_painted.png)

## 7. Model (optional)

A new look comes from Blender. The step says what to do: open the project in Blender, start from the base unit in
the CoH2 tab, edit, Check, Export with the unit key. Skip it to keep the game model.

![Model step](guide_img/16_model_step.png)

*Blender walkthrough with screenshots: to come (soldier, vehicle, own gun model).*

## 8. Abilities

**Abilities** page: search a game ability (here the Conscript molotov). A game ability stays as it is; press
**Make a new ability from it**, name it.

![Game ability](guide_img/18_ability_game.png)
![Name the new ability](guide_img/19_ability_new_name.png)

Set cost, timers, range (empty = game value). Here munitions 35, range 30.

![Ability cost and range](guide_img/20_ability_edit.png)

Pick where the button sits on the unit's ability card (row, column), and under **Who gets it** add your unit.
**Save**.

![Card spot and who gets it](guide_img/21_ability_card_and_give.png)

## 9. Upgrades and requirements

**Upgrades** page: same idea. Pick a game upgrade (here Conscript Grenade Package), **Make a new upgrade from it**,
set cost, research time and **Research at** (a building). Save.

![Game upgrade](guide_img/22_upgrade_game.png)
![Own upgrade](guide_img/23_upgrade_edit.png)

Requirements: on an ability or upgrade, **Add a requirement**. Here Big Molotov needs the new upgrade Better
Grenades. Choose whether the button is greyed or hidden until met, and whether the game's own requirements stay.

![Requirement](guide_img/24_requirement.png)

## 10. Commanders

**Commanders** page: pick a game commander, **Make a new one from it**, give it a name and description.

![Game commander](guide_img/25_commander_game.png)
![Own commander](guide_img/26_commander_own.png)

On the **Abilities** tab of that page, make your own commander ability from a game one and set its command points
(here Heavy Barrage, copy of the 152mm strike, 8 CP).

![Commander ability](guide_img/27_cm_ability_edit.png)

Back on your commander, **Change** a slot and pick your ability. Save.

![Pick for a slot](guide_img/28_cm_slot_pick.png)
![Commander finished](guide_img/29_commander_done.png)

## 11. Check and test in game

**Check mod** lists everything a build would refuse, plus how your parts link: who builds the unit, what an
ability needs, what uses what. "No problems found" = it builds.

![Check mod](guide_img/36_check_mod.png)

The unit's last step, **Test in game**: close CoH2 and WorldBuilder, press Test in game. It builds the mod,
starts the private server, BattleServer and the game. It also tells you where to find the unit.
**Build only** makes the mod without starting the game.

![Test in game step](guide_img/17_test_step.png)

After playing, **In-game checks** reads the game's warnings.log for your mod.

![In-game checks](guide_img/35_ingame_checks.png)

## 12. Other pages

- **Mod overview**: all your units side by side; blue = differs from the game unit.
  ![Overview](guide_img/30_overview.png)
- **Buildings**: what each building makes and researches with your mod.
  ![Buildings](guide_img/31_buildings.png)
- **Tech tree**: how a player gets a unit, building or upgrade.
  ![Tech tree](guide_img/32_tech_tree.png)
- **History**: every save; go back, or save a named snapshot.
  ![History](guide_img/34_history.png)

## 13. Share and play with a friend

**Packs** shares parts of a mod as a pack file, or brings a pack from someone else in.

![Packs](guide_img/33_packs.png)
![Share from this project](guide_img/37_packs_share.png)

**Launcher** (top bar, 4): pick the mod, **Pack player zip** and send it. Your friend unzips it and presses
"Install from this package". Then one of you presses **Host**, the other **Join**. Both need the same mod files.

![Launcher](guide_img/38_launcher.png)
