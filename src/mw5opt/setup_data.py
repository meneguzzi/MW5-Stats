"""mw5-data: generate the optimiser's data from your installed copy of MechWarrior 5: Mercenaries.

  mw5-data [--pak PATH] [--data DIR] [--keep-extracted DIR]

It finds the game's pak file (or takes --pak), copies the few thousand data assets the optimiser needs out of
it into a temporary folder (it only reads the pak), decodes them into JSON in the data folder (see datadir:
--data, MW5OPT_DATA, or your user data folder), and removes the temporary folder.
Run it again after a game patch or a new DLC. It reads the Steam and Epic releases (pak version 11, not
encrypted); other releases may not be readable.
"""
import argparse
import glob
import json
import os
import re
import sys
import tempfile
import time

from . import datadir, extract, model, pak

PAK_REL = os.path.join('MW5Mercs', 'Content', 'Paks', 'MW5Mercs-WindowsNoEditor.pak')
GAME_DIR = 'MechWarrior 5 Mercenaries'


def steam_libraries(steam_root):
    """Steam library folders listed in steam_root/steamapps/libraryfolders.vdf, plus steam_root itself."""
    libs = [steam_root]
    vdf = os.path.join(steam_root, 'steamapps', 'libraryfolders.vdf')
    try:
        with open(vdf, encoding='utf-8', errors='replace') as f:
            libs += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
    except OSError:
        pass
    return libs


def candidates():
    """Likely locations of the pak file on this machine, most likely first."""
    home = os.path.expanduser('~')
    steam_roots, others = [], []
    if sys.platform == 'win32':
        for env in ('ProgramFiles(x86)', 'ProgramFiles'):
            if os.environ.get(env):
                steam_roots.append(os.path.join(os.environ[env], 'Steam'))
                others.append(os.path.join(os.environ[env], 'Epic Games', 'MW5Mercs', PAK_REL))
    elif sys.platform == 'darwin':   # CrossOver bottles
        bottles = glob.glob(os.path.join(home, 'Library', 'Application Support', 'CrossOver', 'Bottles', '*'))
        bottles += glob.glob(os.path.join('/Volumes', '*', 'CrossOver', 'Bottles', '*'))   # bottles on other drives
        for bottle in bottles:
            steam_roots.append(os.path.join(bottle, 'drive_c', 'Program Files (x86)', 'Steam'))
    else:                            # Steam with Proton
        steam_roots += [os.path.join(home, '.steam', 'steam'), os.path.join(home, '.local', 'share', 'Steam'),
                        os.path.join(home, '.var', 'app', 'com.valvesoftware.Steam', '.local', 'share', 'Steam')]
    out = []
    for root in steam_roots:
        for lib in steam_libraries(root):
            out.append(os.path.join(lib, 'steamapps', 'common', GAME_DIR, PAK_REL))
    return list(dict.fromkeys(out + others))


def find_pak():
    return next((p for p in candidates() if os.path.isfile(p)), None)


def generate(pak_path, out, keep=None, verbose=True):
    """Extract, decode and summarise the game data from pak_path into the folder out."""
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix='mw5opt-') as tmp:
        work = keep or tmp
        if verbose:
            print(f'reading {pak_path}')
        try:
            n = pak.extract(pak_path, work)
        except AssertionError as e:
            sys.exit(f'cannot read this pak file (unexpected format {e}); only the Steam and Epic releases '
                     f'(pak version 11, not encrypted) are supported')
        if verbose:
            print(f'extracted {n} assets; decoding into {out}')
        errors = extract.decode(work, out, verbose)
    datadir.use(out)
    model.write_summary(verbose)
    st = os.stat(pak_path)
    with open(os.path.join(out, 'source.json'), 'w') as f:
        json.dump({'pak': os.path.abspath(pak_path), 'pak_size': st.st_size,
                   'pak_modified': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)),
                   'generated': time.strftime('%Y-%m-%d %H:%M'), 'decoding_errors': len(errors)}, f, indent=1)
    if verbose:
        print(f'done in {time.time() - t0:.0f} s' + (f'; could not decode {len(errors)} assets' if errors else ''))
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(prog='mw5-data', description=__doc__.split('\n')[0],
                                 epilog='The pak is usually at <game folder>/' + PAK_REL.replace(os.sep, '/'))
    ap.add_argument('--pak', help='path to MW5Mercs-WindowsNoEditor.pak (found automatically for common installs)')
    ap.add_argument('--data', help=f'data folder to write (default: $MW5OPT_DATA or {datadir.default()})')
    ap.add_argument('--keep-extracted', metavar='DIR', help='extract the assets into DIR and keep them')
    ap.add_argument('--list-candidates', action='store_true', help='print where mw5-data looks for the pak, and exit')
    a = ap.parse_args(argv)
    if a.list_candidates:
        print('\n'.join(candidates()))
        return
    pak_path = a.pak or find_pak()
    if not pak_path:
        sys.exit('could not find MW5Mercs-WindowsNoEditor.pak; pass it with --pak '
                 '(mw5-data --list-candidates shows where it was looked for)')
    if not os.path.isfile(pak_path):
        sys.exit(f'{pak_path} is not a file')
    out = os.path.abspath(a.data or os.environ.get('MW5OPT_DATA') or datadir.default())
    generate(pak_path, out, a.keep_extracted)


if __name__ == '__main__':
    main()
