# mw5opt: a loadout optimiser for MechWarrior 5: Mercenaries

Building a 'Mech in *MechWarrior 5: Mercenaries* is choosing weapons, heat sinks, ammunition, armor and upgrades so that they fit the chassis's hardpoints, tonnage and equipment slots.
*Min-maxing* a build means finding the choice that maximises one measure of combat performance, such as the damage of a single volley or the damage per second the mech can keep up.
Community calculators help with one build at a time, but leave the search to the player, and their data falls behind every patch and DLC.
Thus, we read the data directly from the player's own copy of the game and search the space of builds exhaustively, so that the results cover every mech and weapon the installed game contains.

This repository contributes two tools.
First, `mw5-data` finds the game's data file, reads the mech, weapon and upgrade data out of it, and stores it as JSON on the player's machine.
Second, `mw5-optimize` finds, for a given mech, the build with the highest alpha strike or sustained DPS, or the whole trade-off between the two, optionally with mech upgrades and with armor as a further objective.
Both need only Python 3.11 or later and its standard library.
The repository contains no game data, and every user generates it from a copy of the game they own.

## Installation

```sh
pip install git+https://github.com/meneguzzi/MW5-Stats
mw5-data                                           # reads your installed game; run it again after each patch or DLC
```

`mw5-data` looks for the game in the usual Steam and Epic folders on Windows, in Steam's Proton folders on Linux, and in CrossOver bottles on macOS.
If it does not find the game, give it the data file with `mw5-data --pak PATH`, where PATH ends in `MW5Mercs/Content/Paks/MW5Mercs-WindowsNoEditor.pak`; `mw5-data --list-candidates` shows where it looked.
It reads that file without changing it, extracts about 5,000 data assets into a temporary folder, decodes them, and removes the folder, all in a few seconds.
It writes the decoded data, about 40 MB, to `%LOCALAPPDATA%\mw5opt` on Windows, `~/Library/Application Support/mw5opt` on macOS and `~/.local/share/mw5opt` elsewhere; `--data DIR` or the `MW5OPT_DATA` environment variable choose another folder.
It reads the Steam and Epic releases, whose data file is an unencrypted Unreal Engine 4 pak (version 11), and we have not tested other releases.
`mw5-data` also records the date and size of the data file it read, so `mw5-optimize` shows which game version its data comes from and warns when the game has changed since, for example after a patch; run `mw5-data` again to update the data.

## Usage

```sh
mw5-optimize MAD-4A --goal alpha                  # biggest volley that does not overheat
mw5-optimize MAD-4A --goal dps --min-range 300    # best sustained DPS, weapons reaching >= 300 m
mw5-optimize TBR-PRIME --tech Clan --goal dps     # Timber Wolf (Mad Cat), Omni hardpoints
mw5-optimize MAD-4A --goal pareto --min-range 300 # every alpha / sustained-DPS trade-off
mw5-optimize MAD-4A --goal dps --traits           # also choose the mech upgrades
mw5-optimize --list mechs marauder                # find a mech's code; also --list weapons, --list upgrades
```

You can name a mech by its variant code (`MAD-4A`) or its full name (`MARAUDER II MAD-4A`), in any letter case.
Further options set the Inner Sphere weapon tier (`--tier 0-5`, default 1), restrict the weapons (`--tech IS|Clan|all`, `--exclude`, `--min-range`), and set the minimum armor (`--armor 0.8` reserves 80% of max armor), the minutes of ammunition to carry (`--ammo-minutes 2`), whether equipment slots count (`--no-slots` ignores them), which heat sinks to use (`--heatsinks`), and how many builds to list (`--top N`); `mw5-optimize --help` lists them all.
`--tech IS`, the default, covers Inner Sphere weapons, including lost technology, the Solaris arena weapons (rapid-fire autocannons and the PPC-X), and primitive ones (rifles and chemical lasers).
`--exclude` takes weapon names and classes of weapons in any mix, e.g. `--exclude lrm,srm,mrm,pulse,MachineGun`, and `mw5-optimize --list classes` shows every class and the weapons it covers.
`--year 3025` leaves out the weapons and heat sinks that the game introduces after that year, so that a build fits a point in the campaign; double heat sinks, for example, appear in 3040.
A mech keeps the heat sinks it comes with, and you get the ones you ask for, as in `--heatsinks double`; the optimiser warns when either does not fit the year.
It also warns when the mech comes with other equipment from after that year, since the mech is then probably not available yet.
The game data gives no date for mechs or upgrades, and dates most Clan weapons to 2300, long before a player can find them, so `--year` does not restrict those.

