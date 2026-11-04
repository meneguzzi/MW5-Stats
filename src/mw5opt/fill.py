"""Secondary use of a build's spare tonnage and slots, after a solver has fixed its weapons and upgrades.

Every goal with `fill = True` (the default; the +hp goals turn it off, since protection is one of their
objectives) has its chosen builds completed here, whichever solver found them.
The primary objective never changes: weapons and upgrades stay as they are, and heat sinks only change
among mixes that keep the goal's score (e.g. the alpha volley stays below heat capacity).
The steps run in the order --fill gives (default heatsinks,ammo,armor), each using what the previous
steps left:
  * heatsinks  the heat-sink mix with the highest sustained DPS (MechBuilder's formula), fewest tons and
               slots on ties; it starts from the build's own mix, and may swap it for any mix that fits
               the tonnage and slots then available;
  * ammo       extra half tons of ammunition, each to the ammunition-using weapon with the fewest minutes
               of continuous fire; a weapon's extra ammunition takes ceil(extra tons) slots;
  * armor      armor up to the maximum (armor points need no slots).
fill skips any step that --fill leaves out, so that step's tonnage stays unused.
"""
import math

from .goals import Env
from .loadout import sustained_dps

STEPS = ('heatsinks', 'ammo', 'armor')


def parse(arg):
    """'--fill' value -> tuple of steps ('none' -> ())."""
    if arg.strip() == 'none':
        return ()
    steps = tuple(x.strip() for x in arg.split(',') if x.strip())
    bad = [x for x in steps if x not in STEPS]
    if bad or len(set(steps)) != len(steps):
        raise ValueError(f'--fill takes a comma list of {", ".join(STEPS)} (each once) or none; got {arg}')
    return steps


def ammo_weapons(opt, r):
    """{weapon name: (count, metrics, model record)} for the build's ammunition-using weapons."""
    out = {}
    for _, _, n in r.build.names:
        w = opt.by_name[n]
        if w['ammoperton'] and w['ammopershot']:
            c, met, _ = out.get(n, (0, opt.metrics(w, r.traits), w))
            out[n] = (c + 1, met, w)
    return out


def minutes(count, met, w, tons):
    """Minutes of continuous fire that `tons` of ammunition give `count` weapons."""
    return tons * w['ammoperton'] / (count * w['ammopershot'] * 60 / met['cyc'])


def complete(opt, r, steps):
    """r after `steps` spend its spare tonnage and slots (see the module docstring)."""
    mech, fx, goal = opt.mech, r.traits, opt.goal
    kcool, kcap = 1 + fx.mech['cool'], 1 + fx.mech['cap']
    top = sum(mech['maxarmor'].values())
    armor_base = opt.armor_frac * top
    hs = next(o for o in opt.hs_opts if tuple(o[0]) == tuple(r.hs_counts))
    extra = {}                                  # weapon name -> extra ammunition tons
    extra_slots = lambda: sum(math.ceil(t - 1e-9) for t in extra.values())
    armor_tons = 0.0

    def spare():
        return opt.free - r.tons - sum(extra.values()) - hs[3] - armor_tons

    def spare_slots():
        return opt.max_slots - r.ammo_slots - extra_slots() - hs[4]

    for step in steps:
        if step == 'heatsinks':
            tons_av, slots_av = spare() + hs[3], spare_slots() + hs[4]
            best = None
            for o in opt.hs_opts:
                cnt, co, ca, tn, ss, pl = o
                if tn > tons_av + 1e-9 or ss > slots_av:
                    continue
                env = Env((mech['cooling'] + co) * kcool, (mech['heatcap'] + ca) * kcap, None)
                if goal.score(r.build, env) != r.scores:     # must keep the primary objective
                    continue
                key = (sustained_dps(r.build.dps, r.build.hps, env.cool, env.cap), -tn, -ss)
                if best is None or key > best[0]:
                    best = (key, o)
            if best:
                hs = best[1]
        elif step == 'ammo':
            weapons = ammo_weapons(opt, r)
            while weapons and spare() >= 0.5 - 1e-9:
                def mins(n):
                    c, met, w = weapons[n]
                    return minutes(c, met, w, c * met['ammo'] + extra.get(n, 0))
                for n in sorted(weapons, key=mins):
                    t = extra.get(n, 0)
                    if math.ceil(t + 0.5 - 1e-9) - math.ceil(t - 1e-9) <= spare_slots():
                        extra[n] = t + 0.5
                        break
                else:
                    break                               # no slot for any more ammunition
        elif step == 'armor':
            armor_tons = max(0.0, min(spare(), (top - armor_base) / mech['armorperton']))
    cnt, co, ca, tn, ss, pl = hs
    armor = min(top, armor_base + armor_tons * mech['armorperton'])
    hp = armor * (1 + fx.mech['armor']) + sum(mech['structurepts'].values()) * (1 + fx.mech['struct'])
    return r._replace(hs_counts=cnt, cool=(mech['cooling'] + co) * kcool, cap=(mech['heatcap'] + ca) * kcap,
                      tons=r.tons + sum(extra.values()), ammo_slots=r.ammo_slots + extra_slots(),
                      hs_tons=tn, hs_slots=ss, placement=pl, armor=armor, hp=hp, ammo_extra=extra,
                      armor_tons=armor_tons)
