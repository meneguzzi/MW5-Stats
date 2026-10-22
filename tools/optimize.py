"""Find the best weapon loadout for one mech, using the Mech Builder's own damage/heat model.

  python3 -I tools/optimize.py MECH [--goal alpha|dps|pareto|alpha+hp|dps+hp|pareto+hp] [--tech IS|Clan|all]
                               [--tier 0-5] [--armor 1.0] [--ammo-minutes 3] [--top 5] [--no-slots]
                               [--min-range METRES] [--exclude NAME,NAME]
                               [--heatsinks mixed|chassis|single|double|clan-double|TYPE,TYPE]
                               [--traits [auto | UPGRADE,UPGRADE[,auto]]] [--solver python|cbc]

MECH is a variant key (MAD-4A) or a MechStatsSummary name (MARAUDER II MAD-4A).

Module layout:
  loadout.py    weapon metrics, heat model, hardpoint fitting (same model as the MechBuilder sheet);
  heatsinks.py  heat-sink types, engine and per-location placement, candidate mixes;
  traits.py     mech upgrades: mnemonics, effects, the upgrades relevant to a build;
  goals.py      the optimisation goals (add new ones there);
  backend.py    the interchangeable solvers (--solver) and their common interface;
  search.py     the 'python' solver: a dynamic programme over hardpoints;
  milp.py       the 'cbc' solver: a solver-neutral MILP formulation, solved by milp_cylp.py;
  optimize.py   this command-line interface.

Model notes (see loadout.py, heatsinks.py and traits.py for details):
  * Inner Sphere weapons are tier --tier (default 1: the base asset with no brand quirks; 0 and 2-5 apply
    that tier's quirks, see model.weapons); Clan weapons are their single tier-6 asset;
  * ammo: enough for --ammo-minutes of continuous fire (the sheet uses 3), rounded up to half tons;
  * heat sinks: --heatsinks 'mixed' (default) lets the search choose singles and the chassis's double
    type (IS double on single-sink chassis); 'chassis' is only the type in the mech's data;
  * slots: engine heat-sink slots first, then doubles whole within one location, then singles and ammo
    bins anywhere (--no-slots ignores slots, like the sheet);
  * armor: --armor is the minimum fraction of max armor, reserved before weapons (1.0 = full armor);
    spare tonnage left by a build also goes to armor, up to the maximum;
  * upgrades: none unless --traits is given; a list fixes them, a bare --traits (or 'auto') lets the
    optimiser choose them within the mech's upgrade slots.

Solvers: --solver picks the backend (backend.py). 'python' is the dynamic programme in search.py and
needs only the standard library; the others need the conda environment in environment.yml.
"""
import sys, os, math, argparse, collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model
import traits as upgrades
from loadout import time_to_overheat, free_tonnage
from heatsinks import HS_NAME, LOC_ABBR, heatsink_types, layout
from goals import GOALS
import backend
import fill as filling
from search import Optimiser


