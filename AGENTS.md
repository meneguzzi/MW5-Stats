# AGENTS.md

This file guides people and coding agents who use, change or contribute to `mw5opt`.
`README.md` describes what the tool does for players, and this file describes how we organise the code and how to check a change.

## Ground rules

- Never commit game data. The decoded data (`gamedata/`, or any folder `mw5-data` writes), extracted assets, and anything copied from the game's files stay on the machine that generated them. Tests use the made-up data in `tests/fixtures.py`.
- Never commit material we do not own: community spreadsheets, copies of Sarna.net pages, or screenshots of the game.
- The package runs on the Python standard library alone (Python 3.11 or later). A solver that needs another package lives in its own module, which the package imports only when the user chooses that solver, and declares the package as an optional extra in `pyproject.toml`.
- The code only ever reads the game's pak file, and nothing may open it for writing.

## Layout

| Path | Contents |
|---|---|
| `src/mw5opt/setup_data.py` | `mw5-data`: finds the pak, extracts the assets the optimiser needs into a temporary folder, decodes them, and writes the data folder. |
| `src/mw5opt/pak.py`, `uasset.py`, `extract.py` | Read an Unreal Engine 4 pak (version 11, unencrypted), decode cooked UE 4.26 assets with tagged properties, and group them into JSON files. `extract.EXTRACT` selects the pak entries and `extract.GROUPS` sorts them; a new group needs entries in both. |
| `src/mw5opt/datadir.py` | The data folder (`--data`, then `MW5OPT_DATA`, then the platform's user data folder), and whether its data still matches the installed game: `mw5-data` records the pak's size and date in `source.json`, and `staleness()` compares them with the pak. |
| `src/mw5opt/model.py` | Flat mech and weapon records from the decoded data, with tier and upgrade bonuses (`weapons(tier)`, `with_quirks`). |
| `src/mw5opt/loadout.py` | Weapon metrics per trigger pull, the heat model (`sustained_dps`, `time_to_overheat`, `alpha_fireable`), hardpoint fitting. |
| `src/mw5opt/heatsinks.py` | Heat-sink types and their placement in engine slots and locations. |
| `src/mw5opt/traits.py` | Mech upgrades: mnemonics, effects, and the upgrades relevant to a build. |
| `src/mw5opt/availability.py` | What `--year` leaves out, and the warnings about requests that do not fit the year. |
| `src/mw5opt/weaponclass.py` | Classes of weapons, defined by the game's weapon tags, for `--exclude` and `--list classes`. |
| `src/mw5opt/goals.py` | The goals (`alpha`, `dps`, `pareto`, and each with `+hp`). |
| `src/mw5opt/fill.py` | Spends the spare tonnage of the builds a solver chose (`--fill`). |
| `src/mw5opt/backend.py`, `search.py`, `milp*.py` | The solvers behind `--solver`: the dynamic programme (`python`) and the mixed-integer programmes (`cbc`, `highs`, `cbc-cli`). |
| `src/mw5opt/optimize.py` | `mw5-optimize`: the command line and the report. |
| `tests/` | Unit tests on made-up data, and one check on real data. |
| `tools/` | Developer scripts: `bench_milp.py` benchmarks the solvers; `html2md.py` converts Sarna.net tables to Markdown for cross-checking. |

## Setting up

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/mw5-data --data gamedata          # from your own copy of the game; git ignores gamedata/
export MW5OPT_DATA=$PWD/gamedata
.venv/bin/mw5-optimize MAD-4A --goal dps --min-range 300
```

The integer-programming solvers need `pip install -e '.[cbc]'` or `'.[highs]'`, or the conda environment in `environment.yml` (`conda env create -f environment.yml`); `cbc-cli` needs only the `cbc` program on the PATH.

## The model

Every solver returns `search.Result` records that the same Python model scores, so you can compare results from different solvers directly, and a change to the model changes every solver at once.

- Damage, heat and ammunition are per trigger pull; the cycle time adds burst and missile intervals to the cooldown (`loadout.weapon_metrics`).
- Sustained DPS is the all-out DPS times d / (d + c), where d = (capacity - 3) / (HPS - cooling) is the time to overheat and c = capacity / cooling the time to cool down; a build with HPS <= cooling is heat-neutral and keeps its all-out DPS.
- An alpha strike is acceptable only when its heat stays below the heat capacity.
- Heat sinks fill the engine heat-sink slots first; the rest fit whole inside one location, and single-slot items take any free slot. We assume that the player can rearrange the items inside a location.
- Upgrade and tier bonuses of the same kind add up; heat capacity and cooling bonuses apply to the mech's total. The game data does not confirm either rule.
- `Cooldown_Quirk_C` adds seconds; every other quirk is a fraction.
- The model leaves out Ultra AC jamming and double-tap, per-mech quirks, and damage falloff with range, and it reads machine-gun and flamer damage as damage per second.

Cooked assets omit any property equal to its class default, so a missing field means the default (usually 0 or false), and an upgrade's value may appear only in its class asset's `Default__<Class>_C` export.
Distances in the assets are in centimetres.
An `IntroDate` counts ticks of 100 ns from 1 January of year 1 (`model.intro_year`); weapons and heat sinks have one, and `availability.HS_YEAR` holds the years of the latter.

## Extending

- To add a goal, subclass `goals.Goal` and add an instance to `GOALS`. The subclass declares `objectives`, the `dims` the search may prune on (every `Build` field its `score` reads), and `score(build, env)`; `hs_key`, `keep`, `uses_hp` and `fill` are optional. `--goal` lists the new goal automatically.
- To add a solver, subclass `backend.Backend` (`unsupported`, `run`) and register it in `BACKENDS` and `HELP`. A new MILP solver needs only an adapter module with `solve(model, objective, maximize=True, timing=None)`, which you register in `milp.ADAPTERS` and `BACKENDS`.
- Put a fix to how the game behaves in the model (`loadout.py`, `heatsinks.py`, `traits.py`, `model.py`), so that every solver gets it.

## Checking a change

```sh
PYTHONPATH=src:tests python3 -m unittest discover -s tests        # or, after pip install -e ., python -m unittest discover -s tests
MW5OPT_DATA=gamedata PYTHONPATH=src:tests python3 -m unittest discover -s tests   # also checks real game data
```

The tests compare the dynamic programme with brute force on made-up mechs, and the `cbc-cli` solver with the dynamic programme when the `cbc` program is on the PATH.
For a change to the model or a solver, also run the cases in `tools/bench_milp.py --cases all` (or the examples in the README) before and after the change, and report which results moved and why.
For a change to the data extraction, generate a fresh data folder with `mw5-data --data SCRATCH`, compare it with the previous one, and report the game version, that is, the date of the pak file, which `mw5-data` writes to `source.json`.
GitHub Actions runs the unit tests on Python 3.11 and 3.13 for every push and pull request.
When a commit changes no code, such as one that only edits documentation, the issue forms or `.gitignore`, add `[skip ci]` to its commit message, so that GitHub Actions does not run the tests for it.

## Contributing

`CONTRIBUTING.md` states what an issue or pull request must contain, the certification for AI-assisted contributions, and the writing rules for documentation; agents preparing a pull request follow it and fill in `.github/PULL_REQUEST_TEMPLATE.md`, leaving its certification boxes for the person who opens the pull request.

## Licence

We release `mw5opt` under the GNU General Public License, version 3 or later (`LICENSE`).
By contributing, you agree to release your contribution under the same licence.
