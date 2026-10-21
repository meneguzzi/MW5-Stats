"""Find the best weapon loadout for one mech, using the Mech Builder's own damage/heat model.

  python3 -I tools/optimize.py MECH [--goal alpha|dps|pareto|alpha+hp|dps+hp|pareto+hp] [--tech IS|Clan|all]
                               [--tier 0-5] [--armor 1.0] [--ammo-minutes 3] [--top 5] [--no-slots]
                               [--min-range METRES] [--exclude NAME,NAME]
                               [--heatsinks mixed|chassis|single|double|clan-double|TYPE,TYPE]
                               [--traits [auto | UPGRADE,UPGRADE[,auto]]]

MECH is a variant key (MAD-4A) or a MechStatsSummary name (MARAUDER II MAD-4A).

Module layout:
  loadout.py    weapon metrics, heat model, hardpoint fitting (same model as the MechBuilder sheet);
  heatsinks.py  heat-sink types, engine and per-location placement, candidate mixes;
  traits.py     mech upgrades: mnemonics, effects, the upgrade sets worth trying;
  goals.py      the optimisation goals (add new ones there);
  optimize.py   the search and this command-line interface.

Model notes (see loadout.py, heatsinks.py and traits.py for details):
  * Inner Sphere weapons are tier --tier (default 1: the base asset with no brand quirks; 0 and 2-5 apply
    that tier's quirks, see model.weapons); Clan weapons are their single tier-6 asset;
  * ammo: enough for --ammo-minutes of continuous fire (the sheet uses 3), rounded up to half tons;
  * heat sinks: --heatsinks 'mixed' (default) lets the search choose singles and the chassis's double
    type (IS double on single-sink chassis); 'chassis' is only the type in the mech's data;
  * slots: engine heat-sink slots first, then doubles whole within one location, then singles and ammo
    bins anywhere (--no-slots ignores slots, like the sheet);
  * armor: --armor is the minimum fraction of max armor, reserved before weapons (1.0 = full armor);
    spare tonnage left by a build also goes to armor, up to the maximum;
  * upgrades: none unless --traits is given; a list fixes them, a bare --traits (or 'auto') lets the
    optimiser choose them within the mech's upgrade slots.

Search: a dynamic programme over hardpoints. The state is (half tons, equipment slots); in each state
the partial builds dominated on the goal's `dims` are dropped. Each complete build then gets the
heat-sink mixes its goal keeps (by default the one that maximises `hs_key`).
With --traits auto the search alternates: search weapons with an upgrade set, choose the best upgrade
sets for the best REFIT_TOP weapon fits (every set when there are at most EXHAUSTIVE_MAX, else a Pareto
local search), then search again with the upgrade sets that came out best, until no new upgrade set
wins (at most ROUNDS rounds).
"""
import sys, os, math, argparse, collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model
import traits as upgrades
from loadout import (EMPTY, weapon_metrics, fits, hardpoint_slots, free_tonnage, add_weapon,
                     time_to_overheat)
from heatsinks import HS_NAME, LOC_ABBR, heatsink_types, heatsink_options, layout
from goals import GOALS, Env, nondominated

Result = collections.namedtuple('Result', 'scores build hs_counts cool cap tons ammo_slots hs_tons hs_slots '
                                          'placement traits armor hp')
ROUNDS = 4              # --traits auto: rounds of weapon search and upgrade choice
REFIT_TOP = 10          # --traits auto: weapon fits per round whose upgrades are chosen (spread along a frontier)
SEARCHES_PER_ROUND = 3  # --traits auto: new upgrade sets searched with every weapon per round
EXHAUSTIVE_MAX = 20000  # --traits auto: try every upgrade set of a weapon fit up to this many sets


def prune(builds, goal):
    keyfns = [(lambda b, f=f, s=s: s * getattr(b, f)) for f, s in goal.dims]
    return nondominated(builds, keyfns)


def protection(mech, armor_frac, spare_tons, fx):
    """Armor points mounted (the reserved minimum plus spare tonnage, up to the maximum) and armor plus
    structure points after the armor and structure upgrades."""
    top = sum(mech['maxarmor'].values())
    pts = min(top, armor_frac * top + max(0.0, spare_tons) * mech['armorperton'])
    return pts, pts * (1 + fx.mech['armor']) + sum(mech['structurepts'].values()) * (1 + fx.mech['struct'])


