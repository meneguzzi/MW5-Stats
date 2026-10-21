"""Find the best weapon loadout for one mech, using the Mech Builder's own damage/heat model.

  python3 -I tools/optimize.py MECH [--goal alpha|dps|pareto] [--tech IS|Clan|all] [--tier 0-5] [--armor 1.0]
                               [--ammo-minutes 3] [--top 5] [--no-slots]
                               [--min-range METRES] [--exclude NAME,NAME]
                               [--heatsinks mixed|chassis|single|double|clan-double|TYPE,TYPE]

MECH is a variant key (MAD-4A) or a MechStatsSummary name (MARAUDER II MAD-4A).

Module layout:
  loadout.py    weapon metrics, heat model, hardpoint fitting (same model as the MechBuilder sheet);
  heatsinks.py  heat-sink types, engine and per-location placement, candidate mixes;
  goals.py      the optimisation goals (add new ones there);
  optimize.py   the search and this command-line interface.

Model notes (see loadout.py and heatsinks.py for details):
  * Inner Sphere weapons are tier --tier (default 1: the base asset with no brand quirks; 0 and 2-5 apply
    that tier's quirks, see model.weapons); Clan weapons are their single tier-6 asset;
  * ammo: enough for --ammo-minutes of continuous fire (the sheet uses 3), rounded up to half tons;
  * heat sinks: --heatsinks 'mixed' (default) lets the search choose singles and the chassis's double
    type (IS double on single-sink chassis); 'chassis' is only the type in the mech's data;
  * slots: engine heat-sink slots first, then doubles whole within one location, then singles and ammo
    bins anywhere (--no-slots ignores slots, like the sheet);
  * armor: --armor fraction of max armor is reserved before weapons (1.0 = full armor).

Search: a dynamic programme over hardpoints. The state is (half tons, equipment slots); in each state
the partial builds dominated on the goal's `dims` are dropped. Each complete build then gets the
heat-sink mix that maximises the goal's `hs_key`.
"""
import sys, os, math, argparse, collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model
from loadout import (EMPTY, weapon_metrics, fits, hardpoint_slots, free_tonnage, add_weapon,
                     time_to_overheat)
from heatsinks import HS_NAME, LOC_ABBR, heatsink_types, heatsink_options, layout
from goals import GOALS

Result = collections.namedtuple('Result', 'scores build hs_counts cool cap tons ammo_slots hs_tons hs_slots placement')


def nondominated(items, keyfns):
    """Items not dominated on keyfns (all maximised); one item per identical key vector."""
    vecs = {}
    for it in items:
        vecs.setdefault(tuple(f(it) for f in keyfns), it)
    pts = sorted(vecs.items(), key=lambda kv: tuple(-x for x in kv[0]))
    if len(keyfns) == 2:  # sweep: sorted by the first key, keep strictly better second keys
        out, best = [], -math.inf
        for k, it in pts:
            if k[1] > best + 1e-9:
                out.append(it); best = k[1]
        return out
    kept = []
    for k, it in pts:
        if not any(all(a >= b - 1e-9 for a, b in zip(q, k)) for q, _ in kept):
            kept.append((k, it))
    return [it for _, it in kept]


def prune(builds, goal):
    keyfns = [(lambda b, f=f, s=s: s * getattr(b, f)) for f, s in goal.dims]
    return nondominated(builds, keyfns)


def search(mech, weapons, goal, armor_frac=1.0, use_slots=True, hs_types=('Single',)):
    """All complete builds, each with its best heat-sink mix; selection is left to `select`."""
    free = free_tonnage(mech, armor_frac)
    max_slots = mech['slots'] if use_slots else 10 ** 6
    states = {(0, 0): [EMPTY]}
    for t, s in hardpoint_slots(mech):
        opts = [w for w in weapons if fits(w, t, s)]
        nxt = collections.defaultdict(list)
        for (th, sl), builds in states.items():
            nxt[(th, sl)].extend(builds)                       # leave the hardpoint empty
            for w in opts:
                th2 = th + int(round((w['tons'] + w['ammo']) * 2)); sl2 = sl + w['aslots']
                if th2 / 2 > free + 1e-9 or sl2 > max_slots:
                    continue
                nxt[(th2, sl2)].extend(add_weapon(b, t, s, w) for b in builds)
        states = {k: prune(v, goal) for k, v in nxt.items()}
    hs_opts = heatsink_options(list(hs_types), int(free + 1e-9), mech, use_slots)
    results = []
    for (th, sl), builds in states.items():
        fits_hs = [o for o in hs_opts if o[3] <= free - th / 2 + 1e-9 and o[4] <= max_slots - sl]
        for b in builds:
            best = None
            for cnt, co, ca, tn, ss, pl in fits_hs:
                cool, cap = mech['cooling'] + co, mech['heatcap'] + ca
                sc = goal.score(b, cool, cap)
                if sc is None:
                    continue
                rank = (tuple(goal.hs_key(sc)), (-tn, -ss))
                if best is None or rank > best[0]:
                    best = (rank, Result(sc, b, cnt, cool, cap, th / 2, sl, tn, ss, pl))
            if best:
                results.append(best[1])
    return free, results


