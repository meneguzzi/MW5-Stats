"""Mech upgrades (the game's "mech traits"): data, mnemonics, effects, and the upgrades relevant to a build.

Each upgrade costs 1 or 2 of the mech's upgrade slots (`traitslots`, 5-10 per variant). The modelled
effects are:
  * weapon quirks (damage, cooldown, heat, laser duration, range) on the weapons whose type tag falls under
    the upgrade's supported tags; they add to the weapon's own tier quirks of the same kind;
  * heat capacity and cooling percentages, applied to the mech's total (base plus heat sinks);
  * Reduced Heat Spikes, modelled as a heat quirk on every weapon;
  * armor and structure percentages, applied to the mounted armor and structure points.
Movement, jump-jet, sensor, lock and missile-spread upgrades can be listed (they take slots) but have no
effect in the model. Each upgrade is taken at most once; level I and II of one family can be combined
(EXCLUSIVE_LEVELS = False, confirmed by the user).
The stacking rules above are assumptions: the game data does not say whether percentages add or compound.
"""
import collections, json, os, re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCLUSIVE_LEVELS = False  # a mech can carry level I and level II of the same upgrade (confirmed by the user)

# family (asset stem without _Trait<n>) -> mnemonic stem
FAMILY = {
    'IncreasedWeaponDamage': 'dmg', 'IncreasedEnergyDamage': 'dmg-e', 'IncreasedBallisticDamage': 'dmg-b',
    'IncreasedMissileDamage': 'dmg-m',
    'ReducedWeaponCooldown': 'cd', 'ReducedEnergyCooldown': 'cd-e', 'ReducedBallisticCooldown': 'cd-b',
    'ReducedMissileCooldown': 'cd-m',
    'ReducedWeaponHeat': 'heat', 'ReducedEnergyHeat': 'heat-e', 'ReducedBallisticHeat': 'heat-b',
    'ReducedMissileHeat': 'heat-m', 'ReducedHeatGeneration': 'spikes', 'ReducedLaserDuration': 'burn',
    'IncreasedHeatCapacity': 'cap', 'IncreasedHeatCooling': 'cool',
    'IncreasedArmor': 'armor', 'IncreasedStructure': 'struct',
    'IncreasedWeaponRangeAndSpeed': 'range', 'IncreasedEnergyRangeAndSpeed': 'range-e',
    'IncreasedBallisticRangeAndSpeed': 'range-b', 'IncreasedMissileRangeAndSpeed': 'range-m',
    'ReducedMissileSpread': 'spread', 'IncreasedAccelerationDeceleration': 'accel', 'IncreasedTopSpeed': 'speed',
    'IncreasedTurnSpeed': 'turn', 'IncreasedTorsoTwistRate': 'twist', 'IncreasedJJAccelXYZ': 'jj-thrust',
    'IncreasedJJFuelBurnTime': 'jj-burn', 'IncreasedJJFuelRegenTime': 'jj-regen',
    'IncreasedSensorRange': 'sensor', 'IncreasedLockRetentionAndLoseLockTime': 'lock',
}
# weapon quirk class -> model.with_quirks fields
QUIRK = {'DamagePercentage_Quirk_C': ('dmg',), 'CooldownPercentage_Quirk_C': ('cd',),
         'HeatGeneratedPercentage_Quirk_C': ('heat',), 'DurationPercentage_Quirk_C': ('dur',),
         'RangeAndSpeedPercentage_Quirk_C': ('range', 'speed'), 'SpreadRadiusPercentage_Quirk_C': ('spread',)}
# mech-level properties -> effect names
MECH = {'Heat Capacity Percent': 'cap', 'Heat Cooling Percent': 'cool',
        'Increased Armor Percent': 'armor', 'Increased Structure Percent': 'struct'}
WEAPON_EFFECTS = ('dmg', 'cd', 'heat', 'dur')   # the weapon quirks the damage/heat model uses
MECH_EFFECTS = ('cap', 'cool', 'armor', 'struct')
HP_EFFECTS = ('armor', 'struct')
Trait = collections.namedtuple('Trait', 'key mnemonic name family level slots quirks mech other')
# quirks: tuple of (fields, value, tags); mech: {effect: value}; other: text of the unmodelled effects


def covers(tags, weapon_tag):
    return any(weapon_tag == t or weapon_tag.startswith(t + '.') for t in tags)


def load():
    """All mech upgrades, keyed by mnemonic, in display order."""
    with open(os.path.join(HERE, 'gamedata', 'traits.json')) as f:
        assets = json.load(f)
    defaults = {}   # class name -> class default properties (values an instance omits)
    for objs in assets.values():
        for k, e in objs.items():
            if k.startswith('Default__'):
                defaults[e['_class']] = {p: v for p, v in e.items() if p != '_class'}
    out = []
    for path, objs in assets.items():
        da = next((e for e in objs.values() if e.get('_class') == 'MWMechTraitDataAsset'), None)
        if not da or not da.get('MechTrait'):
            continue   # class assets, and the targeting computers (unit-card traits, not upgrades)
        stem = path.split('/')[-1]
        m = re.match(r'(.*)_Trait(\d*)$', stem)
        family, level = m.group(1), int(m.group(2) or 1)
        impl = objs[da['MechTrait']]
        props = dict(defaults.get(impl['_class'], {})); props.update(impl)
        quirks, mech, other = [], {}, []
        if 'QuirkInfo' in props:
            qi = props['QuirkInfo']
            quirks.append((QUIRK.get(qi['Quirk'], (qi['Quirk'],)), qi['Value'], tuple(props['SupportedWeapons'])))
        for p, v in props.items():
            if p in MECH:
                mech[MECH[p]] = v
            elif p == 'Heat Reduction Percent':
                quirks.append((('heat',), -v, ('Weapon',)))
            elif p.endswith('Percent'):
                other.append(f'{p.replace(" Percent", "").lower()} {v:+.1%}'.replace('.0%', '%'))
        out.append(Trait(stem, FAMILY.get(family, family.lower()), da.get('MechTraitName', stem), family, level,
                         da.get('SlotSize', 1), tuple(quirks), mech, ', '.join(other)))
    levels = collections.Counter(t.family for t in out)
    out = [t._replace(mnemonic=t.mnemonic + (str(t.level) if levels[t.family] > 1 else '')) for t in out]
    order = list(FAMILY.values())
    out.sort(key=lambda t: (order.index(t.mnemonic.rstrip('12')) if t.mnemonic.rstrip('12') in order else 99, t.level))
    return {t.mnemonic: t for t in out}


