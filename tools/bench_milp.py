"""Benchmark the optimiser's solvers on a fixed set of problems.

  python -I tools/bench_milp.py [--solvers python,cbc,highs,cbc-cli] [--cases quick|slow|all]
                                [--repeat 3] [--out FILE.md]

Each case is a set of optimize.py options. For each case and solver, the benchmark solves the problem --repeat
times (a fresh backend each time), and the table reports the objective, the number of MILPs, the median and
fastest wall time, and, for the MILP solvers, the median split of that time into preparing the solver's
input, solving, reading the answer back, and the Python side (formulation and re-scoring).
All solvers must reach the same objective on a case; the table flags a difference with '!'.
The benchmark skips, with a note, any solver that cannot run here (missing packages or programs).
Run it in an environment with cylp and scipy (e.g. the mw5-stats conda environment) to include cbc and highs.
The game data comes from --data, MW5OPT_DATA or the user data folder, as for mw5-optimize.
"""
import argparse
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from mw5opt import model, backend, datadir
from mw5opt import traits as upgrades
from mw5opt.optimize import parser, make_problem

CASES = {
    'quick': [
        'MAD-4A --goal alpha',
        'MAD-4A --goal alpha --traits',
        'MAD-4A --goal dps --min-range 300',
        'AS7-K --goal alpha --traits',
        'AS7-K --goal dps',
        'TBR-PRIME --goal dps --tech Clan',
    ],
    'slow': [
        'MAD-4A --goal dps --min-range 300 --traits',
        'AS7-K --goal dps --traits',
    ],
}
CASES['all'] = CASES['quick'] + CASES['slow']


def run_once(solver, problem):
    b = backend.get(solver)
    t0 = time.perf_counter()
    results, _ = b.run(problem)
    wall = time.perf_counter() - t0
    stats = dict(getattr(b, 'stats', {}) or {})
    stats['wall'] = wall
    stats['objective'] = results[0].scores[0] if results else None
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--solvers', default='python,cbc,highs,cbc-cli')
    ap.add_argument('--cases', default='quick', choices=list(CASES))
    ap.add_argument('--repeat', type=int, default=3)
    ap.add_argument('--out', help='also write the table to this Markdown file')
    ap.add_argument('--data', help='game data folder')
    a = ap.parse_args()
    datadir.use(a.data)
    T, M = upgrades.load(), model.mechs()
    solvers, skipped = [], []
    for s in a.solvers.split(','):
        try:
            backend.get(s)
            solvers.append(s)
        except backend.BackendUnavailable as e:
            skipped.append(f'{s}: {e}')
    lines = [f'Python {sys.version.split()[0]}; {a.repeat} run(s) per case and solver; times in seconds '
             f'(median, with the fastest run in brackets).', '']
    lines += [f'Skipped {s}' for s in skipped] + ([''] if skipped else [])
    lines += ['| Case | Solver | Objective | MILPs | Wall | Input | Solve | Read | Python side |',
              '|---|---|---|---|---|---|---|---|---|']
    print('\n'.join(lines), flush=True)
    for case in CASES[a.cases]:
        opts = parser(T).parse_args(case.split() + ['--top', '1'])
        problem, _, _ = make_problem(opts, T, M)
        rows, objectives = [], {}
        for s in solvers:
            b = backend.get(s)
            if b.unsupported(problem):
                continue
            runs = [run_once(s, problem) for _ in range(a.repeat)]
            med = lambda k: statistics.median(r[k] for r in runs) if k in runs[0] else None
            objectives[s] = runs[0]['objective']
            fmt = lambda v: '' if v is None else f'{v:.2f}'
            rows.append([case, s, runs[0]['objective'], runs[0].get('milps', ''),
                         f"{med('wall'):.2f} [{min(r['wall'] for r in runs):.2f}]",
                         fmt(med('build')), fmt(med('solve')), fmt(med('read')), fmt(med('python'))])
        ref = next(iter(objectives.values()), None)
        for r in rows:
            same = ref is not None and r[2] is not None and abs(r[2] - ref) <= 1e-6 * max(1, abs(ref))
            r[2] = ('' if r[2] is None else f'{r[2]:.4f}') + ('' if same else ' !')
            line = '| ' + ' | '.join(str(x) for x in r) + ' |'
            lines.append(line)
            print(line, flush=True)
    if a.out:
        with open(a.out, 'w') as f:
            f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
