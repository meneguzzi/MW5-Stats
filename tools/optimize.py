"""Find the best weapon loadout for one mech, using the Mech Builder's own damage/heat model.

  python3 -I tools/optimize.py MECH [--goal alpha|dps] [--tech IS|Clan|all] [--armor 1.0]
                               [--ammo-minutes 3] [--top 5] [--no-slots]
                               [--min-range METRES] [--exclude NAME,NAME]

MECH is a variant key (MAD-4A) or a MechStatsSummary name (MARAUDER II MAD-4A).

Model (same as MechBuilder unless noted):
  * a weapon fits a hardpoint of its type (or Omni) of the same size or larger;
  * per-weapon damage/shot, cycle time, DPS, HPS come from model.weapons() (= WeaponStatsSummary);
  * ammo: enough for --ammo-minutes of continuous fire (Builder uses 3), rounded up to half tons
    per weapon (the Builder keeps the fraction);
  * heat sinks: the mech's own type (Builder assumes singles): single = +0.1 cooling, +1 capacity,
    1 slot; IS double = +0.2, +2, 3 slots; Clan double = +0.2, +2, 2 slots; 1 t each;
  * equipment slots: ammo (1 slot per ton or half ton) + heat sinks must fit the mech's general slots
    (the Builder ignores slots; --no-slots does too);
  * armor: --armor fraction of max armor is reserved before weapons (1.0 = full armor).
Goals:
  alpha  max damage of one volley of everything, with volley heat below heat capacity;
  dps    max Builder 'Sustained DPS': all-out DPS x uptime, where uptime = d/(d+c),
         d = (capacity-3)/(HPS-cooling) seconds to overheat and c = capacity/cooling to cool down
         (uptime = 1 when HPS <= cooling).
"""
import sys, os, math, argparse, collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model

SIZES = ['XS', 'S', 'M', 'L', 'XL']
HS = {'Single': (0.1, 1, 1), 'Double': (0.2, 2, 3), 'Double.Clan': (0.2, 2, 2)}  # cooling, capacity, slots


def weapon_metrics(w, ammo_minutes):
    if w['kind'] == 'Projectile':
        cyc = w['cooldown'] + (w['times'] - 1) * w['delay']; dmg = w['proj'] * w['dmg']; heat = w['proj'] * w['heat']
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
            'dps': dmg / cyc, 'hps': heat / cyc, 'techbase': w['techbase']}


def evaluate(dps, hps, alpha, aheat, cool, cap, goal):
    if goal == 'alpha':
        return alpha if aheat < cap else -1
    if hps <= cool:
        return dps
    d = (cap - 3) / (hps - cool); c = cap / cool
    return dps * d / (d + c) if d > 0 else 0


def optimise(mech, weapons, goal, armor_frac, use_slots, top):
    cool_hs, cap_hs, slots_hs = HS.get(mech['heatsink'], HS['Single'])
    free = mech['tons'] - mech['basetons'] - armor_frac * sum(mech['maxarmor'].values()) / mech['armorperton']
    slots = []
    for k, n in mech['hardpoints'].items():
        if '-' not in k:
            continue
        t, s = k.split('-')
        if t in ('Energy', 'Ballistic', 'Missile', 'Omni'):
            slots += [(t, s)] * n
    # DP over hardpoints; state key (half-tons, equipment slots); value: Pareto list of builds
    states = {(0, 0): [(0.0, 0.0, 0.0, 0.0, ())]}
    for t, s in slots:
        opts = [None] + [w for w in weapons if (w['type'] == t or t == 'Omni') and SIZES.index(w['size']) <= SIZES.index(s)]
        nxt = collections.defaultdict(list)
        for (th, sl), builds in states.items():
            for w in opts:
                if w is None:
                    nxt[(th, sl)].extend(builds); continue
                th2 = th + int(round((w['tons'] + w['ammo']) * 2)); sl2 = sl + w['aslots']
                if th2 / 2 > free + 1e-9 or (use_slots and sl2 > mech['slots']):
                    continue
                for dps, hps, alpha, aheat, names in builds:
                    nxt[(th2, sl2)].append((dps + w['dps'], hps + w['hps'], alpha + w['dmg'], aheat + w['heat'],
                                            tuple(sorted(names + ((t, s, w['name']),)))))
        states = {k: prune(v, goal) for k, v in nxt.items()}
    results = []
    for (th, sl), builds in states.items():
        for dps, hps, alpha, aheat, names in builds:
            best = None
            for h in range(0, int(free - th / 2 + 1e-9) + 1):
                if use_slots and sl + h * slots_hs > mech['slots']:
                    break
                cool, cap = mech['cooling'] + h * cool_hs, mech['heatcap'] + h * cap_hs
                v = evaluate(dps, hps, alpha, aheat, cool, cap, goal)
                if best is None or v > best[0] + 1e-9:
                    best = (v, h, cool, cap)
            if best and best[0] >= 0:
                results.append((best[0], best[1], best[2], best[3], th / 2, sl, dps, hps, alpha, aheat, names))
    results.sort(key=lambda r: (-r[0], r[4] + r[1]))
    seen, out = set(), []
    for r in results:
        key = tuple(sorted(n for _, _, n in r[-1]))
        if key not in seen:
            seen.add(key); out.append(r)
        if len(out) >= top:
            break
    return free, out