def select(results, goal, top):
    """One objective: the `top` best distinct weapon sets. Several: the whole Pareto frontier."""
    cheap = lambda r: r.tons + r.hs_tons
    if len(goal.objectives) == 1:
        results = sorted(results, key=lambda r: (-r.scores[0], cheap(r)))
        seen, out = set(), []
        for r in results:
            key = tuple(sorted(n for _, _, n in r.build.names))
            if key not in seen:
                seen.add(key); out.append(r)
            if len(out) >= top:
                break
        return out
    results = sorted(results, key=cheap)  # cheapest build kept for equal objective vectors
    front = nondominated(results, [(lambda r, i=i: r.scores[i]) for i in range(len(goal.objectives))])
    return sorted(front, key=lambda r: tuple(-x for x in r.scores))


def report(mech, r, goal, hs_types, free, show_slots, i):
    groups = collections.Counter(r.build.names)
    wl = ', '.join(f'{c}x {n} [{t} {s}]' for (t, s, n), c in sorted(groups.items()))
    head = ', '.join(f'{name} {v:.2f}' for name, v in zip(goal.objectives, r.scores))
    print(f'#{i}  {head}   {wl}')
    hs_desc = ' + '.join(f'{n} {HS_NAME[t]}' for t, n in zip(hs_types, r.hs_counts) if n) or 'no'
    print(f'     + {hs_desc} heat sinks -> cooling {r.cool:.2f}, capacity {r.cap:g};  weapons+ammo {r.tons:g} t, '
          f'total {r.tons + r.hs_tons:g}/{free:.2f} t, slots {r.ammo_slots + r.hs_slots}/{mech["slots"]}')
    if show_slots:
        print(f'     placement  {layout(mech, list(hs_types), r.hs_counts, r.placement, r.ammo_slots)}')
    d = time_to_overheat(r.build.hps, r.cool, r.cap)
    print(f'     alpha {r.build.alpha:.1f} dmg / {r.build.aheat:.1f} heat;  all-out DPS {r.build.dps:.2f}, '
          f'HPS {r.build.hps:.2f};  time to overheat {"∞" if math.isinf(d) else f"{d:.1f} s"}\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0],
                                 epilog='goals: ' + '; '.join(f'{g.name}: {g.help}' for g in GOALS.values()))
    ap.add_argument('mech')
    ap.add_argument('--goal', default='dps', choices=list(GOALS))
    ap.add_argument('--tech', default='IS', choices=['IS', 'Clan', 'all'])
    ap.add_argument('--tier', type=int, default=1, choices=range(0, 6), help='Inner Sphere weapon tier (Clan is always 6)')
    ap.add_argument('--armor', type=float, default=1.0)
    ap.add_argument('--ammo-minutes', type=float, default=3)
    ap.add_argument('--top', type=int, default=5, help='builds listed for single-objective goals')
    ap.add_argument('--no-slots', action='store_true')
    ap.add_argument('--min-range', type=float, default=0, help='drop weapons with max range below this (m)')
    ap.add_argument('--exclude', default='', help='comma-separated weapon names to leave out')
    ap.add_argument('--heatsinks', default='mixed',
                    help='mixed | chassis | single | double | clan-double | comma list, e.g. single,double')
    a = ap.parse_args()
    M = model.mechs(); W, _ = model.weapons(a.tier)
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
    goal = GOALS[a.goal]
    free, results = search(mech, weapons, goal, a.armor, not a.no_slots, hs_types)
    chosen = select(results, goal, a.top)
    print(f"{mech['name']}: {mech['tons']} t, base {mech['basetons']} t, {a.armor:.0%} armor -> {free:.2f} t free; "
          f"heat cap {mech['heatcap']}, cooling {mech['cooling']}, chassis heat sinks {HS_NAME.get(mech['heatsink'])}, "
          f"{mech['slots']} equipment slots; hardpoints {mech['hardpoints']}")
    print('heat sinks allowed: ' + ' + '.join(HS_NAME[t] for t in hs_types)
          + f";  equipment slots by location: {', '.join(f'{LOC_ABBR[l]} {n}' for l, n in mech['slotsbyloc'].items() if n)}"
          + f";  engine heat-sink slots: {mech.get('enginehs', 0)}")
    fallback = sorted(w['name'] for w in W if w['techbase'] != 'Clan' and w['tier'] != a.tier)
    print(f'goal: {goal.name} ({goal.help}); tech: {a.tech}, IS weapons tier {a.tier}'
          + (f' (tier 1 for {fallback})' if fallback else '') + f', ammo for {a.ammo_minutes:g} min, '
          f'min range {a.min_range:g} m' + (f', excluding {sorted(excl)}' if excl else '') + '\n')
    for i, r in enumerate(chosen, 1):
        report(mech, r, goal, hs_types, free, not a.no_slots, i)


if __name__ == '__main__':
    main()
