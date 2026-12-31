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


def source():
    """The record mw5-data wrote about the pak it read (source.json), or None when there is none."""
    import json
    p = os.path.join(get(), 'source.json')
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def staleness(src=None):
    """A warning when the data may not match the installed game, else None. The data is stale when the
    pak that mw5-data read has a different size or date now; when that pak is not reachable (e.g. an
    unmounted drive), or the data has no source.json, we cannot tell, and say so only in the second case."""
    import time
    src = source() if src is None else src
    if not src:
        return ('this data folder records no game version (no source.json); run mw5-data again to record it '
                'and check that the data matches your game')
    try:
        st = os.stat(src['pak'])
    except (OSError, KeyError, TypeError):
        return None
    now = time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))
    changes = []
    if now != src.get('pak_modified'):
        changes.append(f"pak dated {src.get('pak_modified')} then, {now} now")
    if st.st_size != src.get('pak_size'):
        changes.append(f"pak size {src.get('pak_size')} bytes then, {st.st_size} now")
    if changes:
        return f"the game has changed since this data was generated ({'; '.join(changes)}); run mw5-data again to update it"
    return None