The *alpha strike* is the damage of firing every weapon once, and the optimiser only accepts volleys whose heat stays below the mech's heat capacity.
*Sustained DPS* is the all-out DPS times the fraction of time the mech can fire when it shoots until it reaches its heat capacity and then waits to cool down completely.
A build is *heat-neutral* when its heat per second does not exceed its cooling, so it can fire indefinitely and its sustained DPS equals its all-out DPS.
The goal `pareto` lists the *Pareto frontier* of alpha and sustained DPS, that is, every build for which no other build has at least the same alpha and at least the same sustained DPS with one of them strictly higher.
For the MAD-4A with weapons reaching at least 300 m, the frontier has 15 builds, from 3 PPC-Xs and 2 Medium Pulse Lasers (84 alpha, 13.42 sustained DPS) to 2 PPC-Xs with more heat sinks (48 alpha, 16.01 sustained DPS).
For the MAD-4A with Inner Sphere weapons and full armor, the single-objective goals find the following builds:

| Goal | Best build | Result |
|---|---|---|
| Alpha | 3x PPC-X, 2x Medium Pulse Laser, +8 single and 12 IS double heat sinks | 84 damage per volley at 26.2 heat (capacity 72), 31.9 DPS, 12 s to overheat, 13.4 sustained DPS |
| Sustained DPS, range >= 300 m | 2x PPC-X, +23 single and 7 IS double heat sinks | 16.01 sustained DPS (19.2 all-out), 82 s to overheat |

### Heat sinks and slots

By default (`--heatsinks mixed`) the optimiser chooses how many single and double heat sinks to fit, using the chassis's double type (IS double on single-sink chassis); `--heatsinks single`, `double`, `clan-double` or `chassis` restricts it to one type, and a list such as `single,clan-double` allows exactly those types.
Heat sinks first fill the engine heat-sink slots, one heat sink of any type per slot.
The remaining heat sinks must fit whole inside one location, so a double needs 3 (IS) or 2 (Clan) free equipment slots in the same location, while singles and ammunition bins take any slot left; the optimiser prints where each item goes.
We assume that the player can rearrange the items within a location, so a location's free slots are contiguous.
Slots often limit doubles more than tonnage does; with IS doubles only, the MAD-4A fits 2 in its engine and 11 in its torsos and arms, which leaves the single free slots in its head, centre torso and legs unusable.

Once the optimiser has chosen a build, it spends the build's spare tonnage, by default first on heat sinks that raise sustained DPS, then on extra ammunition for the weapons with the fewest minutes of fire, and then on armor up to the maximum.
`--fill` changes that order, e.g. `--fill armor,heatsinks,ammo`, or turns it off with `--fill none`, and never changes the build's weapons or its score.

### Mech upgrades and armor

The optimiser can also fit *mech upgrades*, the upgrade blueprints the game applies to a 'Mech's upgrade slots (5 to 10 per variant), such as Damage Tuning or Refined Armor.
Without `--traits` it fits none.
`--traits dmg-e2,cap1` fixes the listed upgrades, a bare `--traits` lets the optimiser choose them, and `--traits armor2,auto` fixes some and lets it choose the rest; `mw5-optimize --list upgrades` lists the mnemonics.
When the optimiser also chooses the upgrades, the MAD-4A reaches 21.60 sustained DPS (from 16.01) and 100.8 alpha (from 84).
Armor and structure upgrades only count towards the goals ending in `+hp`, which add protection (armor plus structure points) as a further objective and list the frontier.
Since no build can exceed max armor, we trade armor against firepower by lowering the minimum armor and using such a goal, e.g. `--goal dps+hp --armor 0.7 --traits`.
The optimiser still takes minutes to choose upgrades for these frontiers on the MAD-4A.

### Solvers

The default solver, `--solver python`, is a dynamic programme over the mech's hardpoints that needs only the standard library and supports every goal.
For the `alpha` and `dps` goals, three further solvers formulate the problem as a mixed-integer programme, prove their build optimal, and list only the optimum: `cbc` (COIN-OR Cbc through cylp, `pip install 'mw5opt[cbc]'`), `highs` (HiGHS through SciPy, `pip install 'mw5opt[highs]'`), and `cbc-cli` (the `cbc` program, if it is on your PATH).
Every solver reports through the same model, so you can compare their results directly, and on our test cases they agree.
The integer-programming solvers are faster than the default for alpha and slower for sustained DPS with upgrades.

## How we model the numbers