class Optimiser:
    """One mech, one goal and one set of options; `run` returns the selected results."""

    def __init__(self, mech, pool, goal, hs_types, armor_frac=1.0, ammo_minutes=3, use_slots=True):
        self.mech, self.pool, self.goal = mech, pool, goal
        self.by_name = {w['name']: w for w in pool}
        self.hs_types, self.armor_frac, self.ammo_minutes, self.use_slots = \
            hs_types, armor_frac, ammo_minutes, use_slots
        self.free = free_tonnage(mech, armor_frac)
        self.max_slots = mech['slots'] if use_slots else 10 ** 6
        self.hs_opts = heatsink_options(list(hs_types), int(self.free + 1e-9), mech, use_slots)
        self._metrics = {}
        self.stats = collections.Counter()   # how upgrade sets were chosen: exhaustive / local search

    def metrics(self, w, fx):
        """weapon_metrics of pool weapon w with the upgrade set fx (cached)."""
        q = fx.weapon_quirks(w['tag'])
        k = (w['name'], tuple(sorted((f, round(v, 6)) for f, v in q.items() if v)))
        m = self._metrics.get(k)
        if m is None:
            m = self._metrics[k] = weapon_metrics(model.with_quirks(w, q), self.ammo_minutes)
        return m

    def evaluate(self, b, tons, ammo_slots, fx):
        """The Results the goal keeps for one complete weapon fit, over the heat-sink mixes that fit."""
        mech, goal, cands = self.mech, self.goal, []
        kcool, kcap = 1 + fx.mech['cool'], 1 + fx.mech['cap']
        hp = None
        for o in self.hs_opts:
            cnt, co, ca, tn, ss, pl = o
            if tn > self.free - tons + 1e-9 or ss > self.max_slots - ammo_slots:
                continue
            if goal.uses_hp:
                hp = protection(mech, self.armor_frac, self.free - tons - tn, fx)[1]
            sc = goal.score(b, Env((mech['cooling'] + co) * kcool, (mech['heatcap'] + ca) * kcap, hp))
            if sc is not None:
                cands.append((sc, (tn, ss), o))
        out = []
        for sc, _, (cnt, co, ca, tn, ss, pl) in goal.keep(cands):
            armor, hp = protection(mech, self.armor_frac, self.free - tons - tn, fx)
            out.append(Result(sc, b, cnt, (mech['cooling'] + co) * kcool, (mech['heatcap'] + ca) * kcap,
                              tons, ammo_slots, tn, ss, pl, fx, armor, hp))
        return out

    def search(self, fx):
        """All complete builds with upgrade set fx, each with the heat-sink mixes its goal keeps."""
        weapons = [self.metrics(w, fx) for w in self.pool]
        states = {(0, 0): [EMPTY]}
        for t, s in hardpoint_slots(self.mech):
            opts = [w for w in weapons if fits(w, t, s)]
            nxt = collections.defaultdict(list)
            for (th, sl), builds in states.items():
                nxt[(th, sl)].extend(builds)                       # leave the hardpoint empty
                for w in opts:
                    th2 = th + int(round((w['tons'] + w['ammo']) * 2)); sl2 = sl + w['aslots']
                    if th2 / 2 > self.free + 1e-9 or sl2 > self.max_slots:
                        continue
                    nxt[(th2, sl2)].extend(add_weapon(b, t, s, w) for b in builds)
            states = {k: prune(v, self.goal) for k, v in nxt.items()}
        return [r for (th, sl), builds in states.items() for b in builds for r in self.evaluate(b, th / 2, sl, fx)]

    def refit(self, r, fx):
        """The weapon fit of r with upgrade set fx (ammo and tonnage recomputed)."""
        b, tons, aslots = EMPTY, 0.0, 0
        for t, s, n in r.build.names:
            w = self.metrics(self.by_name[n], fx)
            b = add_weapon(b, t, s, w); tons += w['tons'] + w['ammo']; aslots += w['aslots']
        if tons > self.free + 1e-9 or aslots > self.max_slots:
            return []
        return self.evaluate(b, tons, aslots, fx)

    def choose_upgrades(self, r, T, fixed, budget):
        """The best upgrade sets for the weapon fit of r, as results not beaten on every objective.
        Every set of relevant upgrades within the budget is tried when there are at most EXHAUSTIVE_MAX
        of them; otherwise a Pareto local search runs from r's set: it moves to any set one upgrade
        away (added, removed or swapped) that yields a result no kept result is at least as good as on
        every objective."""
        tags = {self.by_name[n]['tag'] for _, _, n in r.build.names}
        items = upgrades.relevant(T, fixed, tags, self.goal.uses_hp)
        keys = [(lambda x, i=i: x.scores[i]) for i in range(len(self.goal.objectives))]
        fixed_keys = {t.mnemonic for t in fixed}

        def results(chosen):
            return self.refit(r, upgrades.Effects(fixed + tuple(T[m] for m in sorted(chosen))))

        if upgrades.count_sets(items, budget) <= EXHAUSTIVE_MAX:
            self.stats['exhaustive'] += 1
            kept = []

            def walk(i, chosen, room):
                nonlocal kept
                if i == len(items):
                    kept = nondominated(kept + results(chosen), keys)
                    return
                walk(i + 1, chosen, room)
                if items[i].slots <= room:
                    walk(i + 1, chosen | {items[i].mnemonic}, room - items[i].slots)
            walk(0, frozenset(), budget)
            return kept
        self.stats['local'] += 1
        start = frozenset(r.traits.key()) - fixed_keys
        kept = nondominated(results(start), keys)
        seen, queue = {start}, [start]
        while queue:
            cur = queue.pop(0)
            used = sum(T[m].slots for m in cur)
            nbrs = []
            for t in items:
                if t.mnemonic in cur:
                    nbrs.append(cur - {t.mnemonic})
                    continue
                if used + t.slots <= budget:
                    nbrs.append(cur | {t.mnemonic})
                nbrs += [cur - {m} | {t.mnemonic} for m in cur if used - T[m].slots + t.slots <= budget]
            for n in nbrs:
                if n in seen:
                    continue
                seen.add(n)
                rs = results(n)
                if any(not any(all(a >= b - 1e-9 for a, b in zip(k.scores, x.scores)) for k in kept) for x in rs):
                    kept = nondominated(kept + rs, keys)
                    queue.append(n)
        return kept

    def run(self, T, fixed=(), auto=False, top=5):
        budget = self.mech['traitslots'] - sum(t.slots for t in fixed)
        results, searched = [], set()
        todo = [upgrades.Effects(fixed)]
        for _ in range(ROUNDS):
            for fx in todo:
                searched.add(fx.key())
                results += self.search(fx)
            if not auto:
                break
            for r in spread(select(results, self.goal, REFIT_TOP), REFIT_TOP):
                results += self.choose_upgrades(r, T, fixed, budget)
            sets = collections.Counter(r.traits.key() for r in select(results, self.goal, top))
            fxs = {r.traits.key(): r.traits for r in results}
            todo = [fxs[k] for k, _ in sets.most_common() if k not in searched][:SEARCHES_PER_ROUND]
            if not todo:
                break
        return select(results, self.goal, top)