GROUP_NAME = {('Weapon',): 'all weapons', ('Weapon.Energy',): 'energy', ('Weapon.Ballistic',): 'ballistic',
              ('Weapon.ArtemisMissile', 'Weapon.Missile'): 'missile', ('Weapon.Energy.Laser',): 'lasers'}


def describe(t):
    parts = []
    for fields, v, tags in t.quirks:
        who = GROUP_NAME.get(tuple(sorted(tags)), 'all weapons' if 'Weapon.Energy' in tags and len(tags) > 3
                             else '/'.join(x.split('.')[-1] for x in tags))
        note = '' if fields[0] in WEAPON_EFFECTS else ', for --min-range only' if fields[0] == 'range' \
            else ', not modelled'
        parts.append(f"{v:+.1%} {'+'.join(fields)} ({who}{note})".replace('.0%', '%'))
    parts += [f'{v:+.1%} {k}'.replace('.0%', '%') for k, v in t.mech.items()]
    if t.other:
        parts.append(t.other + ' (not modelled)')
    return '; '.join(parts)


def help_table(T):
    return 'upgrades (mnemonic, slots, name: effect):\n' + '\n'.join(
        f'  {t.mnemonic:10} {t.slots}  {t.name}: {describe(t)}' for t in T.values())


def parse(arg, T):
    """'--traits' value -> (fixed upgrades, auto). Bare '--traits' or 'auto' lets the optimiser choose;
    a comma list fixes those upgrades; a list ending in ',auto' fixes them and lets it fill the rest."""
    names = [x.strip() for x in arg.split(',') if x.strip()]
    auto = 'auto' in names
    names = [n for n in names if n != 'auto']
    unknown = [n for n in names if n not in T]
    if unknown:
        raise ValueError(f'unknown upgrade(s) {unknown}; see --help for the mnemonics')
    fixed = [T[n] for n in names]
    fam = collections.Counter(t.family for t in fixed)
    if EXCLUSIVE_LEVELS and any(n > 1 for n in fam.values()):
        raise ValueError(f'one level per upgrade: {[f for f, n in fam.items() if n > 1]}')
    return tuple(fixed), auto


class Effects:
    """The summed effects of a set of upgrades."""

    def __init__(self, traits):
        self.traits = tuple(sorted(traits, key=lambda t: t.mnemonic))
        self.slots = sum(t.slots for t in self.traits)
        self.mech = collections.Counter()
        for t in self.traits:
            self.mech.update(t.mech)
        self._cache = {}

    def weapon_quirks(self, tag):
        q = self._cache.get(tag)
        if q is None:
            q = collections.Counter()
            for t in self.traits:
                for fields, v, tags in t.quirks:
                    if covers(tags, tag):
                        for f in fields:
                            q[f] += v
            self._cache[tag] = q
        return q

    def key(self):
        return tuple(t.mnemonic for t in self.traits)

    def __str__(self):
        return ', '.join(f'{t.mnemonic} ({t.name})' for t in self.traits) or 'none'


def relevant(T, fixed, tags, use_hp):
    """The upgrades, other than the fixed ones, that change the modelled stats of a weapon fit whose
    weapons have type `tags`: weapon damage, cooldown, heat or duration, heat capacity, cooling, and
    armor and structure when the goal counts protection."""
    groups = weapon_groups(T, tags)
    taken = {t.family if EXCLUSIVE_LEVELS else t.key for t in fixed}
    useful = ('cap', 'cool') + (HP_EFFECTS if use_hp else ())
    out = []
    for t in T.values():
        if (t.family if EXCLUSIVE_LEVELS else t.key) in taken:
            continue
        vec = effect_vector(t, groups)
        if any(vec.get((e,), 0) for e in useful) or any(v for k, v in vec.items() if len(k) == 2):
            out.append(t)
    return out


def count_sets(items, budget):
    """How many subsets of items fit in budget slots."""
    c = [1] + [0] * budget
    for t in items:
        for s in range(budget, t.slots - 1, -1):
            c[s] += c[s - t.slots]
    return sum(c)


def weapon_groups(T, tags):
    """One representative tag per group of weapons that every upgrade treats alike (e.g. lasers, other
    energy weapons, ballistics, missiles)."""
    tagsets = sorted({ts for t in T.values() for _, _, ts in t.quirks})
    reps = {}
    for g in sorted(set(tags)):
        reps.setdefault(tuple(ts for ts in tagsets if covers(ts, g)), g)
    return sorted(reps.values())


def effect_vector(t, groups):
    """Effect of one upgrade on each weapon group (by type tag) and on the mech."""
    vec = collections.Counter()
    for fields, v, tags in t.quirks:
        for f in fields:
            if f in WEAPON_EFFECTS:
                for g in groups:
                    if covers(tags, g):
                        vec[(f, g)] += v
    for k, v in t.mech.items():
        vec[(k,)] += v
    return vec


if __name__ == '__main__':
    print(help_table(load()))
