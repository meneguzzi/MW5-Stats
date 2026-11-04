"""Mixed-integer programming backend: the loadout problem as a solver-neutral linear model.

LinearModel collects variables and constraints; an adapter module solves it (ADAPTERS):
  cbc      milp_cylp     COIN-OR Cbc through cylp (extra 'cbc');
  highs    milp_scipy    HiGHS through scipy.optimize.milp (extra 'highs');
  cbc-cli  milp_cbc_cli  the cbc program, given the model as an MPS file (standard library; cbc on PATH).
Another MILP solver only needs an adapter module with
    solve(model, objective, maximize=True, timing=None) -> (values, objective value) | None,
which adds the seconds it spends to timing['build'] (preparing the solver's input), timing['solve']
and timing['read'] (reading the answer back) when the caller passes timing.
The Python model (search.Optimiser.refit) re-scores every build the solver returns, and a build
that scores lower than the solver predicted raises an error, so a modelling mistake cannot pass silently.

The formulation (`Formulation`), for one mech, weapon pool and set of candidate upgrades K:
  * n[g, w, S]  integer: weapons w in hardpoint group g = (type, size), with S the subset of w's cycling
                upgrades (cooldown, laser duration) in force. Weapon metrics depend on S nonlinearly (cycle
                time, ammunition), so each S is a separate column, allowed only when y[sig, S] = 1;
  * u[k]        binary: upgrade k fitted (fixed upgrades have u = 1), within the mech's upgrade slots;
  * y[sig, S]   binary: the build fits exactly the upgrades S of w's cycling upgrades;
  * damage and heat upgrades scale a weapon's damage or heat linearly (they add to its tier quirk), so
    DPS = DPS0 + sum_k a_k * u_k * B_k, with B_k the base DPS of the weapons k covers divided by
    (1 + tier quirk); an exact linearisation replaces each u_k * B_k (binary times bounded continuous);
  * heat sinks: integer counts per type, placed in engine slots and whole in locations (as
    heatsinks.place_heatsinks), sharing tonnage and general slots with weapons and ammunition.

Goals:
  * alpha: one MILP. Maximise alpha subject to volley heat <= capacity - ALPHA_EPS, with heat sinks and
    heat-containment upgrades as variables.
  * dps: sustained DPS S = D C (cap - 3) / (cap H - 3 C) when H > C, else D, which is not linear. For
    each heat-sink mix (search's heat-sink options) and set of heat-capacity and cooling upgrades, C and
    cap are constants, and some build has S > lam exactly when
        max t  s.t.  t <= D - lam,  t <= D - lam (cap H - 3 C) / (C (cap - 3))
    is positive. Starting from lam = 0, every positive answer is a better build: lam rises to its score
    and the solver solves the same configuration again, until the answer is <= 0
    (Dinkelbach's method with the incumbent carried across configurations).
"""
import collections
import itertools
import importlib
import math
import time

from . import traits as upgrades
from .backend import Backend, BackendUnavailable
from .search import Optimiser, Result, select
from .loadout import EMPTY, Build, fits, hardpoint_slots
from .heatsinks import HS
from . import model

INF = math.inf
ADAPTERS = {
    'cbc': ('milp_cylp', "needs cylp: pip install 'mw5opt[cbc]' (or the conda environment in environment.yml)"),
    'highs': ('milp_scipy', "needs scipy: pip install 'mw5opt[highs]'"),
    'cbc-cli': ('milp_cbc_cli', 'needs the cbc program on PATH (e.g. brew install cbc, apt install coinor-cbc)'),
}
ALPHA_EPS = 1e-4     # alpha goal: volley heat must stay this far below capacity (the model says <)
TOL = 1e-6           # dps goal: an improvement must exceed this
TIE = 1e-4           # alpha goal: objective penalty per upgrade slot, to break ties