def prune(builds, goal):
    """Keep builds not dominated on (cost: hps|aheat, value: dps|alpha); dedupe identical weapon sets."""
    ci, vi = (1, 0) if goal == 'dps' else (3, 2)
    uniq = {}
    for b in builds:
        k = tuple(sorted(n for _, _, n in b[4]))
        if k not in uniq or b[vi] > uniq[k][vi]:
            uniq[k] = b
    out, best = [], -1.0
    for b in sorted(uniq.values(), key=lambda b: (b[ci], -b[vi])):
        if b[vi] > best + 1e-9:
            out.append(b); best = b[vi]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mech'); ap.add_argument('--goal', default='dps', choices=['dps', 'alpha'])
    ap.add_argument('--tech', default='IS', choices=['IS', 'Clan', 'all'])
    ap.add_argument('--armor', type=float, default=1.0); ap.add_argument('--ammo-minutes', type=float, default=3)
    ap.add_argument('--top', type=int, default=5); ap.add_argument('--no-slots', action='store_true')
    ap.add_argument('--min-range', type=float, default=0, help='drop weapons with max range below this (m)')
    ap.add_argument('--exclude', default='', help='comma-separated weapon names to leave out')
    a = ap.parse_args()
    M = model.mechs(); W, _ = model.weapons()
    mech = next((m for m in M if a.mech in (m['key'], m['name'])), None)
    if not mech:
        sys.exit(f'unknown mech {a.mech}')
    keep = {'IS': ('InnerSphere', 'LosTech'), 'Clan': ('Clan',), 'all': ('InnerSphere', 'LosTech', 'Clan')}[a.tech]
    excl = {x.strip() for x in a.exclude.split(',') if x.strip()}
    weapons = [weapon_metrics(w, a.ammo_minutes) for w in W
               if w['techbase'] in keep and w['maxrange'] >= a.min_range and w['name'] not in excl]
    free, res = optimise(mech, weapons, a.goal, a.armor, not a.no_slots, a.top)
    print(f"{mech['name']}: {mech['tons']} t, base {mech['basetons']} t, {a.armor:.0%} armor -> {free:.2f} t free; "
          f"heat cap {mech['heatcap']}, cooling {mech['cooling']}, {mech['heatsink']} heat sinks, "
          f"{mech['slots']} equipment slots; hardpoints {mech['hardpoints']}")
    print(f'goal: {a.goal}, tech: {a.tech}, ammo for {a.ammo_minutes:g} min, min range {a.min_range:g} m'
          + (f', excluding {sorted(excl)}' if excl else '') + '\n')
    for i, (v, h, cool, cap, tons, sl, dps, hps, alpha, aheat, names) in enumerate(res, 1):
        groups = collections.Counter((t, s, n) for t, s, n in names)
        wl = ', '.join(f'{c}x {n} [{t} {s}]' for (t, s, n), c in sorted(groups.items()))
        d = '∞' if hps <= cool else f'{(cap - 3) / (hps - cool):.1f} s'
        print(f'#{i}  score {v:.2f}   {wl}')
        print(f'     + {h} heat sinks -> cooling {cool:.2f}, capacity {cap:g};  weapons+ammo {tons:g} t, '
              f'total {tons + h:g}/{free:.2f} t, slots {sl + h * HS.get(mech["heatsink"], HS["Single"])[2]}/{mech["slots"]}')
        print(f'     alpha {alpha:.1f} dmg / {aheat:.1f} heat;  all-out DPS {dps:.2f}, HPS {hps:.2f};  '
              f'time to overheat {d}\n')


if __name__ == '__main__':
    main()
