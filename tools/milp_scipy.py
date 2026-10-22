"""milp.LinearModel solved with HiGHS through scipy.optimize.milp (needs the mw5-stats conda environment).

Adapters share one interface; see milp.py's docstring.
"""
import time

import numpy as np
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, milp


def solve(lm, objective, maximize=True, timing=None):
    """(values of every variable, objective value) at an optimum, or None when infeasible or not solved."""
    t0 = time.perf_counter()
    n = len(lm.names)
    sign = -1.0 if maximize else 1.0               # milp minimises
    c = np.zeros(n)
    for v, k in objective.items():
        c[v] = sign * k
    constraints = ()
    if lm.rows:
        data, ri, ci = lm.coo()
        A = sp.csr_array((data, (ri, ci)), shape=(len(lm.rows), n))
        constraints = LinearConstraint(A, np.array([r[1] for r in lm.rows]), np.array([r[2] for r in lm.rows]))
    integrality = np.array(lm.integer, dtype=int)
    bounds = Bounds(np.array(lm.lb, dtype=float), np.array(lm.ub, dtype=float))
    t1 = time.perf_counter()
    res = milp(c, constraints=constraints, integrality=integrality, bounds=bounds)
    t2 = time.perf_counter()
    out = None
    if res.status == 0 and res.x is not None:
        out = [float(v) for v in res.x], sign * res.fun
    if timing is not None:
        timing['build'] += t1 - t0; timing['solve'] += t2 - t1; timing['read'] += time.perf_counter() - t2
    return out
