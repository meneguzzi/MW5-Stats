"""Where the decoded game data lives.

`mw5-data` generates the data from the player's own copy of the game, and we never ship it. Its folder is,
in order of precedence:
  1. the folder set with `use()` (the --data option of the commands);
  2. the MW5OPT_DATA environment variable;
  3. the user data folder: %LOCALAPPDATA%\\mw5opt on Windows, ~/Library/Application Support/mw5opt on
     macOS, $XDG_DATA_HOME/mw5opt (default ~/.local/share/mw5opt) elsewhere.
"""
import os
import sys

_override = None


def default():
    if sys.platform == 'win32':
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~\\AppData\\Local')
    elif sys.platform == 'darwin':
        base = os.path.expanduser('~/Library/Application Support')
    else:
        base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    return os.path.join(base, 'mw5opt')


def use(path):
    """Use `path` as the data folder for the rest of this process (None restores the default)."""
    global _override
    _override = os.path.abspath(path) if path else None


def get():
    return _override or os.environ.get('MW5OPT_DATA') or default()


def path(name):
    """Full path of one data file; raises FileNotFoundError, saying how to generate the data, when it is missing."""
    p = os.path.join(get(), name)
    if not os.path.exists(p):
        raise FileNotFoundError(
            f'{p} not found. Generate the game data first with `mw5-data` (it reads your installed copy of '
            f'MechWarrior 5: Mercenaries), or point --data / MW5OPT_DATA to an existing data folder.')
    return p