class LinearModel:
    """Variables (bounds, integrality) and constraints lo <= sum(coef * var) <= hi; expressions are
    dicts {variable index: coefficient}."""

    def __init__(self):
        self.names, self.lb, self.ub, self.integer, self.rows = [], [], [], [], []

    def var(self, name, lb=0.0, ub=INF, integer=False):
        self.names.append(name); self.lb.append(lb); self.ub.append(ub); self.integer.append(integer)
        return len(self.names) - 1

    def binary(self, name):
        return self.var(name, 0, 1, True)

    def add(self, expr, lo=-INF, hi=INF):
        self.rows.append(({v: c for v, c in expr.items() if c}, lo, hi))

    def coo(self):
        """The constraint matrix as (values, row indices, column indices)."""
        data, ri, ci = [], [], []
        for r, (coefs, _, _) in enumerate(self.rows):
            for v, c in coefs.items():
                data.append(c); ri.append(r); ci.append(v)
        return data, ri, ci

    def copy(self):
        m = LinearModel()
        m.names, m.lb, m.ub, m.integer, m.rows = (list(self.names), list(self.lb), list(self.ub),
                                                  list(self.integer), list(self.rows))
        return m

    def product(self, u, expr, upper, name):
        """A variable equal to u * expr, for binary u and 0 <= expr <= upper (exact linearisation)."""
        z = self.var(name, 0, upper)
        self.add({z: 1, u: -upper}, hi=0)                         # z <= upper * u
        self.add(plus({z: 1}, expr, -1), hi=0)                    # z <= expr
        self.add(plus({z: 1, u: -upper}, expr, -1), lo=-upper)    # z >= expr - upper * (1 - u)
        return z


def plus(a, b, k=1.0):
    """a + k * b for expressions."""
    out = dict(a)
    for v, c in b.items():
        out[v] = out.get(v, 0.0) + k * c
    return out


def value(expr, x):
    return sum(c * x[v] for v, c in expr.items())


def subsets(items):
    return itertools.chain.from_iterable(itertools.combinations(items, r) for r in range(len(items) + 1))


def fields(t):
    return {f for fs, _, _ in t.quirks for f in fs}


