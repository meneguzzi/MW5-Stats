# AGENTS.md

This file guides people and coding agents who use, change or contribute to `mw5opt`.
`README.md` describes what the tool does for players; this file describes how the code is organised, how to check a change, and what a contribution must meet.

## Ground rules

- Never commit game data. The decoded data (`gamedata/`, or any folder `mw5-data` writes), extracted assets, and anything copied from the game's files stay on the machine that generated them. Tests use the made-up data in `tests/fixtures.py`.
- Never commit material we do not own: community spreadsheets, copies of Sarna.net pages, or screenshots of the game.
- The package runs on the Python standard library alone (Python 3.9 or later). A solver that needs another package lives in its own module, imported only when that solver is chosen, and declares the package as an optional extra in `pyproject.toml`.
- The game's pak file is only ever read. No code may open it for writing.

## Layout

| Path | Contents |
|---|---|
| `src/mw5opt/setup_data.py` | `mw5-data`: finds the pak, extracts the assets the optimiser needs into a temporary folder, decodes them, and writes the data folder. |
| `src/mw5opt/pak.py`, `uasset.py`, `extract.py` | Read an Unreal Engine 4 pak (version 11, unencrypted), decode cooked UE 4.26 assets with tagged properties, and group them into JSON files. `extract.EXTRACT` selects the pak entries and `extract.GROUPS` sorts them; a new group needs entries in both. |
| `src/mw5opt/datadir.py` | The data folder: `--data`, then `MW5OPT_DATA`, then the platform's user data folder. |
| `src/mw5opt/model.py` | Flat mech and weapon records from the decoded data, with tier and upgrade bonuses (`weapons(tier)`, `with_quirks`). |
| `src/mw5opt/loadout.py` | Weapon metrics per trigger pull, the heat model (`sustained_dps`, `time_to_overheat`, `alpha_fireable`), hardpoint fitting. |
| `src/mw5opt/heatsinks.py` | Heat-sink types and their placement in engine slots and locations. |
| `src/mw5opt/traits.py` | Mech upgrades: mnemonics, effects, and the upgrades relevant to a build. |
| `src/mw5opt/goals.py` | The goals (`alpha`, `dps`, `pareto`, and each with `+hp`). |
| `src/mw5opt/fill.py` | Use of a chosen build's spare tonnage (`--fill`). |
| `src/mw5opt/backend.py`, `search.py`, `milp*.py` | The solvers behind `--solver`: the dynamic programme (`python`) and the mixed-integer programmes (`cbc`, `highs`, `cbc-cli`). |
| `src/mw5opt/optimize.py` | `mw5-optimize`: the command line and the report. |
| `tests/` | Unit tests on made-up data, and one check on real data. |
| `tools/` | Developer scripts: `bench_milp.py` benchmarks the solvers; `html2md.py` converts Sarna.net tables to Markdown for cross-checking. |

