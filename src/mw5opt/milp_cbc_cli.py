"""Solves a milp.LinearModel with the cbc program (COIN-OR Cbc), passing the model as a free-format MPS file.

Standard library only: needs `cbc` on PATH (e.g. brew install cbc). The files go to a temporary folder
(tempfile, which honours TMPDIR) that solve removes afterwards.
Adapters share one interface; see milp.py's docstring.
"""
import math
import os
import shutil
import subprocess
import tempfile
import time

CBC = shutil.which('cbc')
if CBC is None:
    raise ImportError('the cbc program was not found on PATH')


def _num(x):
    return repr(float(x))


def write_mps(lm, objective, sign, path):
    """Free MPS: rows r<i>, columns c<i>, integer columns between MARKER lines, explicit bounds."""
    cols = [[] for _ in lm.names]
    for r, (coefs, _, _) in enumerate(lm.rows):
        for v, c in coefs.items():
            cols[v].append((r, c))
    rhs, ranges, kinds = [], [], []
    for r, (_, lo, hi) in enumerate(lm.rows):
        if lo == hi:
            kinds.append('E'); rhs.append((r, hi))
        elif math.isinf(lo):
            kinds.append('L'); rhs.append((r, hi))
        elif math.isinf(hi):
            kinds.append('G'); rhs.append((r, lo))
        else:                                       # lo <= row <= hi: G row with range hi - lo
            kinds.append('G'); rhs.append((r, lo)); ranges.append((r, hi - lo))
    out = ['NAME mw5', 'ROWS', ' N obj'] + [f' {k} r{r}' for r, k in enumerate(kinds)] + ['COLUMNS']
    in_int = False
    for v, entries in enumerate(cols):
        if lm.integer[v] != in_int:
            out.append(f" M{v} 'MARKER' '{'INTORG' if lm.integer[v] else 'INTEND'}'")
            in_int = lm.integer[v]
        out.append(f' c{v} obj {_num(sign * objective.get(v, 0.0))}')
        out += [f' c{v} r{r} {_num(c)}' for r, c in entries]
    if in_int:
        out.append(" Mend 'MARKER' 'INTEND'")
    out.append('RHS')
    out += [f' rhs r{r} {_num(b)}' for r, b in rhs if b]
    if ranges:
        out.append('RANGES')
        out += [f' rng r{r} {_num(b)}' for r, b in ranges]
    out.append('BOUNDS')
    for v in range(len(lm.names)):
        lo, hi = lm.lb[v], lm.ub[v]
        if math.isinf(lo) and math.isinf(hi):
            out.append(f' FR bnd c{v}'); continue
        out.append(f' MI bnd c{v}' if math.isinf(lo) else f' LO bnd c{v} {_num(lo)}')
        out.append(f' PL bnd c{v}' if math.isinf(hi) else f' UP bnd c{v} {_num(hi)}')
    out.append('ENDATA')
    with open(path, 'w') as f:
        f.write('\n'.join(out) + '\n')


def solve(lm, objective, maximize=True, timing=None):
    """(values of every variable, objective value) at an optimum, or None when infeasible or not solved."""
    sign = -1.0 if maximize else 1.0               # cbc minimises
    with tempfile.TemporaryDirectory(prefix='mw5-cbc-') as tmp:
        mps, sol = os.path.join(tmp, 'model.mps'), os.path.join(tmp, 'model.sol')
        t0 = time.perf_counter()
        write_mps(lm, objective, sign, mps)
        t1 = time.perf_counter()
        subprocess.run([CBC, mps, 'solve', 'solu', sol], check=True, capture_output=True)
        t2 = time.perf_counter()
        out = None
        with open(sol) as f:
            head = f.readline()
            if head.startswith('Optimal'):
                values = [0.0] * len(lm.names)
                for line in f:
                    parts = line.replace('**', ' ').split()
                    if len(parts) >= 3 and parts[1].startswith('c'):
                        values[int(parts[1][1:])] = float(parts[2])
                out = values, sign * float(head.split('objective value')[1])
        if timing is not None:
            timing['build'] += t1 - t0; timing['solve'] += t2 - t1; timing['read'] += time.perf_counter() - t2
    return out