class Formulation:
    """The MILP of one problem with candidate upgrades K (see the module docstring)."""

    def __init__(self, opt, p, K):
        self.opt, self.p, self.K = opt, p, K
        mech = p.mech
        m = self.m = LinearModel()
        self.u = {t.mnemonic: m.binary('u_' + t.mnemonic) for t in K}
        for t in p.fixed:
            m.lb[self.u[t.mnemonic]] = 1
        if K:
            m.add({self.u[t.mnemonic]: t.slots for t in K}, hi=mech['traitslots'])
        groups = collections.Counter(hardpoint_slots(mech))
        cycling = [t for t in K if fields(t) & {'cd', 'dur'}]
        self.items = []                      # (variable, group, weapon, cycling subset S, metrics)
        ys = {}
        for w in p.pool:
            gs = [g for g in groups if fits(w, *g)]
            if not gs:
                continue
            R = tuple(t for t in cycling if any(upgrades.covers(tags, w['tag']) for _, _, tags in t.quirks))
            for S in subsets(R):
                if sum(t.slots for t in S) > mech['traitslots']:
                    continue
                met = opt.metrics(w, upgrades.Effects(S))
                y = None
                if R:
                    key = (tuple(t.mnemonic for t in R), tuple(t.mnemonic for t in S))
                    y = ys.get(key)
                    if y is None:
                        y = ys[key] = m.binary('y_' + '+'.join(key[1]) + '|' + '+'.join(key[0]))
                        for t in R:
                            if t in S:
                                m.add({y: 1, self.u[t.mnemonic]: -1}, hi=0)    # y <= u
                            else:
                                m.add({y: 1, self.u[t.mnemonic]: 1}, hi=1)     # y <= 1 - u
                cols = []
                for g in gs:
                    v = m.var(f"n_{g[0]}{g[1]}_{w['name']}_{'+'.join(t.mnemonic for t in S)}", 0, groups[g], True)
                    cols.append(v)
                    self.items.append((v, g, w, S, met))
                if y is not None:
                    m.add(plus({v: 1 for v in cols}, {y: -sum(groups[g] for g in gs)}), hi=0)
        for g, c in groups.items():
            m.add({v: 1 for v, gg, *_ in self.items if gg == g}, hi=c)
        self.tons = {v: met['tons'] + met['ammo'] for v, _, _, _, met in self.items}
        self.aslots = {v: met['aslots'] for v, _, _, _, met in self.items}
        self.groups = groups

    def scaled(self, field, quirk):
        """sum of a weapon quantity over the build after damage or heat upgrades: base[field] * (1 +
        tier quirk + upgrade quirks) / (1 + tier quirk), linearised per upgrade."""
        m = self.m
        expr = {v: met[field] for v, _, _, _, met in self.items}
        for t in self.K:
            for fs, val, tags in t.quirks:
                if quirk not in fs:
                    continue
                cov = {v: met[field] / (1 + w['_q'].get(quirk, 0)) for v, _, w, _, met in self.items
                       if upgrades.covers(tags, w['tag'])}
                if not cov:
                    continue
                upper = sum(c * max((cov[v] for v, gg, *_ in self.items if gg == g and v in cov), default=0)
                            for g, c in self.groups.items())
                z = m.product(self.u[t.mnemonic], cov, upper, f'z_{t.mnemonic}_{field}')
                expr = plus(expr, {z: val})
        return expr

    def heatsinks(self):
        """Integer heat-sink counts per type, placed as heatsinks.place_heatsinks does: engine slots first
        (any type, one per slot), multi-slot types whole inside one location, single-slot types in any
        general slot. Returns (counts by type, tons expression, general-slot expression)."""
        m, p = self.m, self.p
        mech = p.mech
        h = {t: m.var('hs_' + t, 0, int(self.opt.free + 1e-9), True) for t in p.hs_types}
        tons = {v: 1 for v in h.values()}
        if not p.use_slots:
            return h, tons, {}
        n_engine = mech.get('enginehs', 0)
        e = {t: m.var('eng_' + t, 0, n_engine, True) for t in p.hs_types}
        m.add({v: 1 for v in e.values()}, hi=n_engine)
        general, per_loc = {}, collections.defaultdict(dict)
        for t in p.hs_types:
            size = HS[t][2]
            m.add({e[t]: 1, h[t]: -1}, hi=0)                                   # engine <= count
            if size == 1:
                general = plus(general, {h[t]: 1, e[t]: -1})
                continue
            locs = {l: m.var(f'loc_{t}_{l}', 0, n // size, True) for l, n in mech['slotsbyloc'].items() if n >= size}
            m.add(plus({h[t]: 1, e[t]: -1}, {v: 1 for v in locs.values()}, -1), lo=0, hi=0)   # rest in locations
            general = plus(general, {v: size for v in locs.values()})
            for l, v in locs.items():
                per_loc[l][v] = size
        for l, row in per_loc.items():
            m.add(row, hi=mech['slotsbyloc'][l])
        return h, tons, general

    def build(self, x):
        """(weapon names as Build.names, upgrades fitted) of a solution x."""
        names = []
        for v, g, w, S, met in self.items:
            names += [(g[0], g[1], w['name'])] * int(round(x[v]))
        fitted = tuple(t for t in self.K if x[self.u[t.mnemonic]] > 0.5)
        return tuple(sorted(names)), fitted


class MilpBackend(Backend):
    def __init__(self, solver):
        self.name = solver
        module, hint = ADAPTERS[solver]
        try:
            self.adapter = importlib.import_module('.' + module, __package__)
        except ImportError as e:
            raise BackendUnavailable(f'{e}; this solver {hint}') from e
        self.solves = 0
        self.timing = collections.Counter()   # seconds in the adapter: build, solve, read
        self.stats = {}

    def unsupported(self, p):
        if p.goal.name not in ('alpha', 'dps'):
            return f'goal {p.goal.name} is not implemented for this solver yet (alpha and dps are)'
        return None

    def solve(self, m, objective):
        self.solves += 1
        return self.adapter.solve(m, objective, maximize=True, timing=self.timing)

    def run(self, p):
        t0 = time.time()
        opt = Optimiser(p.mech, p.pool, p.goal, p.hs_types, p.armor_frac, p.ammo_minutes, p.use_slots)
        K = list(p.fixed)
        if p.auto:
            K += upgrades.relevant(p.traits, p.fixed, {w['tag'] for w in p.pool}, False)
        f = Formulation(opt, p, K)
        best = self.alpha(opt, f) if p.goal.name == 'alpha' else self.dps(opt, f)
        total = time.time() - t0
        tm = self.timing
        self.stats = {'milps': self.solves, 'variables': len(f.m.names), 'constraints': len(f.m.rows),
                      'total': total, 'build': tm['build'], 'solve': tm['solve'], 'read': tm['read'],
                      'python': total - tm['build'] - tm['solve'] - tm['read'],
                      'objective': best.scores[0] if best else None}
        notes = [f"{self.solves} MILPs, {len(f.m.names)} variables, {len(f.m.rows)} constraints, {total:.1f} s "
                 f"(solver input {tm['build']:.1f} s, solving {tm['solve']:.1f} s, reading {tm['read']:.1f} s, "
                 f"formulation and re-scoring {self.stats['python']:.1f} s); lists only the optimum (--top ignored)"]
        return ([best] if best else []), notes

    def rescore(self, opt, f, x, predicted):
        names, fitted = f.build(x)
        r = Result(None, Build(0, 0, 0, 0, names), *[None] * 8, upgrades.Effects(()), None, None)
        rs = select(opt.refit(r, upgrades.Effects(fitted)), opt.goal, 1)
        if not rs or rs[0].scores[0] < predicted - 1e-6 * max(1, abs(predicted)):
            got = rs[0].scores[0] if rs else None
            raise RuntimeError(f'MILP model mismatch: solver predicted {predicted:.6f}, Python model gives {got} '
                               f'for {names} with {[t.mnemonic for t in fitted]}')
        return rs[0]

    def alpha(self, opt, f):
        m = f.m
        A = f.scaled('dmg', 'dmg')
        AH = f.scaled('heat', 'heat')
        h, hs_tons, hs_general = f.heatsinks()
        mech = f.p.mech
        m.add(plus(f.tons, hs_tons), hi=opt.free + 1e-9)
        if f.p.use_slots:
            m.add(plus({v: c for v, c in f.aslots.items()}, hs_general), hi=mech['slots'])
        cap0 = m.var('cap0', 0, mech['heatcap'] + sum(HS[t][1] for t in h) * opt.free)
        m.add(plus({cap0: 1}, {v: HS[t][1] for t, v in h.items()}, -1), lo=mech['heatcap'], hi=mech['heatcap'])
        cap = {cap0: 1}
        for t in f.K:
            if t.mech.get('cap'):
                z = m.product(f.u[t.mnemonic], {cap0: 1}, m.ub[cap0], f'zcap_{t.mnemonic}')
                cap = plus(cap, {z: t.mech['cap']})
        m.add(plus(AH, cap, -1), hi=-ALPHA_EPS)
        # ties: fewer upgrade slots (the penalty is far below any difference in alpha)
        sol = self.solve(m, plus(A, {f.u[t.mnemonic]: t.slots for t in f.K}, -TIE))
        if sol is None:
            return None
        x, _ = sol
        return self.rescore(opt, f, x, value(A, x))

    def dps(self, opt, f):
        """Sustained DPS. Every heat-sink type gives cooling = 0.1 x capacity, so cooling and capacity
        depend only on the total heat-sink capacity q (an integer, written in binary). With the
        heat-capacity and cooling upgrades of one combination fixed, C = a0 + a1 q and cap = b0 + b1 q,
        and S > lam exactly when t > 0 at the optimum of
            max t  s.t.  t <= D - lam,  K0 t <= k(q) D - lam (cap H - 3 C),  k(q) = C (cap - 3) > 0,
        for any constant K0 > 0. Exact linearisations through q's bits replace the products q D, q^2 D and q H."""
        m, mech, p = f.m, f.p.mech, f.p
        assert all(abs(c - 0.1 * ca) < 1e-12 for c, ca, _ in HS.values()), 'cooling must be 0.1 x capacity'
        D = f.scaled('dps', 'dmg')
        H = f.scaled('hps', 'heat')
        h, hs_tons, hs_general = f.heatsinks()
        m.add(plus(f.tons, hs_tons), hi=opt.free + 1e-9)
        if p.use_slots:
            m.add(plus(f.aslots, hs_general), hi=mech['slots'])
        qmax = sum(HS[t][1] for t in h) * int(opt.free + 1e-9)
        bits = [m.binary(f'q{i}') for i in range(max(1, qmax.bit_length()))]
        m.add(plus({b: 2 ** i for i, b in enumerate(bits)}, {v: HS[t][1] for t, v in h.items()}, -1), lo=0, hi=0)
        Dmax = sum(c * max((met['dps'] * 1.5 for v, gg, _, _, met in f.items if gg == g), default=0)
                   for g, c in f.groups.items())
        Hmax = sum(c * max((met['hps'] * 1.5 for v, gg, _, _, met in f.items if gg == g), default=0)
                   for g, c in f.groups.items())
        zD = [m.product(b, D, Dmax, f'zD{i}') for i, b in enumerate(bits)]                  # b_i D
        zH = [m.product(b, H, Hmax, f'zH{i}') for i, b in enumerate(bits)]                  # b_i H
        qD = {z: 2 ** i for i, z in enumerate(zD)}
        qH = {z: 2 ** i for i, z in enumerate(zH)}
        q2D = {z: 4 ** i for i, z in enumerate(zD)}                                          # b_i^2 = b_i
        for i, j in itertools.combinations(range(len(bits)), 2):
            bij = m.binary(f'q{i}q{j}')
            m.add({bij: 1, bits[i]: -1}, hi=0); m.add({bij: 1, bits[j]: -1}, hi=0)
            m.add({bij: 1, bits[i]: -1, bits[j]: -1}, lo=-1)
            q2D[m.product(bij, D, Dmax, f'zD{i}{j}')] = 2 * 2 ** (i + j)
        q = {b: 2 ** i for i, b in enumerate(bits)}
        t_var = m.var('t', -1e6, 1e6)
        capcool = [t for t in f.K if t.mech.get('cap') or t.mech.get('cool')]
        fixed = {t.mnemonic for t in p.fixed}
        combos = [S for S in subsets(capcool) if all(t in S for t in capcool if t.mnemonic in fixed)]
        lam, best = 0.0, None
        for S in combos:
            kcool = 1 + sum(t.mech.get('cool', 0) for t in S); kcap = 1 + sum(t.mech.get('cap', 0) for t in S)
            a0, a1 = mech['cooling'] * kcool, 0.1 * kcool          # C = a0 + a1 q
            b0, b1 = mech['heatcap'] * kcap, kcap                   # cap = b0 + b1 q
            g0, g1, g2 = a0 * (b0 - 3), a0 * b1 + a1 * (b0 - 3), a1 * b1   # k(q) = g0 + g1 q + g2 q^2
            K0 = g0 + g1 * qmax / 2 + g2 * (qmax / 2) ** 2
            mc = m.copy()
            for t in capcool:
                mc.lb[f.u[t.mnemonic]] = mc.ub[f.u[t.mnemonic]] = 1 if t in S else 0
            while True:
                mm = mc.copy()
                mm.add(plus({t_var: 1}, D, -1), hi=-lam)                                   # t <= D - lam
                # K0 t - [g0 D + g1 qD + g2 q2D - lam (b0 H + b1 qH) + 3 lam (a0 + a1 q)] <= 0
                e = plus(plus(plus({}, D, g0), qD, g1), q2D, g2)
                e = plus(plus(plus(e, H, -lam * b0), qH, -lam * b1), q, 3 * lam * a1)
                mm.add(plus({t_var: K0}, e, -1), hi=3 * lam * a0)
                sol = self.solve(mm, {t_var: 1})
                if sol is None or sol[1] <= TOL:
                    break
                x = sol[0]
                d, hh, qq = value(D, x), value(H, x), value(q, x)
                C, cap = a0 + a1 * qq, b0 + b1 * qq
                predicted = d if hh <= C else d * C * (cap - 3) / (cap * hh - 3 * C)
                r = self.rescore(opt, f, x, predicted)
                if r.scores[0] <= lam + TOL:
                    break
                lam, best = r.scores[0], r
        return best
