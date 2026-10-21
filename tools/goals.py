"""Optimisation goals for tools/optimize.py.

A goal tells the search three things:
  * dims        the Build fields the search may prune on, as (field, +1 to maximise | -1 to minimise);
                a partial build is dropped only when another build with the same tonnage and slots
                is at least as good on every one of them. List every field `score` depends on;
  * score       the objective values for a complete build with given cooling and heat capacity,
                or None when the build is unacceptable (e.g. its alpha would overheat);
  * hs_key      which value to maximise when choosing heat sinks for one weapon fit (default: all
                objectives in order).
A goal with one objective ranks builds and lists the --top best; a goal with several lists the whole
Pareto frontier of its objectives.

To add a goal, subclass Goal, fill in the fields and `score`, and add an instance to GOALS.
"""
from loadout import sustained_dps, alpha_fireable


class Goal:
    name = ''
    help = ''
    objectives = ()   # names of the values returned by score, all maximised
    dims = ()         # (Build field, +1|-1) used to prune partial builds

    def score(self, b, cool, cap):
        raise NotImplementedError

    def hs_key(self, scores):
        return scores


class Alpha(Goal):
    name = 'alpha'
    help = 'max damage of one volley of every weapon, with the volley heat below heat capacity'
    objectives = ('alpha',)
    dims = (('alpha', +1), ('aheat', -1))

    def score(self, b, cool, cap):
        return (b.alpha,) if alpha_fireable(b.aheat, cap) else None


class SustainedDPS(Goal):
    name = 'dps'
    help = "max MechBuilder 'Sustained DPS' (all-out DPS x share of time spent firing)"
    objectives = ('sustained DPS',)
    dims = (('dps', +1), ('hps', -1))

    def score(self, b, cool, cap):
        return (sustained_dps(b.dps, b.hps, cool, cap),)


class AlphaDPSFrontier(Goal):
    name = 'pareto'
    help = ('every build on the alpha / sustained-DPS frontier; heat sinks maximise sustained DPS '
            'while the alpha stays fireable')
    objectives = ('alpha', 'sustained DPS')
    dims = (('dps', +1), ('hps', -1), ('alpha', +1), ('aheat', -1))

    def score(self, b, cool, cap):
        if not alpha_fireable(b.aheat, cap):
            return None
        return (b.alpha, sustained_dps(b.dps, b.hps, cool, cap))

    def hs_key(self, scores):
        return scores[1:]  # alpha does not depend on heat sinks once it is fireable


GOALS = {g.name: g for g in (Alpha(), SustainedDPS(), AlphaDPSFrontier())}
