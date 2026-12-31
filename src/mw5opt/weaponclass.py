"""Classes of weapons, such as LRMs or pulse lasers, for --exclude and --list classes.

A class is a set of the game's weapon tags (`Weapon.Energy.Laser.Pulse`), and it covers every weapon whose tag
falls under one of them. The classes in TECH go by tech base instead, which the tags do not tell. A weapon can
belong to several classes: a Medium Pulse Laser is a `pulse`, a `laser` and an `energy` weapon.
"""
from .traits import covers

_MISSILES = ('Weapon.Missile', 'Weapon.ArtemisMissile')   # Artemis launchers have a tag tree of their own
_LASER = 'Weapon.Energy.Laser'
_AC = 'Weapon.Ballistic.AutoCannon'

# class name -> (weapon tags, description)
CLASSES = {
    'energy': (('Weapon.Energy',), 'every energy weapon'),
    'ballistic': (('Weapon.Ballistic',), 'every ballistic weapon'),
    'missile': (_MISSILES, 'every missile weapon'),
    'laser': ((_LASER,), 'every laser, of the kinds below'),
    'standard-laser': ((_LASER + '.Standard',), 'standard lasers'),
    'er-laser': ((_LASER + '.ER',), 'extended-range lasers'),
    'pulse': ((_LASER + '.Pulse',), 'pulse lasers, X-pulse included'),
    'x-pulse': (tuple(f'{_LASER}.Pulse.{s}.XPulse' for s in ('Small', 'Medium', 'Large')), 'X-pulse lasers'),
    'heavy-laser': ((_LASER + '.Heavy',), 'Clan heavy lasers'),
    'chemical-laser': ((_LASER + '.Chemical',), 'chemical lasers'),
    'binary-laser': ((_LASER + '.Binary',), 'binary (Blazer) lasers'),
    'ppc': (('Weapon.Energy.ParticleCannon',), 'PPCs, ER and PPC-X included'),
    'flamer': (('Weapon.Energy.Flamer',), 'flamers'),
    'tag': (('Weapon.Energy.TAG',), 'TAG designators'),
    'autocannon': ((_AC,), 'every autocannon: standard, Ultra and LB-X'),
    'ac': ((_AC + '.Standard',), 'standard and light autocannons'),
    'uac': ((_AC + '.Ultra',), 'Ultra autocannons'),
    'lbx': ((_AC + '.LBX',), 'LB-X autocannons'),
    'gauss': (('Weapon.Ballistic.GaussRifle',), 'Gauss rifles'),
    'rifle': (('Weapon.Ballistic.Rifle',), 'light, medium and heavy rifles'),
    'machine-gun': (('Weapon.Ballistic.MG',), 'machine guns'),
    'lrm': (tuple(m + '.LRM' for m in _MISSILES), 'LRMs, Artemis included'),
    'srm': (tuple(m + '.SRM' for m in _MISSILES), 'SRMs, Artemis and Streak included'),
    'streak': (('Weapon.Missile.SRM.Streak',), 'Streak SRMs'),
    'artemis': (('Weapon.ArtemisMissile',), 'Artemis LRMs and SRMs'),
    'mrm': (('Weapon.Missile.MRM',), 'MRMs'),
    'atm': (('Weapon.Missile.ATM',), 'Clan ATMs'),
    'narc': (('Weapon.Missile.NARC',), 'Narc beacons'),
}

# class name -> (tech base, description)
TECH = {
    'arena': ('Arena', 'Solaris arena weapons: rapid-fire autocannons and the PPC-X'),
    'retro': ('Retro', 'primitive weapons: rifles and chemical lasers'),
}


def _norm(name):
    return ''.join(c for c in name.lower() if c.isalnum())


_LOOKUP = {_norm(c): c for c in (*CLASSES, *TECH)}
_LOOKUP.update({'pulselaser': 'pulse', 'xpulselaser': 'x-pulse', 'mg': 'machine-gun', 'gaussrifle': 'gauss',
                'lbxac': 'lbx', 'ultraac': 'uac', 'chemical': 'chemical-laser', 'binary': 'binary-laser',
                'streaksrm': 'streak'})


def members(cls, weapons):
    """The names of the weapons in class cls."""
    if cls in TECH:
        return {w['name'] for w in weapons if w['techbase'] == TECH[cls][0]}
    return {w['name'] for w in weapons if covers(CLASSES[cls][0], w['tag'])}


def resolve(arg, weapons):
    """'--exclude' value -> (names of the weapons to leave out, label of each item). An item is a weapon name
    or a class name; an exact weapon name comes first (`Flamer` is one weapon, `flamer` the class), and case,
    hyphens and underscores do not matter otherwise. Raises ValueError for an item that is neither."""
    names = {w['name'] for w in weapons}
    loose = {_norm(n): n for n in names}
    out, labels, unknown = set(), [], []
    for item in dict.fromkeys(x.strip() for x in arg.split(',') if x.strip()):
        cls = _LOOKUP.get(_norm(item)) or _LOOKUP.get(_norm(item).removesuffix('s'))
        if item in names:
            out.add(item); labels.append(item)
        elif cls:
            found = members(cls, weapons)
            out |= found; labels.append(f'{cls} ({len(found)} weapons)')
        elif _norm(item) in loose:
            out.add(loose[_norm(item)]); labels.append(loose[_norm(item)])
        else:
            unknown.append(item)
    if unknown:
        raise ValueError(f"neither a weapon nor a class of weapons: {', '.join(unknown)}; the classes are "
                         f"{', '.join((*CLASSES, *TECH))} (mw5-optimize --list classes, or --list weapons for the names)")
    return out, labels


def table(weapons, filt=''):
    """The lines of --list classes: each class with its description and the weapons it covers."""
    lines = []
    for c, (_, text) in (CLASSES | TECH).items():
        found = sorted(members(c, weapons))
        line = f'{c:15} {len(found):3}  {text}\n{"":21}' + ', '.join(found)
        if filt.upper() in line.upper():
            lines.append(line)
    return lines