## Setting up

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/mw5-data --data gamedata          # from your own copy of the game; gamedata/ is ignored by git
export MW5OPT_DATA=$PWD/gamedata
.venv/bin/mw5-optimize MAD-4A --goal dps --min-range 300
```

The integer-programming solvers need `pip install -e '.[cbc]'` or `'.[highs]'`, or the conda environment in `environment.yml` (`conda env create -f environment.yml`); `cbc-cli` needs only the `cbc` program on the PATH.

## The model

Every solver returns `search.Result` records scored by the same Python model, so results from different solvers are directly comparable, and a change to the model changes every solver at once.

- Damage, heat and ammunition are per trigger pull; the cycle time adds burst and missile intervals to the cooldown (`loadout.weapon_metrics`).
- Sustained DPS is the all-out DPS times d / (d + c), where d = (capacity - 3) / (HPS - cooling) is the time to overheat and c = capacity / cooling the time to cool down; a build with HPS <= cooling is heat-neutral and keeps its all-out DPS.
- An alpha strike is acceptable only when its heat stays below the heat capacity.
- Heat sinks fill the engine heat-sink slots first; the rest fit whole inside one location, and single-slot items take any free slot. Items inside a location are assumed to be rearrangeable.
- Upgrade and tier bonuses of the same kind add up; heat capacity and cooling bonuses apply to the mech's total. The game data does not confirm either rule.
- `Cooldown_Quirk_C` adds seconds; every other quirk is a fraction.
- Not modelled: Ultra AC jamming and double-tap, per-mech quirks, damage falloff with range. Machine-gun and flamer damage is read as damage per second.

Cooked assets omit any property equal to its class default, so a missing field means the default (usually 0 or false), and an upgrade's value may sit in its class asset's `Default__<Class>_C` export.
Distances in the assets are in centimetres.

## Extending

- A new goal is one subclass of `goals.Goal` added to `GOALS`. It declares `objectives`, the `dims` the search may prune on (every `Build` field its `score` reads), and `score(build, env)`; `hs_key`, `keep`, `uses_hp` and `fill` are optional. `--goal` lists it automatically.
- A new solver is one subclass of `backend.Backend` (`unsupported`, `run`) registered in `BACKENDS` and `HELP`. A new MILP solver needs only an adapter module with `solve(model, objective, maximize=True, timing=None)`, registered in `milp.ADAPTERS` and `BACKENDS`.
- A fix to how the game behaves belongs in the model (`loadout.py`, `heatsinks.py`, `traits.py`, `model.py`), where every solver gets it, rather than in one solver.

## Checking a change

```sh
PYTHONPATH=src:tests python3 -m unittest discover -s tests        # or, after pip install -e ., python -m unittest discover -s tests
MW5OPT_DATA=gamedata PYTHONPATH=src:tests python3 -m unittest discover -s tests   # also checks real game data
```

The tests compare the dynamic programme with brute force on made-up mechs, and the `cbc-cli` solver with the dynamic programme when `cbc` is installed.
A change to the model or a solver also needs its effect on real data: run the cases in `tools/bench_milp.py --cases all` (or the examples in the README) before and after the change, and report which results moved and why.
A change to the data extraction needs a fresh `mw5-data --data SCRATCH` and a comparison with the previous data folder; report the game version, that is, the date of the pak file, which `mw5-data` writes to `source.json`.
GitHub Actions runs the unit tests on Python 3.9, 3.11 and 3.13 for every push and pull request.

## Contributing

Issues and pull requests are welcome; open an issue first for anything larger than a fix, so that we can agree on where it belongs.

Before you open a pull request:

1. Reproduce the problem on real game data if you can, and say which mech, options and game version (pak date) you used. A fix checked only on made-up data is weaker evidence; say so if that is what you have.
2. Run the checks above, and add a test on made-up data for the behaviour you fixed or added.
3. Keep the change to one problem. No unrelated reformatting, renames, or cleanup on the way; mention anything else you noticed in the pull request instead.
4. Never include game data, extracted assets, or material from other sources (see the ground rules).
5. If your change alters results, list the cases that changed, the old and new values, and why the new ones are right.

Using AI tools to write a contribution is fine, and most of this project was built that way. Submitting output you have not read and do not stand behind is not. By opening a pull request you certify that:

- you read every line of the diff and understand why each change is there;
- it fixes a real, reproducible problem or adds something the project lacks, rather than a plausible-looking change;
- it is minimal, scoped to the problem it claims to solve;
- it is not malicious: nothing obfuscated, and nothing that does other than what its description says.

Pull requests that read as unreviewed AI output, such as sprawling diffs, invented game mechanics with no evidence, or changes that do not match their own description, will be closed without a detailed review.

### Writing

Documentation is read by players deciding whether to trust a build and by agents changing the code, and padding harms both.

- Every sentence states a fact: a measurement, a rule of the game, a version, a reason.
- State what was measured and what was not. Mark anything reasoned but untested as such, and never present an inference as a result.
- Say each fact once, in one file: `README.md` for players, this file for contributors, docstrings for the code they sit in.
- Use plain words; bold only a term on its first definition or a warning that changes what the reader does.

## Licence

`mw5opt` is released under the GNU General Public License, version 3 or later (`LICENSE`).
By contributing, you agree that your contribution is released under the same licence.