def report(mech, r, goal, hs_types, free, show_slots, show_traits, i, opt=None):
    groups = collections.Counter(r.build.names)
    wl = ', '.join(f'{c}x {n} [{t} {s}]' for (t, s, n), c in sorted(groups.items()))
    head = ', '.join(f'{name} {v:.2f}' for name, v in zip(goal.objectives, r.scores))
    print(f'#{i}  {head}   {wl}')
    hs_desc = ' + '.join(f'{n} {HS_NAME[t]}' for t, n in zip(hs_types, r.hs_counts) if n) or 'no'
    print(f'     + {hs_desc} heat sinks -> cooling {r.cool:.2f}, capacity {r.cap:g};  weapons+ammo {r.tons:g} t, '
          f'total {r.tons + r.hs_tons:g}/{free:.2f} t, slots {r.ammo_slots + r.hs_slots}/{mech["slots"]}')
    if show_traits:
        print(f'     upgrades   {r.traits} [{r.traits.slots}/{mech["traitslots"]} slots]')
    if show_slots:
        print(f'     placement  {layout(mech, list(hs_types), r.hs_counts, r.placement, r.ammo_slots)}')
    if opt is not None and r.ammo_extra is not None:
        ammo = filling.ammo_weapons(opt, r)
        if ammo:
            print('     ammo       ' + ', '.join(
                f"{n} {c * met['ammo'] + r.ammo_extra.get(n, 0):g} t"
                f"{f' (+{r.ammo_extra[n]:g})' if r.ammo_extra.get(n) else ''} = "
                f"{filling.minutes(c, met, w, c * met['ammo'] + r.ammo_extra.get(n, 0)):.1f} min"
                for n, (c, met, w) in sorted(ammo.items())))
        spare = free - r.tons - r.hs_tons - (r.armor_tons or 0)
        print(f"     armor {r.armor:.0f}/{sum(mech['maxarmor'].values()):.0f} pts"
              f"{f' (+{r.armor_tons:.2f} t)' if r.armor_tons else ''};  unused {max(0.0, spare):.2f} t, "
              f"{opt.max_slots - r.ammo_slots - r.hs_slots if not opt.max_slots > 10 ** 5 else 'all'} slots")
    elif goal.uses_hp or show_traits:
        top = sum(mech['maxarmor'].values())
        print(f'     armor {r.armor:.0f}/{top:.0f} pts, structure {sum(mech["structurepts"].values()):.0f} pts'
              f' -> armor+structure {r.hp:.0f} after upgrades')
    d = time_to_overheat(r.build.hps, r.cool, r.cap)
    print(f'     alpha {r.build.alpha:.1f} dmg / {r.build.aheat:.1f} heat;  all-out DPS {r.build.dps:.2f}, '
          f'HPS {r.build.hps:.2f};  time to overheat {"∞" if math.isinf(d) else f"{d:.1f} s"}\n')


def parser(T):
    """The command-line parser (also used by bench_milp.py to describe its cases)."""
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='goals:\n' + '\n'.join(f'  {g.name:10} {g.help}' for g in GOALS.values()) + '\n\n'
               + upgrades.help_table(T))
    ap.add_argument('mech')
    ap.add_argument('--goal', default='dps', choices=list(GOALS))
    ap.add_argument('--tech', default='IS', choices=['IS', 'Clan', 'all'])
    ap.add_argument('--tier', type=int, default=1, choices=range(0, 6), help='Inner Sphere weapon tier (Clan is always 6)')
    ap.add_argument('--armor', type=float, default=1.0,
                    help='minimum armor, as a fraction of max armor (spare tonnage also goes to armor)')
    ap.add_argument('--ammo-minutes', type=float, default=3)
    ap.add_argument('--top', type=int, default=5, help='builds listed for single-objective goals')
    ap.add_argument('--no-slots', action='store_true')
    ap.add_argument('--min-range', type=float, default=0, help='drop weapons with max range below this (m)')
    ap.add_argument('--exclude', default='', help='comma-separated weapon names to leave out')
    ap.add_argument('--heatsinks', default='mixed',
                    help='mixed | chassis | single | double | clan-double | comma list, e.g. single,double')
    ap.add_argument('--solver', default='python', choices=list(backend.BACKENDS),
                    help='; '.join(f'{k}: {v}' for k, v in backend.HELP.items()))
    ap.add_argument('--fill', default='heatsinks,ammo,armor',
                    help="how spare tonnage is used once the goal is met (not for +hp goals), in order: comma list of "
                         "heatsinks (most sustained DPS), ammo (more minutes of fire), armor (up to max), or none")
    ap.add_argument('--traits', nargs='?', const='auto', default=None, metavar='UPGRADES',
                    help='mech upgrades: bare --traits lets the optimiser choose them; a comma list of '
                         'mnemonics (below) fixes them; add ",auto" to fix some and let it choose the rest')
    return ap


