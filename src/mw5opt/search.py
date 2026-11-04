"""The pure-Python search behind the 'python' backend: a dynamic programme over hardpoints.

The state is (half tons, equipment slots); in each state the search drops the partial builds
dominated on the goal's `dims`. Each complete build then gets the heat-sink mixes its goal keeps (by default the one
that maximises `hs_key`).
With --traits auto the search alternates: search weapons with an upgrade set, choose the best upgrade
sets for the best REFIT_TOP weapon fits (every set when there are at most EXHAUSTIVE_MAX, else a Pareto
local search), then search again with the upgrade sets that came out best, until no new upgrade set
wins (at most ROUNDS rounds).

Other backends reuse `Optimiser` to score the builds they find (`metrics`, `refit`, `evaluate`), so every
backend reports through the same model.
"""
import collections

from . import model
from . import traits as upgrades
from .loadout import EMPTY, weapon_metrics, fits, hardpoint_slots, free_tonnage, add_weapon
from .heatsinks import heatsink_options
from .goals import Env, nondominated

# fill.complete sets ammo_extra ({weapon name: tons}) and armor_tons; tons and ammo_slots include
# the extra ammunition.
Result = collections.namedtuple('Result', 'scores build hs_counts cool cap tons ammo_slots hs_tons hs_slots '
                                          'placement traits armor hp ammo_extra armor_tons', defaults=(None, None))
ROUNDS = 4              # --traits auto: rounds of weapon search and upgrade choice
REFIT_TOP = 10          # --traits auto: weapon fits per round for which the search chooses upgrades (spread along a frontier)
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
        self.stats = collections.Counter()   # how the search chose upgrade sets: exhaustive / local search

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
        It tries every set of relevant upgrades within the budget when there are at most EXHAUSTIVE_MAX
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
