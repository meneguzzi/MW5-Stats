# MW5 Stats

Building a 'Mech in *MechWarrior 5: Mercenaries* is choosing weapons, heat sinks, ammunition and armor so that they fit the chassis's hardpoints, tonnage and equipment slots.
*Min-maxing* a build means finding the choice that maximises one measure of combat performance, such as the damage of a single volley or the damage per second the mech can keep up.
The community spreadsheets we started from cover only the base game, and part of their data reaches LibreOffice as broken Google Sheets functions.
Thus, we extract the data directly from the game's asset files and rebuild the tooling on top of it, so that it covers every mech and weapon up to the latest DLC.

This repository contributes three tools.
First, we provide a rebuilt Mech Builder spreadsheet, `MW5 Mech Builder (rebuilt).ods`, with all 644 player mech variants, 134 weapons (tier-1 Inner Sphere plus Clan), Omni hardpoints, and plain LibreOffice formulas throughout.
Second, we provide a loadout optimiser, `tools/optimize.py`, which finds the build with the highest alpha strike or sustained DPS for a given mech, or the whole trade-off between the two.
Finally, we provide the scripts that extract and decode the game's `.pak` file, using only the Python standard library.

## Quick start

Open `MW5 Mech Builder (rebuilt).ods` in LibreOffice Calc.
On the MechBuilder sheet, pick a mech in B9, pick weapons in the coloured hardpoint rows (12-29 for energy, ballistic and missile slots, 30-35 for Omni slots), and enter the total cooling in F9.
The sheet then reports alpha damage, damage until overheating, DPS, sustained DPS, recommended ammunition and the tonnage left for armor.
The MechBuilder cells keep the cached values of the original file until LibreOffice recalculates them, so press Ctrl+Shift+F9 (Data > Calculate > Recalculate Hard) the first time you open it.

The optimiser runs without setup:

```sh
python3 -I tools/optimize.py MAD-4A --goal alpha                # biggest volley that does not overheat
python3 -I tools/optimize.py MAD-4A --goal dps --min-range 300  # best sustained DPS, weapons reaching >= 300 m
python3 -I tools/optimize.py TBR-PRIME --tech Clan --goal dps --min-range 300  # Timber Wolf (Mad Cat), Omni slots
python3 -I tools/optimize.py MAD-4A --goal pareto --min-range 300  # every alpha / sustained-DPS trade-off
```

Further options choose the Inner Sphere weapon tier (`--tier 0-5`, default 1) and restrict the weapons (`--tech IS|Clan|all`, `--exclude Flamer,MachineGun`, `--min-range`), the minimum armor (`--armor 0.8` reserves 80% of max armor; spare tonnage also goes to armor, up to the maximum), the ammunition reserved (`--ammo-minutes 2`), whether equipment slots count (`--no-slots` ignores them), the heat sinks allowed (`--heatsinks`), and the number of builds listed (`--top N`).
By default (`--heatsinks mixed`) the optimiser chooses how many single and double heat sinks to fit, using the chassis's double type (IS double on single-sink chassis); `--heatsinks single`, `double`, `clan-double` or `chassis` restricts it to one type, and a list such as `single,clan-double` allows exactly those types.
Heat sinks first fill the engine heat-sink slots, one heat sink of any type per slot.
The remaining heat sinks must fit whole inside one location, so a double needs 3 (IS) or 2 (Clan) free equipment slots in the same location, while singles and ammunition bins take any slot left; the optimiser prints where each item goes.
We assume that items within a location can be rearranged, so a location's free slots are contiguous.
Slots rather than tonnage often limit doubles: with IS doubles only, the MAD-4A fits 2 in its engine and 11 in its torsos and arms, which leaves the single free slots in its head, centre torso and legs unusable.

Once a build is chosen, the optimiser uses its spare tonnage: by default first for heat sinks that raise sustained DPS, then for extra ammunition for the weapons with the fewest minutes of fire, then for armor up to the maximum.
`--fill` changes that order, e.g. `--fill armor,heatsinks,ammo`, or turns it off with `--fill none`; the build's weapons and its score never change.
The goals ending in `+hp` skip this step, since their armor is part of what they optimise.

The *alpha strike* is the damage of firing every weapon once, and the optimiser only accepts volleys whose heat stays below the mech's heat capacity.
*Sustained DPS* is the all-out DPS multiplied by the fraction of time the mech can fire when it shoots until it reaches its heat capacity and then waits to cool down completely.
A build is *heat-neutral* when its heat per second does not exceed its cooling, so it can fire indefinitely and its sustained DPS equals its all-out DPS.
The goal `pareto` lists the *Pareto frontier* of alpha and sustained DPS, that is, every build for which no other build has at least the same alpha and at least the same sustained DPS with one of them strictly higher; each build gets the heat sinks that maximise its sustained DPS while its alpha stays fireable.
For the MAD-4A with weapons reaching at least 300 m, the frontier has 24 builds, from 3 Binary Lasers and 2 Medium Pulse Lasers (66 alpha, 5.46 sustained DPS) to a medium-laser build with 18.5 alpha and 9.39 sustained DPS.
For the MAD-4A with IS weapons and full armor, the single-objective goals find the following builds:

