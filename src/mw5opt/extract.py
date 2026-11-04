"""Decode extracted MW5 assets into combined JSON files in the data folder.

  python -m mw5opt.extract EXTRACT_ROOT OUTDIR
EXTRACT_ROOT is the folder pak.extract wrote into (it contains MW5Mercs/Content). `mw5-data` (setup_data.py)
runs both steps. EXTRACT selects the pak entries to extract; GROUPS sorts the extracted assets into
<group>.json. Keep the two in step: a new group needs its files in EXTRACT as well.
"""
import sys, os, re, json, struct, io
from .uasset import load


def load_string_table(path):
    """UStringTable: no tagged properties, then namespace + (key, source) pairs."""
    b = io.BytesIO(open(path[:-7] + '.uexp', 'rb').read())

    def fstr():
        n, = struct.unpack('<i', b.read(4))
        if n == 0: return ''
        raw = b.read(n) if n > 0 else b.read(-n * 2)
        return (raw.decode('utf-8', 'replace') if n > 0 else raw.decode('utf-16-le')).rstrip('\0')
    b.read(8 + 4)  # 'None' property terminator, object-guid flag
    fstr()  # namespace
    n, = struct.unpack('<i', b.read(4))
    return dict((fstr(), fstr()) for _ in range(n))

# Pak entries to extract (paths as pak.py lists them). Capitalisation varies in the pak
# (MissileWeaponstats, MediumChemicalLaser_Slottype), hence the case-insensitive parts.
EXTRACT = (r'(_MDA|_Loadout|_AmmoEquipment|_HPS|(?i:slottype[^/]*)|(?i:[A-Za-z0-9_]*weaponstats)'
           r'|Objects/Weapons/[^/]+/[^/]+|Objects/Mechs/_common/Config/(MechStats|MechHealthStats)'
           r'|Objects/Mechs/_common/(Equipment/)?[A-Za-z]*(Armor|Structure)'
           r'|Objects/Mechs/_common/Mech_StringTable|Objects/Mechs/_common/MechTraits/.*)\.(uasset|uexp)$')

GROUPS = {
    'tables': re.compile(r'(MechStats|MechHealthStats|WeaponStats)\.uasset$', re.I),
    'ammo': re.compile(r'_AmmoEquipment\.uasset$'),
    'mechs': re.compile(r'_MDA\.uasset$'),
    'loadouts': re.compile(r'_Loadout\.uasset$'),
    'weapons': re.compile(r'Objects/Weapons/(?!_common)[^/]+/[^/]+\.uasset$'),
    'hardpoints': re.compile(r'_HPS\.uasset$'),
    'slottypes': re.compile(r'slottype[^/]*\.uasset$', re.I),
    'armor': re.compile(r'Objects/Mechs/_common/(Equipment/)?[A-Za-z]*(Armor|Structure)\.uasset$'),
    'strings': re.compile(r'Objects/Mechs/_common/Mech_StringTable\.uasset$'),
    'traits': re.compile(r'Objects/Mechs/_common/MechTraits/.*\.uasset$'),  # mech upgrades and their classes
}


def decode(extract_root, out, verbose=True):
    """Decode the assets under extract_root into out/*.json; returns the (file, error) pairs."""
    root = os.path.join(extract_root, 'MW5Mercs', 'Content')
    os.makedirs(out, exist_ok=True)
    res = {g: {} for g in GROUPS}
    errors = []
    for d, _, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f); rel = os.path.relpath(p, root).replace(os.sep, '/')
            for g, rx in GROUPS.items():
                if rx.search(rel):
                    try:
                        obj = load_string_table(p) if g == 'strings' else load(p)
                        if g == 'weapons' and not any(
                                str(e.get('_class', '')).endswith('WeaponDataAsset') for e in obj.values()):
                            break  # meshes, materials, projectiles living in weapon folders
                        res[g][rel[:-7]] = obj
                    except Exception as e:
                        errors.append((rel, repr(e)))
                    break
    for g, v in res.items():
        if g == 'tables':
            for rel, exports in v.items():
                with open(os.path.join(out, os.path.basename(rel) + '.json'), 'w') as fh:
                    json.dump(exports, fh, indent=1, sort_keys=True, default=str)
        else:
            with open(os.path.join(out, g + '.json'), 'w') as fh:
                json.dump(v, fh, indent=1, sort_keys=True, default=str)
        if verbose:
            print(f'  {g}: {len(v)}')
    if verbose and errors:
        print('decoding errors', len(errors)); [print(' ', *e) for e in errors[:20]]
    return errors


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    decode(sys.argv[1], sys.argv[2])
