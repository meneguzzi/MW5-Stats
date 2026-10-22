"""milp.LinearModel solved with COIN-OR Cbc through cylp (needs the mw5-stats conda environment).

An adapter for another MILP solver only needs the same `solve` function.
"""
import numpy as np
import scipy.sparse as sp
from cylp.cy import CyClpSimplex
from cylp.py.modeling.CyLPModel import CyLPModel, CyLPArray


def solve(lm, objective, maximize=True):
    """(values of every variable, objective value) at an optimum, or None when infeasible or not solved.
    lm: milp.LinearModel; objective: {variable index: coefficient}."""
    n = len(lm.names)
    m = CyLPModel()
    blocks = []                                    # (cylp variable block, model indices)
    for name, integer in (('i', True), ('c', False)):
        idx = [v for v in range(n) if lm.integer[v] == integer]
        if not idx:
            continue
        x = m.addVariable(name, len(idx), isInt=integer)
        m += CyLPArray([lm.lb[v] for v in idx]) <= x <= CyLPArray([lm.ub[v] for v in idx])
        blocks.append((name, x, idx))
    rows = lm.rows
    expr, obj = None, None
    sign = -1.0 if maximize else 1.0               # Cbc minimises
    for name, x, idx in blocks:
        col = {v: j for j, v in enumerate(idx)}
        data, ri, ci = [], [], []
        for r, (coefs, _, _) in enumerate(rows):
            for v, c in coefs.items():
                if v in col:
                    data.append(c); ri.append(r); ci.append(col[v])
        term = sp.csr_matrix((data, (ri, ci)), shape=(len(rows), len(idx))) @ x
        expr = term if expr is None else expr + term
        c = CyLPArray([sign * objective.get(v, 0.0) for v in idx]) @ x
        obj = c if obj is None else obj + c
    if rows:
        m += CyLPArray([r[1] for r in rows]) <= expr <= CyLPArray([r[2] for r in rows])
    m.objective = obj
    cbc = CyClpSimplex(m).getCbcModel()
    cbc.logLevel = 0
    cbc.solve()
    if cbc.status != 'solution':
        return None
    values = [0.0] * n
    for name, x, idx in blocks:
        for v, val in zip(idx, np.atleast_1d(cbc.primalVariableSolution[name])):
            values[v] = float(val)
    return values, sign * cbc.objectiveValue