The optimiser models the damage, heat and ammunition of each weapon per trigger pull and its cycle time, following the community spreadsheet [*MW5 Mech Builder*](https://docs.google.com/spreadsheets/d/1zL7fRMEycIgFkFs645GvO6rxAex92tBzDXLAjByZedI/edit?usp=sharing) ([announcement on r/Mechwarrior5](https://www.reddit.com/r/Mechwarrior5/comments/p8gtdv/mw5_mech_builder_with_dpsheatarmorammo_analysis/)).
Inner Sphere weapons are tier 1, that is, the base item without brand bonuses, unless you give `--tier`.
For tiers 0 and 2-5 the optimiser uses the weapon's tier asset and applies its bonuses, which reproduces Sarna.net's values for every tier we checked (ER PPC, Flamer and LRM 10 at tier 3; Large Chemical Laser at tiers 1, 3 and 5).
One bonus, the cooldown reduction of MRMs, Large Chemical Lasers and SRM 2 Streams, is in seconds and not a percentage, as the Large Chemical Laser's rates of fire on Sarna.net show.
Clan weapons exist at a single tier, so we apply their built-in bonuses, which reproduces Sarna.net's tier-6 values.
A burst autocannon fires all its shots on one trigger pull, and the time between pulls is the cooldown plus the time the burst takes to fire.
A missile launcher likewise fires all its missiles, and every volley in the case of ATMs, on one trigger pull, so its cycle time includes the intervals between missiles and between volleys.
The optimiser reserves enough ammunition for 3 minutes of continuous fire and rounds it up to half tons.
A weapon fits a hardpoint of its own type, or an Omni hardpoint, of the same size or larger.

The model has four known limitations, and builds that depend on them need care.
First, it leaves out Ultra AC jamming and double-tap, the quirks of individual mechs, and the loss of damage with range.
Second, the game lists machine-gun and flamer damage as damage over a firing duration of 0 s, and we read that figure as damage per second, following the original spreadsheet; since this remains an assumption, `--exclude` or `--min-range` give builds that do not rely on it.
Third, we could not check the X-pulse lasers, since Sarna.net lists no values for them, and at tier 5 they are among the best weapons for sustained DPS; `--exclude SmallXPulseLaser,MediumXPulseLaser,LargeXPulseLaser` leaves them out.
Finally, the game data does not say how upgrade bonuses combine, so we assume that they add to the weapon's tier bonuses of the same kind, and that heat capacity and cooling bonuses apply to the mech's total.

## How we checked the data

We cross-checked the decoded data against [Sarna.net](https://www.sarna.net/wiki/MechWarrior_5:_Mercenaries).
Hardpoint type and size counts match for 600 of the 615 variants that appear in both sources, and free tonnage at max armor matches for 620 of 630, where most of the remainder are mechs with built-in equipment that the base tonnage does not count.
The number of upgrade slots matches for every one of the 523 variants we could pair by name.
For the LB-X autocannons and the PPC-X, which fire several pellets per shot, damage, heat and cooldown match Sarna.net's values, with heat counted once per shot and damage per pellet.
The examples in this README use the game data after the patch of 27 October 2026.

## Development

```sh
pip install -e .                        # from a clone of this repository
python -m unittest discover -s tests    # tests on made-up data; set MW5OPT_DATA to also check real game data
```

`AGENTS.md` describes the code's layout and how to check a change, and `CONTRIBUTING.md` says how to report a wrong result or a bug and what a pull request must contain.

## Licence and acknowledgements

We release the code under the GNU General Public License, version 3 or later (see `LICENSE`).
Piranha Games develops *MechWarrior 5: Mercenaries*, and MechWarrior and BattleTech are trademarks of their owners; this project is unofficial and has no affiliation with either.
The repository contains no game data, since `mw5-data` reads it from the copy of the game each user owns and keeps it on that user's machine.
The weapon model and the sustained-DPS formula follow the community spreadsheet [*MW5 Mech Builder*](https://docs.google.com/spreadsheets/d/1zL7fRMEycIgFkFs645GvO6rxAex92tBzDXLAjByZedI/edit?usp=sharing) (version of 25 April 2023) by [u/OrpheusOfGSR](https://www.reddit.com/user/OrpheusOfGSR/), who shared it in the r/Mechwarrior5 post [*MW5 Mech Builder with DPS/Heat/Armor/Ammo Analysis*](https://www.reddit.com/r/Mechwarrior5/comments/p8gtdv/mw5_mech_builder_with_dpsheatarmorammo_analysis/), and we checked the decoded data against [Sarna.net](https://www.sarna.net/wiki/MechWarrior_5:_Mercenaries)'s tables.