def spread(items, n):
    """At most n items, evenly spaced through the list."""
    if len(items) <= n:
        return items
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def select(results, goal, top):
    """One objective: the `top` best distinct weapon sets. Several: the whole Pareto frontier."""
    cheap = lambda r: (r.tons + r.hs_tons, r.traits.slots)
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


def report(mech, r, goal, hs_types, free, show_slots, show_traits, i):
    groups = collections.Counter(r.build.names)
    wl = ', '.join(f'{c}x {n} [{t} {s}]' for (t, s, n), c in sorted(groups.items()))
    head = ', '.join(f'{name} {v:.2f}' for name, v in zip(goal.objectives, r.scores))
    print(f'#{i}  {head}   {wl}')
    hs_desc = ' + '.join(f'{n} {HS_NAME[t]}' for t, n in zip(hs_types, r.hs_counts) if n) or 'no'
    print(f'     + {hs_desc} heat sinks -> cooling {r.cool:.2f}, capacity {r.cap:g};  weapons+ammo {r.tons:g} t, '
          f'total {r.tons + r.hs_tons:g}/{free:.2f} t, slots {r.ammo_slots + r.hs_slots}/{mech["slots"]}')
    if show_traits:
        print(f'     upgrades   {r.traits} [{r.traits.slots}/{mech["traitslots"]} slots]')
    if show_slots:
        print(f'     placement  {layout(mech, list(hs_types), r.hs_counts, r.placement, r.ammo_slots)}')
    if goal.uses_hp or show_traits:
        top = sum(mech['maxarmor'].values())
        print(f'     armor {r.armor:.0f}/{top:.0f} pts, structure {sum(mech["structurepts"].values()):.0f} pts'
              f' -> armor+structure {r.hp:.0f} after upgrades')
    d = time_to_overheat(r.build.hps, r.cool, r.cap)
    print(f'     alpha {r.build.alpha:.1f} dmg / {r.build.aheat:.1f} heat;  all-out DPS {r.build.dps:.2f}, '
          f'HPS {r.build.hps:.2f};  time to overheat {"∞" if math.isinf(d) else f"{d:.1f} s"}\n')


