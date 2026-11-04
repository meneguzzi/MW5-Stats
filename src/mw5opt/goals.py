"""Optimisation goals for tools/optimize.py.

A goal tells the search four things:
  * dims        the Build fields the search may prune on, as (field, +1 to maximise | -1 to minimise);
                the search drops a partial build only when another build with the same tonnage and
                slots is at least as good on every one of them. List every field `score` depends on;
  * score       the objective values for a complete build in an Env (cooling, heat capacity and
                protection), or None when the build is unacceptable (e.g. its alpha would overheat);
  * hs_key      which value to maximise when choosing heat sinks for one weapon fit (default: all
                objectives in order);
  * keep        which heat-sink choices of one weapon fit to keep (default: the best by hs_key).
A goal with one objective ranks builds and lists the --top best; a goal with several lists the whole
Pareto frontier of its objectives.

To add a goal, subclass Goal, fill in the fields and `score`, and add an instance to GOALS. Every goal
also gets a '<name>+hp' variant (WithHP) that adds protection as one more objective.
"""
import math
from collections import namedtuple

from .loadout import sustained_dps, alpha_fireable

# The setting in which a goal scores a complete build: cooling rate, heat capacity, and protection
# (armor plus structure points, after upgrades).
Env = namedtuple('Env', 'cool cap hp')


def nondominated(items, keyfns):
    """Items not dominated on keyfns (all maximised); one item per identical key vector (the first)."""
    vecs = {}
    for it in items:
        vecs.setdefault(tuple(f(it) for f in keyfns), it)
    pts = sorted(vecs.items(), key=lambda kv: tuple(-x for x in kv[0]))
    if len(keyfns) == 1:
        return [pts[0][1]] if pts else []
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


class Goal:
    name = ''
    help = ''
    objectives = ()   # names of the values that score returns, all maximised
    dims = ()         # (Build field, +1|-1) used to prune partial builds
    uses_hp = False   # whether score reads env.hp (armor and structure upgrades matter)
    fill = True       # whether fill.py (--fill) then spends the spare tonnage of the chosen builds

    def score(self, b, env):
        raise NotImplementedError

    def hs_key(self, scores):
        return scores

    def keep(self, cands):
        """cands: (scores, (tons, slots), result) per heat-sink choice of one weapon fit.
        Default: the best by hs_key, then the fewest tons and slots."""
        if not cands:
            return []
        return [max(cands, key=lambda c: (tuple(self.hs_key(c[0])), -c[1][0], -c[1][1]))]


class Alpha(Goal):
    name = 'alpha'
    help = 'max damage of one volley of every weapon, with the volley heat below heat capacity'
    objectives = ('alpha',)
    dims = (('alpha', +1), ('aheat', -1))

    def score(self, b, env):
        return (b.alpha,) if alpha_fireable(b.aheat, env.cap) else None


class SustainedDPS(Goal):
    name = 'dps'
    help = 'max sustained DPS (all-out DPS x share of time the mech can fire)'
    objectives = ('sustained DPS',)
    dims = (('dps', +1), ('hps', -1))

    def score(self, b, env):
        return (sustained_dps(b.dps, b.hps, env.cool, env.cap),)


class AlphaDPSFrontier(Goal):
    name = 'pareto'
    help = ('every build on the alpha / sustained-DPS frontier; heat sinks maximise sustained DPS '
            'while the alpha stays fireable')
    objectives = ('alpha', 'sustained DPS')
    dims = (('dps', +1), ('hps', -1), ('alpha', +1), ('aheat', -1))

    def score(self, b, env):
        if not alpha_fireable(b.aheat, env.cap):
            return None
        return (b.alpha, sustained_dps(b.dps, b.hps, env.cool, env.cap))

    def hs_key(self, scores):
        return scores[1:]  # alpha does not depend on heat sinks once it is fireable


class WithHP(Goal):
    """A goal plus protection: armor and structure points, counting spare tonnage turned into armor
    (up to the maximum) and the armor and structure upgrades. Lists the Pareto frontier."""

    uses_hp = True
    fill = False      # protection is an objective: spare tonnage already goes to armor, and must stay there

    def __init__(self, base):
        self.base = base
        self.name = base.name + '+hp'
        self.help = f'frontier of {base.name} and protection (armor + structure points)'
        self.objectives = base.objectives + ('armor+structure',)
        self.dims = base.dims

    def score(self, b, env):
        s = self.base.score(b, env)
        return None if s is None else tuple(s) + (env.hp,)

    def keep(self, cands):
        # Heat sinks compete with armor for tonnage: keep the base goal's best choice at each heat-sink
        # tonnage, then the ones not beaten on every objective.
        by_tons = {}
        for c in cands:
            by_tons.setdefault(c[1][0], []).append(c)
        best = []
        for cs in by_tons.values():
            i = self.base.keep([(c[0][:-1], c[1], i) for i, c in enumerate(cs)])[0][2]
            best.append(cs[i])
        return nondominated(best, [(lambda c, i=i: c[0][i]) for i in range(len(self.objectives))])


_BASE = (Alpha(), SustainedDPS(), AlphaDPSFrontier())
GOALS = {g.name: g for g in _BASE + tuple(WithHP(g) for g in _BASE)}
