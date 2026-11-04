"""Made-up mechs and weapons in the record format of mw5opt.model, so the tests need no game data."""
from mw5opt import model
from mw5opt.model import LOCS


def laser(name, size, tons, dmg, heat, cooldown, duration, rng=500, tag='Weapon.Energy.Laser.Test'):
    w = {'name': name, 'kind': 'Trace', 'type': 'Energy', 'size': size, 'tier': 1, 'tag': tag, 'tons': tons,
         'cbill': 0, 'techbase': 'InnerSphere', 'source': 'Test', 'display': name, 'quirks': '',
         'ammoperton': 0, 'heatdmg': 0, 'ammopershot': 0,
         '_raw': {'cooldown': cooldown, 'maxrange': rng, 'optrange': rng / 2, 'duration': duration,
                  'dmg': dmg, 'heat': heat}, '_q': {}}
    return model.apply_quirks(w, {})


def cannon(name, size, tons, dmg, heat, cooldown, ammoperton, rng=600, tag='Weapon.Ballistic.AutoCannon.Test'):
    w = {'name': name, 'kind': 'Projectile', 'type': 'Ballistic', 'size': size, 'tier': 1, 'tag': tag,
         'tons': tons, 'cbill': 0, 'techbase': 'InnerSphere', 'source': 'Test', 'display': name, 'quirks': '',
         'ammoperton': ammoperton, 'times': 1, 'proj': 1, 'delay': 0, 'jam': 0, 'ammopershot': 1,
         '_raw': {'cooldown': cooldown, 'maxrange': rng, 'optrange': rng / 2, 'dmg': dmg, 'heat': heat,
                  'speed': 1000}, '_q': {}}
    return model.apply_quirks(w, {})


WEAPONS = [
    laser('BigLaser', 'L', 5, 9, 7, 3.0, 1.0),          # high alpha, hot
    laser('SmallLaser', 'S', 0.5, 3, 1.5, 2.0, 0.5),    # cool, light
    laser('MidLaser', 'M', 1, 5, 4, 3.0, 1.0),
    cannon('Cannon', 'L', 10, 10, 1, 2.0, 20),          # cool but heavy, needs ammunition
]


def mech(hardpoints, tons=50, basetons=20, heatcap=30, cooling=1.0, slots_by_loc=None, enginehs=2,
         traitslots=6, heatsink='Single'):
    sl = slots_by_loc or {'Head': 1, 'CenterTorso': 1, 'LeftTorso': 6, 'RightTorso': 6, 'LeftArm': 4,
                          'RightArm': 4, 'LeftLeg': 1, 'RightLeg': 1}
    return {'key': 'TST-1', 'chassis': 'Tester', 'variant': 'TST-1', 'name': 'TESTER TST-1', 'source': 'Test',
            'techbase': 'InnerSphere', 'tons': tons, 'basetons': basetons, 'heatcap': heatcap, 'cooling': cooling,
            'armor': 'StandardArmor', 'armorperton': 32.0, 'heatsink': heatsink,
            'maxarmor': {l: 20 for l in LOCS}, 'structurepts': {l: 10 for l in LOCS},
            'slots': sum(sl.values()), 'slotsbyloc': {l: sl.get(l, 0) for l in LOCS}, 'enginehs': enginehs,
            'traitslots': traitslots, 'hardpoints': hardpoints, 'hero': False}