| Goal | Best build | Result |
|---|---|---|
| Alpha | 3x Binary Laser (Blazer), 2x Medium Pulse Laser, +4 IS double heat sinks | 66 damage per volley at 47.2 heat (capacity 48), 9.4 DPS, 10 s to overheat, 2.6 sustained DPS |
| Sustained DPS, range >= 300 m | 1x Medium Laser (Short Burst), 2x Medium Pulse Laser, 2x Medium X-Pulse Laser, +32 single and 4 IS double heat sinks | 9.39 sustained DPS (10.2 all-out), 185 s to overheat |

The optimiser can also fit *mech upgrades*, the upgrade blueprints the game applies to a 'Mech's upgrade slots (5 to 10 per variant), such as Damage Tuning or Refined Armor.
Without `--traits` it fits none.
`--traits dmg-e2,cap1` fixes the listed upgrades, a bare `--traits` lets the optimiser choose them, and `--traits armor2,auto` fixes some and lets it choose the rest; `python3 -I tools/traits.py` and `--help` list the mnemonics.
Upgrade bonuses add to the weapon's tier bonuses of the same kind, and heat capacity and cooling bonuses apply to the mech's total; the game data does not confirm either rule.
With upgrades chosen by the optimiser, the MAD-4A reaches 12.30 sustained DPS (from 9.39) and 79.2 alpha (from 66).
Armor and structure upgrades only count towards the goals ending in `+hp`, which add protection (armor plus structure points) as a further objective and list the frontier.
Thus, to trade armor against firepower, we lower the minimum armor and use such a goal, e.g. `--goal dps+hp --armor 0.7 --traits`, instead of passing `--armor` above 1, since max armor is a hard cap.
Choosing upgrades for these frontiers is still slow (minutes on the MAD-4A).

The optimiser uses the same damage, heat and tonnage model as the MechBuilder sheet; with single heat sinks only, its builds produce the same figures when entered in the sheet (`tools/verify_build.py` checks this without opening LibreOffice).
However, the optimiser differs from the sheet in three ways: it mixes single and double heat sinks where the sheet assumes singles, it places heat sinks and ammunition in the slots of each location, and it rounds ammunition up to half tons.

## Folder layout

| Path | What it is |
|---|---|
| `MW5 Mech Builder.ods` | The original community Mech Builder (Google Sheets export, base game only). Kept unchanged as the template. |
| `MW5 Mech Builder (rebuilt).ods` | Generated by `tools/rebuild_builder.py`. |
| `Mechwarrior 5 Chassis_Variant Reference Guide.ods` | A hand-made community reference for the base game and Heroes of the Inner Sphere. Kept for comparison. |
| `gamedata/` | Game assets decoded to JSON, plus `model.json`, the flattened mech and weapon records. |
| `tools/` | The extraction, decoding, rebuild, verification and optimisation scripts. |
| `sarna/` | Local Markdown copies of the Sarna.net BattleMechs and Equipment tables, used for cross-checking. |
| `sarna-pages.md` | Links to the Sarna pages. |

## Optional solver environment

The tools need only the Python standard library.
On the `lp-solver` branch we are investigating integer-programming solvers for the optimiser, and `environment.yml` defines a conda environment with them:

```sh
conda env create -f environment.yml
conda activate mw5-stats
python -I tools/optimize.py MAD-4A --goal dps --min-range 300 --traits --solver cbc
```

The `--solver` option chooses the solver, and every solver reports through the same model, so their results can be compared directly.
The default, `python`, needs nothing beyond the standard library and supports every goal.
`cbc` formulates the problem as a mixed-integer programme for COIN-OR Cbc (through cylp) and proves its build optimal; it supports the `alpha` and `dps` goals, with or without upgrades, and lists only the optimum.
On the MAD-4A and AS7-K both solvers find the same values; `cbc` is faster for alpha and slower for sustained DPS with upgrades (44 to 88 s against 12 to 15 s).

## Rebuilding from the game files

The rebuild requires Python 3 (standard library only) and an installed copy of the game.
The game ships its data in a single pak file, `MW5Mercs/Content/Paks/MW5Mercs-WindowsNoEditor.pak`, in Unreal Engine 4.26 pak version 11 with no encryption and no compression.
The scripts open this file read-only.

```sh
PAK=".../MechWarrior 5 Mercenaries/MW5Mercs/Content/Paks/MW5Mercs-WindowsNoEditor.pak"
OUT=/path/to/scratch/MW5-pak          # extracted assets, about 30 MB of data

python3 -I tools/pak.py extract "$PAK" "$OUT"   # the files gamedata/ is built from
python3 -I tools/dump_gamedata.py "$OUT"   # -> gamedata/*.json (a second argument writes elsewhere)
python3 -I tools/model.py                  # -> gamedata/model.json (prints a summary; takes the folder as argument)
python3 -I tools/rebuild_builder.py        # -> MW5 Mech Builder (rebuilt).ods
python3 -I tools/odscalc.py "MW5 Mech Builder (rebuilt).ods" check WeaponStatsSummary MechStatsSummary
```

