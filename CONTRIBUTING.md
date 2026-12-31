# Contributing to mw5opt

We welcome reports of builds that do not match the game, bug reports, and new goals or solvers.
`AGENTS.md` describes the code's layout, the model and how to check a change, and this file states what an issue or pull request must contain.

## Ways to contribute

- Report a wrong result: a build, damage, heat or tonnage figure that disagrees with the game. Use the *Wrong result* issue form, with the mech, the command, the game version and the value the game shows.
- Report a bug: `mw5-data` or `mw5-optimize` fails, or `mw5-data` cannot read your copy of the game.
- Propose an improvement: a goal, a solver, a missing game mechanic, or a faster search. Open an issue first for anything larger than a fix, so that we can agree on where it belongs before you write it.

Every report needs the game version, since patches change the data.
`mw5-data` writes the date of the game's data file to `source.json` in the data folder (`mw5-optimize --help` shows where that folder is); please quote it.

## Before you open a pull request

1. Reproduce the problem on real game data if you can, and say which mech, options and game version you used. A fix that you checked only on made-up data is weaker evidence, so say if that is all you have.

2. Run the tests, and add a test on made-up data (`tests/fixtures.py`) for the behaviour you fixed or added:

   ```sh
   PYTHONPATH=src:tests python3 -m unittest discover -s tests
   MW5OPT_DATA=/path/to/data PYTHONPATH=src:tests python3 -m unittest discover -s tests   # also checks real data
   ```

3. Put a fix to how the game behaves in the model (`loadout.py`, `heatsinks.py`, `traits.py`, `model.py`), so that every solver gets it.

4. If your change alters results, list the cases that changed, with old and new values, and say why the new ones are right. The cases in `tools/bench_milp.py --cases all` and the README's examples cover the main goals.

5. Keep the change to one problem. No unrelated reformatting, renames, or cleanup on the way; mention anything else you noticed in the pull request instead.

6. Never include game data, extracted assets, or material from other sources, such as copies of wiki pages or community spreadsheets. The repository must stay publishable.

7. Keep the package on the Python standard library. A solver that needs another package goes in its own module, which the package imports only when the user chooses that solver, and declares the package as an optional extra in `pyproject.toml`.

The pull request template asks for this evidence, so keep its headings and fill them in.

## AI-assisted contributions

You may use AI tools to write a contribution, as we did for most of this project, provided that you read and stand behind everything you submit.
By opening a pull request you certify that:

- you read every line of the diff and understand why each change is there;
- it fixes a real, reproducible problem or adds something the project lacks;
- it is minimal, scoped to the problem it claims to solve;
- it is not malicious: nothing obfuscated, and nothing that does other than what its description says.

No linter can check this certification, since it concerns the person who opens the pull request.
We close without a detailed review any pull request that reads as unreviewed AI output, such as a sprawling diff, a game mechanic with no evidence, or a change that does not match its own description, and we block contributors who repeat it.

## Writing for this repository

Players read the documentation to decide whether to trust a build, and agents read it to change the code, so padding costs both of them time.

- Every sentence states a fact: a measurement, a rule of the game, a version, a reason.
- State what you measured and what you did not. Mark anything you reasoned but did not test, and never present an inference as a result.
- Say each fact once, in one file: `README.md` for players, `AGENTS.md` for the code, this file for contributions, and docstrings for the code they sit in.
- Use plain words; bold only a term on its first definition or a warning that changes what the reader does.

## Licence

By contributing, you agree to release your contribution under the project's licence, the GNU General Public License, version 3 or later (`LICENSE`).
`CODE_OF_CONDUCT.md` governs participation, and `SECURITY.md` describes how to report a security problem.
