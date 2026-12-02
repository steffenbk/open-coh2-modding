# Open CoH2 Modding

Tools to make and play Company of Heroes 2 mods for offline and private play: new units, stats, weapons,
abilities, upgrades, commanders, models, animations, sounds and effects.

- **Mod Editor**: a local web page to build a mod without touching game files by hand.
- **Blender add-on** (Blender 4.2): bring your own soldier, vehicle and gun models into the game.
- **Engine** (`coh2mod`): turns a mod project into game files.
- **Mod loader + launcher**: loads one mod into the game and lets you host or join a friend with the same mod.
  Modded games play on a private server, so they keep working without Relic's online services.

Built for game build 4.0.24336.0.

## Start here

- Tutorial: [docs/modding-guide.md](docs/modding-guide.md), step by step with screenshots.
- Install, commands and every feature: [modloader/README.md](modloader/README.md).
- Credits and third-party projects: [modloader/CREDITS.md](modloader/CREDITS.md).

## What is not in this repository

- No game files. You need your own copy of Company of Heroes 2 (and the free Company of Heroes 2 Tools for
  WorldBuilder preview and texture conversion).
- No private server. Get the server from its own project (see CREDITS).
- Most tests read the installed game and expect it at a fixed path; set `COH2_GAME`, `COH2_TOOLS` and
  `COH2_BLENDER` to your own folders.

## Legal

Not affiliated with, authorized or endorsed by Relic Entertainment or SEGA. Company of Heroes 2 and related names
and marks belong to their owners. For offline and private play only.
