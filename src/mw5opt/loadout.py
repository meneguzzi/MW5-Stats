"""Per-weapon metrics, the heat model and hardpoint fitting, which the optimiser and its goals share.

The numbers follow the Mech Builder sheet: damage and heat per trigger pull, cycle time (cooldown plus
firing duration), DPS and HPS as in WeaponStatsSummary, and the sheet's heat model:
fire until heat reaches capacity - 3, then cool down completely.
"""
import math
from collections import namedtuple

SIZES = ['XS', 'S', 'M', 'L', 'XL']
WEAPON_TYPES = ('Energy', 'Ballistic', 'Missile', 'Omni')

# A partial or complete weapon fit: totals over its weapons, plus (type, size, weapon) per hardpoint.
Build = namedtuple('Build', 'dps hps alpha aheat names')
EMPTY = Build(0.0, 0.0, 0.0, 0.0, ())


def weapon_metrics(w, ammo_minutes):
    """Damage/heat per pull, cycle time and ammunition (rounded up to half tons) for one model.weapons() row."""
    if w['kind'] == 'Projectile':
        # damage is per pellet, heat per firing: an LB-X or PPC-X shot of many pellets makes its heat once
        # (Sarna: LB 10-X 13 damage and 1.3 heat, PPC-X 24 damage and 7 heat, at tier 1)
        cyc = w['cooldown'] + (w['times'] - 1) * w['delay']; dmg = w['proj'] * w['dmg']; heat = w['times'] * w['heat']
    elif w['kind'] == 'Missile':
        per = w['missiles'] / w['volleys']
        cyc = w['cooldown'] + (per - 1) * w['interval'] + (w['volleys'] - 1) * w['delay']
        dmg = w['missiles'] * w['dmg']; heat = w['missiles'] * w['heat']
    else:
        cyc = w['cooldown'] + w['duration']
        dps = w['dmg'] if w['duration'] == 0 else w['dmg'] / cyc
        hps = w['heat'] if w['duration'] == 0 else w['heat'] / cyc
        dmg, heat = dps * cyc, hps * cyc
    ammo = 0.0
    if w['ammoperton'] and w['ammopershot']:
        ammo = ammo_minutes * w['ammopershot'] * (60 / cyc) / w['ammoperton']
        ammo = math.ceil(ammo * 2 - 1e-9) / 2
    return {'name': w['name'], 'type': w['type'], 'size': w['size'], 'tons': w['tons'], 'ammo': ammo,
            'aslots': math.ceil(ammo - 1e-9) if ammo else 0, 'dmg': dmg, 'heat': heat, 'cyc': cyc,
            'dps': dmg / cyc, 'hps': heat / cyc, 'techbase': w['techbase'], 'maxrange': w['maxrange']}


def fits(weapon, slot_type, slot_size):
    """A weapon fits a hardpoint of its own type, or an Omni hardpoint, of the same size or larger."""
    return (weapon['type'] == slot_type or slot_type == 'Omni') and \
        SIZES.index(weapon['size']) <= SIZES.index(slot_size)


def hardpoint_slots(mech):
    """One (type, size) entry per weapon hardpoint of the mech."""
    out = []
    for k, n in mech['hardpoints'].items():
        if '-' in k:
            t, s = k.split('-')
            if t in WEAPON_TYPES:
                out += [(t, s)] * n
    return out


def free_tonnage(mech, armor_frac):
    return mech['tons'] - mech['basetons'] - armor_frac * sum(mech['maxarmor'].values()) / mech['armorperton']


def add_weapon(b, slot_type, slot_size, w):
    return Build(b.dps + w['dps'], b.hps + w['hps'], b.alpha + w['dmg'], b.aheat + w['heat'],
                 tuple(sorted(b.names + ((slot_type, slot_size, w['name']),))))


def time_to_overheat(hps, cool, cap):
    """Seconds of all-out fire before overheating (MechBuilder S9); inf when heat-neutral."""
    return math.inf if hps <= cool else (cap - 3) / (hps - cool)


def sustained_dps(dps, hps, cool, cap):
    """MechBuilder 'Sustained DPS': all-out DPS x d/(d+c), d = time to overheat, c = cap/cool to cool down."""
    d = time_to_overheat(hps, cool, cap)
    if math.isinf(d):
        return dps
    return dps * d / (d + cap / cool) if d > 0 else 0.0


def alpha_fireable(aheat, cap):
    """One volley of every weapon must stay below heat capacity."""
    return aheat < cap
