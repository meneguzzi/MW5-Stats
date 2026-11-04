"""milp.LinearModel solved with COIN-OR Cbc through cylp (extra 'cbc': pip install 'mw5opt[cbc]').

Adapters share one interface; see milp.py's docstring.
"""
import time

import numpy as np
import scipy.sparse as sp
from cylp.cy import CyClpSimplex
from cylp.py.modeling.CyLPModel import CyLPModel, CyLPArray


def solve(lm, objective, maximize=True, timing=None):
    """(values of every variable, objective value) at an optimum, or None when infeasible or not solved.
    lm: milp.LinearModel; objective: {variable index: coefficient}."""
    t0 = time.perf_counter()
    n = len(lm.names)
    m = CyLPModel()
    sign = -1.0 if maximize else 1.0               # Cbc minimises
    data, ri, ci = lm.coo()
    A = sp.csc_matrix((data, (ri, ci)), shape=(len(lm.rows), n))
    blocks, expr, obj = [], None, None             # blocks: (cylp variable name, model indices)
    for name, integer in (('i', True), ('c', False)):
        idx = [v for v in range(n) if lm.integer[v] == integer]
        if not idx:
            continue
        x = m.addVariable(name, len(idx), isInt=integer)
        m += CyLPArray([lm.lb[v] for v in idx]) <= x <= CyLPArray([lm.ub[v] for v in idx])
        blocks.append((name, idx))
        if lm.rows:
            term = A[:, idx].tocsr() @ x
            expr = term if expr is None else expr + term
        c = CyLPArray([sign * objective.get(v, 0.0) for v in idx]) @ x
        obj = c if obj is None else obj + c
    if lm.rows:
        m += CyLPArray([r[1] for r in lm.rows]) <= expr <= CyLPArray([r[2] for r in lm.rows])
    m.objective = obj
    cbc = CyClpSimplex(m).getCbcModel()
    cbc.logLevel = 0
    t1 = time.perf_counter()
    cbc.solve()
    t2 = time.perf_counter()
    out = None
    if cbc.status == 'solution':
        values = [0.0] * n
        for name, idx in blocks:
            for v, val in zip(idx, np.atleast_1d(cbc.primalVariableSolution[name])):
                values[v] = float(val)
        out = values, sign * cbc.objectiveValue
    if timing is not None:
        timing['build'] += t1 - t0; timing['solve'] += t2 - t1; timing['read'] += time.perf_counter() - t2
    return out