def main():
    T = upgrades.load()
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='goals:\n' + '\n'.join(f'  {g.name:10} {g.help}' for g in GOALS.values()) + '\n\n'
               + upgrades.help_table(T))
    ap.add_argument('mech')
    ap.add_argument('--goal', default='dps', choices=list(GOALS))
    ap.add_argument('--tech', default='IS', choices=['IS', 'Clan', 'all'])
    ap.add_argument('--tier', type=int, default=1, choices=range(0, 6), help='Inner Sphere weapon tier (Clan is always 6)')
    ap.add_argument('--armor', type=float, default=1.0,
                    help='minimum armor, as a fraction of max armor (spare tonnage also goes to armor)')
    ap.add_argument('--ammo-minutes', type=float, default=3)
    ap.add_argument('--top', type=int, default=5, help='builds listed for single-objective goals')
    ap.add_argument('--no-slots', action='store_true')
    ap.add_argument('--min-range', type=float, default=0, help='drop weapons with max range below this (m)')
    ap.add_argument('--exclude', default='', help='comma-separated weapon names to leave out')
    ap.add_argument('--heatsinks', default='mixed',
                    help='mixed | chassis | single | double | clan-double | comma list, e.g. single,double')
    ap.add_argument('--traits', nargs='?', const='auto', default=None, metavar='UPGRADES',
                    help='mech upgrades: bare --traits lets the optimiser choose them; a comma list of '
                         'mnemonics (below) fixes them; add ",auto" to fix some and let it choose the rest')
    a = ap.parse_args()
    M = model.mechs(); W, _ = model.weapons(a.tier)
    mech = next((m for m in M if a.mech in (m['key'], m['name'])), None)
    if not mech:
        sys.exit(f'unknown mech {a.mech}')
    try:
        fixed, auto = upgrades.parse(a.traits, T) if a.traits else ((), False)
    except ValueError as e:
        sys.exit(str(e))
    if sum(t.slots for t in fixed) > mech['traitslots']:
        sys.exit(f"the upgrades take {sum(t.slots for t in fixed)} slots; {mech['key']} has {mech['traitslots']}")
    keep = {'IS': ('InnerSphere', 'LosTech'), 'Clan': ('Clan',), 'all': ('InnerSphere', 'LosTech', 'Clan')}[a.tech]
    excl = {x.strip() for x in a.exclude.split(',') if x.strip()}
    fixed_fx = upgrades.Effects(fixed)   # only fixed upgrades change range: auto never picks range upgrades
    pool = [w for w in W if w['techbase'] in keep and w['name'] not in excl and
            model.with_quirks(w, fixed_fx.weapon_quirks(w['tag']))['maxrange'] >= a.min_range]
    try:
        hs_types = heatsink_types(a.heatsinks, mech['heatsink'])
    except KeyError as e:
        sys.exit(f'unknown heat sink type {e}; use single, double, clan-double, mixed or chassis')
    goal = GOALS[a.goal]
    opt = Optimiser(mech, pool, goal, hs_types, a.armor, a.ammo_minutes, not a.no_slots)
    chosen = opt.run(T, fixed, auto, a.top)
    print(f"{mech['name']}: {mech['tons']} t, base {mech['basetons']} t, {a.armor:.0%} armor -> {opt.free:.2f} t free; "
          f"heat cap {mech['heatcap']}, cooling {mech['cooling']}, chassis heat sinks {HS_NAME.get(mech['heatsink'])}, "
          f"{mech['slots']} equipment slots, {mech['traitslots']} upgrade slots; hardpoints {mech['hardpoints']}")
    print('heat sinks allowed: ' + ' + '.join(HS_NAME[t] for t in hs_types)
          + f";  equipment slots by location: {', '.join(f'{LOC_ABBR[l]} {n}' for l, n in mech['slotsbyloc'].items() if n)}"
          + f";  engine heat-sink slots: {mech.get('enginehs', 0)}")
    fallback = sorted(w['name'] for w in W if w['techbase'] != 'Clan' and w['tier'] != a.tier)
    up = ('none' if not a.traits else ', '.join(t.mnemonic for t in fixed) + (' + ' if fixed and auto else '')
          + ('chosen by the optimiser' if auto else ''))
    print(f'goal: {goal.name} ({goal.help}); tech: {a.tech}, IS weapons tier {a.tier}'
          + (f' (tier 1 for {fallback})' if fallback else '') + f', ammo for {a.ammo_minutes:g} min, '
          f'min range {a.min_range:g} m' + (f', excluding {sorted(excl)}' if excl else '') + f'; upgrades: {up}\n')
    for i, r in enumerate(chosen, 1):
        report(mech, r, goal, hs_types, opt.free, not a.no_slots, bool(a.traits), i)


if __name__ == '__main__':
    main()
