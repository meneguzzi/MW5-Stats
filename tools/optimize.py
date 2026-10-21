"""Find the best weapon loadout for one mech, using the Mech Builder's own damage/heat model.

  python3 -I tools/optimize.py MECH [--goal alpha|dps] [--tech IS|Clan|all] [--armor 1.0]
                               [--ammo-minutes 3] [--top 5] [--no-slots]
                               [--min-range METRES] [--exclude NAME,NAME]
                               [--heatsinks chassis|single|double|clan-double|mixed|TYPE,TYPE]

MECH is a variant key (MAD-4A) or a MechStatsSummary name (MARAUDER II MAD-4A).

Model (same as MechBuilder unless noted):
  * a weapon fits a hardpoint of its type (or Omni) of the same size or larger;
  * per-weapon damage/shot, cycle time, DPS, HPS come from model.weapons() (= WeaponStatsSummary);
  * ammo: enough for --ammo-minutes of continuous fire (Builder uses 3), rounded up to half tons
    per weapon (the Builder keeps the fraction);
  * heat sinks (1 t each): single = +0.1 cooling, +1 capacity, 1 slot; IS double = +0.2, +2, 3 slots;
    Clan double = +0.2, +2, 2 slots. --heatsinks chooses the types allowed: 'mixed' (default) is singles
    plus the chassis's double type (IS double for single-sink chassis); 'chassis' is only the type in
    the mech's data (AllowedHeatSinkType); a comma list such as 'single,clan-double' allows exactly
    those. With several types the optimiser picks the count of each. The Builder sheet assumes singles;
  * equipment slots: heat sinks first fill the engine heat-sink slots (one heat sink of any type
    per slot); the rest must fit whole inside one location's general slots (doubles need 3 or 2 free
    slots in the same location), and ammo bins (1 slot per ton or half ton) and singles take any slot
    left. Items within a location are assumed to be rearrangeable, so a location's free slots are
    contiguous. The Builder ignores slots; --no-slots does too;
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
HS_NAME = {'Single': 'single', 'Double': 'IS double', 'Double.Clan': 'Clan double'}
HS_ARG = {'single': 'Single', 'double': 'Double', 'clan-double': 'Double.Clan'}


def heatsink_types(arg, chassis):
    if arg == 'chassis':
        return [chassis]
    if arg == 'mixed':
        return ['Single', chassis if chassis != 'Single' else 'Double']
    types = [HS_ARG[x.strip()] for x in arg.split(',')]
    return list(dict.fromkeys(types))


LOC_ABBR = {'Head': 'H', 'CenterTorso': 'CT', 'LeftTorso': 'LT', 'RightTorso': 'RT',
            'LeftArm': 'LA', 'RightArm': 'RA', 'LeftLeg': 'LL', 'RightLeg': 'RL'}


def place_heatsinks(types, counts, mech, use_slots):
    """Put heat sinks in engine slots first (largest first, one heat sink per slot), then pack the
    multi-slot ones whole into single locations. Returns (engine, per-location, general slots used)
    or None when they cannot be placed. Single-slot items (singles, ammo bins) fit any free slot, so
    they only need the remaining total."""
    if not use_slots:
        return {}, {}, 0
    rem = dict(zip(types, counts)); engine = {}
    free_engine = mech.get('enginehs', 0)
    for t in sorted(types, key=lambda t: -HS[t][2]):
        n = min(rem[t], free_engine)
        if n:
            engine[t] = n; rem[t] -= n; free_engine -= n
    multi = [t for t in types if HS[t][2] > 1 and rem[t]]
    locs = [l for l in model.LOCS if mech['slotsbyloc'].get(l, 0)]
    need0 = tuple(rem[t] for t in multi)
    memo = {}

    def pack(i, need):  # exact search: location i onwards must take `need` multi-slot sinks
        if not any(need):
            return ()
        if i == len(locs):
            return None
        key = (i, need)
        if key in memo:
            return memo[key]
        cap = mech['slotsbyloc'][locs[i]]; best = None
        def take(j, room, used):
            nonlocal best
            if best is not None:
                return
            if j == len(multi):
                rest = pack(i + 1, tuple(n - u for n, u in zip(need, used)))
                if rest is not None:
                    best = (tuple(used),) + rest
                return
            size = HS[multi[j]][2]
            for k in range(min(need[j], room // size), -1, -1):
                take(j + 1, room - k * size, used + [k])
        take(0, cap, [])
        memo[key] = best
        return best
    plan = pack(0, need0)
    if plan is None:
        return None
    per_loc = {}
    for loc, used in zip(locs, plan + ((0,) * len(multi),) * (len(locs) - len(plan))):
        for t, k in zip(multi, used):
            if k:
                per_loc.setdefault(loc, {})[t] = k
    used = sum(HS[t][2] * rem[t] for t in multi) + sum(rem[t] for t in types if HS[t][2] == 1)
    return engine, per_loc, used


def heatsink_options(types, max_tons, mech, use_slots):
    """Placeable heat-sink mixes, not dominated on (cooling, capacity, -tons, -general slots)."""
    combos = [()]
    for _ in types:
        combos = [c + (n,) for c in combos for n in range(0, max_tons - sum(c) + 1)]
    opts = []
    for cnt in combos:
        pl = place_heatsinks(types, cnt, mech, use_slots)
        if pl is None or (use_slots and pl[2] > mech['slots']):
            continue
        co = sum(n * HS[t][0] for t, n in zip(types, cnt)); ca = sum(n * HS[t][1] for t, n in zip(types, cnt))
        opts.append((cnt, co, ca, sum(cnt), pl[2], pl))
    keep = []
    for o in sorted(opts, key=lambda o: (o[3], o[4], -o[1], -o[2])):
        if not any(q[1] >= o[1] - 1e-9 and q[2] >= o[2] - 1e-9 and q[3] <= o[3] and q[4] <= o[4] for q in keep):
            keep.append(o)
    return keep


def layout(mech, types, cnt, placement, ammo_bins):
    """Human-readable placement: engine slots, multi-slot sinks, then singles and ammo bins in the gaps."""
    engine, per_loc, _ = placement
    free = {l: mech['slotsbyloc'].get(l, 0) - sum(HS[t][2] * k for t, k in per_loc.get(l, {}).items())
            for l in model.LOCS}
    singles = dict(zip(types, cnt)).get('Single', 0) - engine.get('Single', 0)
    fill = collections.defaultdict(collections.Counter)
    for item, n in (('single', singles), ('ammo', ammo_bins)):
        for l in sorted(free, key=lambda l: -free[l]):
            k = min(n, free[l])
            if k:
                fill[l][item] += k; free[l] -= k; n -= k
    parts = []
    if engine:
        parts.append('engine: ' + ', '.join(f'{k} {HS_NAME[t]}' for t, k in engine.items()))
    for l in model.LOCS:
        items = [f'{k} {HS_NAME[t]}' for t, k in per_loc.get(l, {}).items()] + \
                [f'{k} {i}' for i, k in fill[l].items()]
        if items or free[l]:
            parts.append(f'{LOC_ABBR[l]}: ' + ', '.join(items + ([f'{free[l]} free'] if free[l] else [])))
    return '; '.join(parts)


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


def optimise(mech, weapons, goal, armor_frac, use_slots, top, hs_types):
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
    hs_opts = heatsink_options(hs_types, int(free + 1e-9), mech, use_slots)
    results = []
    for (th, sl), builds in states.items():
        room_t = free - th / 2 + 1e-9
        room_s = (mech['slots'] - sl) if use_slots else 10 ** 6
        fits = [o for o in hs_opts if o[3] <= room_t and o[4] <= room_s]
        for dps, hps, alpha, aheat, names in builds:
            best = None
            for cnt, co, ca, tn, ss, pl in fits:
                cool, cap = mech['cooling'] + co, mech['heatcap'] + ca
                v = evaluate(dps, hps, alpha, aheat, cool, cap, goal)
                if best is None or v > best[0] + 1e-9 or (abs(v - best[0]) <= 1e-9 and (tn, ss) < best[4]):
                    best = (v, cnt, cool, cap, (tn, ss), pl)
            if best and best[0] >= 0:
                results.append((best[0], best[1], best[2], best[3], th / 2, sl, dps, hps, alpha, aheat, names,
                                best[4], best[5]))
    results.sort(key=lambda r: (-r[0], r[4] + r[11][0]))
    seen, out = set(), []
    for r in results:
        key = tuple(sorted(n for _, _, n in r[10]))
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
    ap.add_argument('--heatsinks', default='mixed',
                    help="chassis | single | double | clan-double | mixed | comma list, e.g. single,double")
    a = ap.parse_args()
    M = model.mechs(); W, _ = model.weapons()
    mech = next((m for m in M if a.mech in (m['key'], m['name'])), None)
    if not mech:
        sys.exit(f'unknown mech {a.mech}')
    keep = {'IS': ('InnerSphere', 'LosTech'), 'Clan': ('Clan',), 'all': ('InnerSphere', 'LosTech', 'Clan')}[a.tech]
    excl = {x.strip() for x in a.exclude.split(',') if x.strip()}
    weapons = [weapon_metrics(w, a.ammo_minutes) for w in W
               if w['techbase'] in keep and w['maxrange'] >= a.min_range and w['name'] not in excl]
    try:
        hs_types = heatsink_types(a.heatsinks, mech['heatsink'])
    except KeyError as e:
        sys.exit(f'unknown heat sink type {e}; use single, double, clan-double, mixed or chassis')
    free, res = optimise(mech, weapons, a.goal, a.armor, not a.no_slots, a.top, hs_types)
    print(f"{mech['name']}: {mech['tons']} t, base {mech['basetons']} t, {a.armor:.0%} armor -> {free:.2f} t free; "
          f"heat cap {mech['heatcap']}, cooling {mech['cooling']}, chassis heat sinks {HS_NAME.get(mech['heatsink'])}, "
          f"{mech['slots']} equipment slots; hardpoints {mech['hardpoints']}")
    print('heat sinks allowed: ' + ' + '.join(HS_NAME[t] for t in hs_types)
          + f";  equipment slots by location: {', '.join(f'{LOC_ABBR[l]} {n}' for l, n in mech['slotsbyloc'].items() if n)}"
          + f";  engine heat-sink slots: {mech.get('enginehs', 0)}")
    print(f'goal: {a.goal}, tech: {a.tech}, ammo for {a.ammo_minutes:g} min, min range {a.min_range:g} m'
          + (f', excluding {sorted(excl)}' if excl else '') + '\n')
    for i, (v, cnt, cool, cap, tons, sl, dps, hps, alpha, aheat, names, (hs_t, hs_s), pl) in enumerate(res, 1):
        groups = collections.Counter((t, s, n) for t, s, n in names)
        wl = ', '.join(f'{c}x {n} [{t} {s}]' for (t, s, n), c in sorted(groups.items()))
        d = '∞' if hps <= cool else f'{(cap - 3) / (hps - cool):.1f} s'
        print(f'#{i}  score {v:.2f}   {wl}')
        hs_desc = ' + '.join(f'{n} {HS_NAME[t]}' for t, n in zip(hs_types, cnt) if n) or 'no'
        print(f'     + {hs_desc} heat sinks -> cooling {cool:.2f}, capacity {cap:g};  weapons+ammo {tons:g} t, '
              f'total {tons + hs_t:g}/{free:.2f} t, slots {sl + hs_s}/{mech["slots"]}')
        if not a.no_slots:
            print(f'     placement  {layout(mech, hs_types, cnt, pl, sl)}')
        print(f'     alpha {alpha:.1f} dmg / {aheat:.1f} heat;  all-out DPS {dps:.2f}, HPS {hps:.2f};  '
              f'time to overheat {d}\n')


if __name__ == '__main__':
    main()
