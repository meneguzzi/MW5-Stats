"""Optimisation backends: interchangeable solvers behind one interface.

A backend takes a Problem and returns (results, notes). The pure-Python model (search.Optimiser) scores the
search.Result records in the results, so every backend reports through the same code and the same
numbers; the notes are lines for the user (e.g. solver statistics).

  python  the dynamic programme in search.py: standard library only, every goal.
  cbc     mixed-integer programming (milp.py) with COIN-OR Cbc through cylp: goals alpha and dps;
          needs the extra 'cbc' (pip install 'mw5opt[cbc]').
  highs   the same formulation with HiGHS through scipy.optimize.milp; needs the extra 'highs'.
  cbc-cli the same formulation with the cbc program, given an MPS file (standard library; cbc on PATH).

To add a backend, subclass Backend and register a factory in BACKENDS (with a line in HELP). A backend
that needs extra packages imports them in its own module, which BACKENDS loads only when the user chooses
that backend, so the other backends keep working without those packages.
"""
import collections
import importlib

# traits: every upgrade (traits.load()); fixed: the upgrades the user fixed; auto: whether the backend
# chooses further upgrades within the mech's upgrade slots.
Problem = collections.namedtuple('Problem', 'mech pool goal hs_types armor_frac ammo_minutes use_slots '
                                            'traits fixed auto top')


class BackendUnavailable(Exception):
    """The backend cannot run here (missing packages) or cannot solve this problem."""


class Backend:
    name = ''

    def unsupported(self, problem):
        """None when this backend can solve the problem, else the reason it cannot."""
        return None

    def run(self, problem):
        """(results, notes) for the problem."""
        raise NotImplementedError


class PythonBackend(Backend):
    name = 'python'

    def run(self, p):
        from .search import Optimiser
        opt = Optimiser(p.mech, p.pool, p.goal, p.hs_types, p.armor_frac, p.ammo_minutes, p.use_slots)
        results = opt.run(p.traits, p.fixed, p.auto, p.top)
        notes = []
        if opt.stats:
            notes.append('upgrade sets chosen by ' + ', '.join(f'{k} search ({n} fits)' for k, n in opt.stats.items()))
        return results, notes


def _lazy(module, cls, *args):
    def make():
        return getattr(importlib.import_module('.' + module, __package__), cls)(*args)
    return make


BACKENDS = {
    'python': PythonBackend,
    'cbc': _lazy('milp', 'MilpBackend', 'cbc'),
    'highs': _lazy('milp', 'MilpBackend', 'highs'),
    'cbc-cli': _lazy('milp', 'MilpBackend', 'cbc-cli'),
}
HELP = {
    'python': 'dynamic programme in pure Python (default; every goal)',
    'cbc': "mixed-integer programming with COIN-OR Cbc via cylp (goals alpha and dps; pip install 'mw5opt[cbc]')",
    'highs': "the same with HiGHS via scipy (pip install 'mw5opt[highs]')",
    'cbc-cli': 'the same with the cbc program via an MPS file (needs cbc on PATH)',
}


def get(name):
    """The backend called name, ready to run (raises BackendUnavailable)."""
    return BACKENDS[name]()