def make_problem(a, T, M=None):
    """(backend.Problem, weapons of the chosen tier, excluded names) for parsed options a; exits on
    invalid options. M: model.mechs(), passed in to avoid reloading it."""
    M = M or model.mechs(); W, _ = model.weapons(a.tier)
    mech = next((m for m in M if a.mech in (m['key'], m['name'])), None)
    if not mech:
        sys.exit(f'unknown mech {a.mech}')
    try:
        fixed, auto = upgrades.parse(a.traits, T) if a.traits else ((), False)
    except ValueError as e:
        sys.exit(str(e))
    if sum(t.slots for t in fixed) > mech['traitslots']:
        sys.exit(f"the upgrades take {sum(t.slots for t in fixed)} slots; {mech['key']} has {mech['traitslots']}")
    keep = {'IS': ('InnerSphere', 'LosTech'), 'Clan': ('Clan',), 'all': ('InnerSphere', 'LosTech', 'Clan')}[a.tech]
    excl = {x.strip() for x in a.exclude.split(',') if x.strip()}
    fixed_fx = upgrades.Effects(fixed)   # only fixed upgrades change range: auto never picks range upgrades
    pool = [w for w in W if w['techbase'] in keep and w['name'] not in excl and
            model.with_quirks(w, fixed_fx.weapon_quirks(w['tag']))['maxrange'] >= a.min_range]
    try:
        hs_types = heatsink_types(a.heatsinks, mech['heatsink'])
    except KeyError as e:
        sys.exit(f'unknown heat sink type {e}; use single, double, clan-double, mixed or chassis')
    goal = GOALS[a.goal]
    problem = backend.Problem(mech, pool, goal, hs_types, a.armor, a.ammo_minutes, not a.no_slots, T, fixed, auto, a.top)
    return problem, W, excl


def main():
    T = upgrades.load()
    a = parser(T).parse_args()
    problem, W, excl = make_problem(a, T)
    mech, goal, hs_types, fixed, auto = problem.mech, problem.goal, problem.hs_types, problem.fixed, problem.auto
    try:
        solver = backend.get(a.solver)
        why = solver.unsupported(problem)
        if why:
            sys.exit(f'--solver {a.solver}: {why}')
        chosen, notes = solver.run(problem)
    except backend.BackendUnavailable as e:
        sys.exit(f'--solver {a.solver}: {e}')
    free = free_tonnage(mech, a.armor)
    print(f"{mech['name']}: {mech['tons']} t, base {mech['basetons']} t, {a.armor:.0%} armor -> {free:.2f} t free; "
          f"heat cap {mech['heatcap']}, cooling {mech['cooling']}, chassis heat sinks {HS_NAME.get(mech['heatsink'])}, "
          f"{mech['slots']} equipment slots, {mech['traitslots']} upgrade slots; hardpoints {mech['hardpoints']}")
    print('heat sinks allowed: ' + ' + '.join(HS_NAME[t] for t in hs_types)
          + f";  equipment slots by location: {', '.join(f'{LOC_ABBR[l]} {n}' for l, n in mech['slotsbyloc'].items() if n)}"
          + f";  engine heat-sink slots: {mech.get('enginehs', 0)}")
    fallback = sorted(w['name'] for w in W if w['techbase'] != 'Clan' and w['tier'] != a.tier)
    up = ('none' if not a.traits else ', '.join(t.mnemonic for t in fixed) + (' + ' if fixed and auto else '')
          + ('chosen by the optimiser' if auto else ''))
    print(f'goal: {goal.name} ({goal.help}); tech: {a.tech}, IS weapons tier {a.tier}'
          + (f' (tier 1 for {fallback})' if fallback else '') + f', ammo for {a.ammo_minutes:g} min, '
          f'min range {a.min_range:g} m' + (f', excluding {sorted(excl)}' if excl else '') + f'; upgrades: {up}; '
          f'solver: {a.solver}\n')
    try:
        steps = filling.parse(a.fill)
    except ValueError as e:
        sys.exit(str(e))
    opt = None
    if goal.fill and steps:
        opt = Optimiser(mech, problem.pool, goal, hs_types, a.armor, a.ammo_minutes, not a.no_slots)
        chosen = [filling.complete(opt, r, steps) for r in chosen]
        notes.append(f"spare tonnage used for {', '.join(steps)}, in that order (--fill)")
    for n in notes:
        print(f'{a.solver}: {n}')
    if notes:
        print()
    for i, r in enumerate(chosen, 1):
        report(mech, r, goal, hs_types, free, not a.no_slots, bool(a.traits), i, opt)


if __name__ == '__main__':
    main()