| Script | Purpose |
|---|---|
| `pak.py` | Lists the files in a pak and extracts those matching a pattern; by default, the files `dump_gamedata.py` needs. |
| `uasset.py` | Decodes one cooked asset (`.uasset` + `.uexp`, tagged properties) to JSON. |
| `dump_gamedata.py` | Decodes the extracted assets into the grouped JSON files in `gamedata/`; it also defines which pak files to extract (`EXTRACT`). |
| `model.py` | Flattens them into one record per mech and per weapon: hardpoints by type and size, armor, heat, and weapon cycle times. |
| `rebuild_builder.py` | Regenerates the data sheets of the spreadsheet. |
| `odscalc.py` | A small formula evaluator. It checks that every generated formula matches its stored value without opening LibreOffice. |
| `odsdump.py` | Prints any sheet's cells and formulas. |
| `optimize.py` | Finds the best loadout for a mech: the search and its command line. |
| `loadout.py` | Weapon metrics, the heat model and hardpoint fitting shared by the optimiser and its goals. |
| `heatsinks.py` | Heat-sink types, engine and per-location placement, and the heat-sink mixes worth trying. |
| `traits.py` | Mech upgrades: mnemonics, effects, and the upgrades relevant to a build. |
| `goals.py` | The optimisation goals (`alpha`, `dps`, `pareto`, and each with `+hp`); a new goal is one subclass of `Goal` added to `GOALS`. |
| `verify_build.py` | Enters a build in the rebuilt MechBuilder sheet in memory and prints the sheet's results. |
| `sarna/html2md.py` | Converts the Sarna pages' tables to Markdown. |

## How the numbers are modelled

The spreadsheet models every Inner Sphere weapon at tier 1, that is, the base item without brand bonuses, and the optimiser does the same unless given `--tier`.
For tiers 0 and 2-5 the optimiser uses the weapon's tier asset and applies its bonuses, which reproduces Sarna's values for every tier we checked (ER PPC, Flamer and LRM 10 at tier 3; Large Chemical Laser at tiers 1, 3 and 5).
One bonus, the cooldown reduction of MRMs, Large Chemical Lasers and SRM 2 Streams, is in seconds rather than a percentage, as the Large Chemical Laser's rates of fire on Sarna show.
The X-pulse lasers remain unverified, since Sarna lists no values for them, and at tier 5 they dominate the sustained-DPS builds (19.03 DPS on the MAD-4A, against 14.39 without them); treat such builds with caution, or leave them out with `--exclude SmallXPulseLaser,MediumXPulseLaser,LargeXPulseLaser`.
Clan weapons exist at a single tier, so we apply their built-in bonuses, which reproduces Sarna's tier-6 values.
A burst autocannon fires all its shots on one trigger pull, and the time between pulls is the cooldown plus the time the burst takes to fire.
A missile launcher likewise fires all its missiles, and every volley in the case of ATMs, on one trigger pull, so its cycle time includes the intervals between missiles and between volleys.
The sheet reserves enough ammunition for 3 minutes of continuous fire, following the original sheet's rule, and the optimiser rounds that reserve up to half tons.
A weapon fits a hardpoint of its own type, or an Omni hardpoint, of the same size or larger.

The model leaves out Ultra AC jamming and double-tap, the quirks of individual mechs, and the loss of damage with range.
The game lists machine-gun and flamer damage as damage over a firing duration of 0 s, and we follow the original sheet in reading that figure as damage per second, which remains an assumption.

## How the data was checked

We cross-checked the decoded data against Sarna.net.
Hardpoint type and size counts match for 600 of the 615 variants that appear in both sources, and free tonnage at max armor matches for 620 of 630, where most of the remainder are mechs with built-in equipment that the base tonnage does not count.
Clan weapon stats with their bonuses applied match Sarna's tier-6 values.
Within the spreadsheet, every generated formula (about 27,000) re-evaluates to its stored value, and the original sample build (Atlas AS7-K) produces the same results as before.

The data reflects the game as patched on 27 October 2026, which changed the base heat capacity or cooling of 52 variants, the arm slots of the SR-4 and the Light Gauss Rifle's ammunition.
After that refresh the formulas still check, and the optimiser's example builds in this README are unchanged.

## Sources and licences

The game data is decoded from *MechWarrior 5: Mercenaries* (copyright Piranha Games), and both the JSON in `gamedata/` and the numbers in the rebuilt spreadsheet derive from the game's assets.
Consider this before publishing the repository, since you may prefer to leave `gamedata/` untracked (see `.gitignore`).
The tables in `sarna/` come from [Sarna.net](https://www.sarna.net/) under the CC BY-NC-SA 3.0 licence.
The original spreadsheets are community-made, credit their authors inside them, and remain here as templates and references.
