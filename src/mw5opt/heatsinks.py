"""Heat sinks: types, engine and per-location placement, and the mixes the search tries.

Single = +0.1 cooling, +1 capacity, 1 slot; IS double = +0.2, +2, 3 slots; Clan double = +0.2, +2, 2 slots;
1 t each. Heat sinks first fill the engine heat-sink slots (one heat sink of any type per slot); the rest
must fit whole inside one location's general slots, while singles and ammo bins take any slot left.
We assume that the player can rearrange the items within a location, so its free slots are contiguous.
"""
import collections

from . import model

HS = {'Single': (0.1, 1, 1), 'Double': (0.2, 2, 3), 'Double.Clan': (0.2, 2, 2)}  # cooling, capacity, slots
HS_YEAR = {'Single': 2022, 'Double': 3040, 'Double.Clan': 3040}   # IntroDate of the game's heat-sink assets
HS_NAME = {'Single': 'single', 'Double': 'IS double', 'Double.Clan': 'Clan double'}
HS_ARG = {'single': 'Single', 'double': 'Double', 'clan-double': 'Double.Clan'}


def heatsink_types(arg, chassis):
    if arg == 'chassis':
        return [chassis]
    if arg == 'mixed':
        return ['Single', chassis if chassis != 'Single' else 'Double']
    types = [HS_ARG[x.strip()] for x in arg.split(',')]
    return list(dict.fromkeys(types))



def available_types(arg, types, year):
    """The heat-sink `types` that --heatsinks `arg` gave and that exist in `year` (None: no limit). 'mixed' uses
    what the year offers; any other value asks for its types explicitly, so one that comes later raises
    ValueError."""
    late = [t for t in types if year is not None and HS_YEAR[t] > year]
    if late and (arg != 'mixed' or len(late) == len(types)):
        raise ValueError(' and '.join(f'{HS_NAME[t]} heat sinks appear in {HS_YEAR[t]}' for t in late)
                         + f', after --year {year}')
    return [t for t in types if t not in late]


LOC_ABBR = {'Head': 'H', 'CenterTorso': 'CT', 'LeftTorso': 'LT', 'RightTorso': 'RT',
            'LeftArm': 'LA', 'RightArm': 'RA', 'LeftLeg': 'LL', 'RightLeg': 'RL'}


def place_heatsinks(types, counts, mech, use_slots):
    """Put heat sinks in engine slots first (largest first, one heat sink per slot), then pack the
    multi-slot ones whole into single locations. Returns (engine, per-location, general slots used)
    or None when they do not fit. Single-slot items (singles, ammo bins) fit any free slot, so
    they only need the remaining total."""
    if not use_slots:
        return {}, {}, 0
    rem = dict(zip(types, counts)); engine = {}
    free_engine = mech.get('enginehs', 0)
    for t in sorted(types, key=lambda t: -HS[t][2]):
        n = min(rem[t], free_engine)
        if n:
            engine[t] = n; rem[t] -= n; free_engine -= n
    multi = [t for t in types if HS[t][2] > 1 and rem[t]]
    locs = [l for l in model.LOCS if mech['slotsbyloc'].get(l, 0)]
    need0 = tuple(rem[t] for t in multi)
    memo = {}

    def pack(i, need):  # exact search: location i onwards must take `need` multi-slot sinks
        if not any(need):
            return ()
        if i == len(locs):
            return None
        key = (i, need)
        if key in memo:
            return memo[key]
        cap = mech['slotsbyloc'][locs[i]]; best = None
        def take(j, room, used):
            nonlocal best
            if best is not None:
                return
            if j == len(multi):
                rest = pack(i + 1, tuple(n - u for n, u in zip(need, used)))
                if rest is not None:
                    best = (tuple(used),) + rest
                return
            size = HS[multi[j]][2]
            for k in range(min(need[j], room // size), -1, -1):
                take(j + 1, room - k * size, used + [k])
        take(0, cap, [])
        memo[key] = best
        return best
    plan = pack(0, need0)
    if plan is None:
        return None
    per_loc = {}
    for loc, used in zip(locs, plan + ((0,) * len(multi),) * (len(locs) - len(plan))):
        for t, k in zip(multi, used):
            if k:
                per_loc.setdefault(loc, {})[t] = k
    used = sum(HS[t][2] * rem[t] for t in multi) + sum(rem[t] for t in types if HS[t][2] == 1)
    return engine, per_loc, used


def heatsink_options(types, max_tons, mech, use_slots):
    """Placeable heat-sink mixes, not dominated on (cooling, capacity, -tons, -general slots)."""
    combos = [()]
    for _ in types:
        combos = [c + (n,) for c in combos for n in range(0, max_tons - sum(c) + 1)]
    opts = []
    for cnt in combos:
        pl = place_heatsinks(types, cnt, mech, use_slots)
        if pl is None or (use_slots and pl[2] > mech['slots']):
            continue
        co = sum(n * HS[t][0] for t, n in zip(types, cnt)); ca = sum(n * HS[t][1] for t, n in zip(types, cnt))
        opts.append((cnt, co, ca, sum(cnt), pl[2], pl))
    keep = []
    for o in sorted(opts, key=lambda o: (o[3], o[4], -o[1], -o[2])):
        if not any(q[1] >= o[1] - 1e-9 and q[2] >= o[2] - 1e-9 and q[3] <= o[3] and q[4] <= o[4] for q in keep):
            keep.append(o)
    return keep


def layout(mech, types, cnt, placement, ammo_bins):
    """Human-readable placement: engine slots, multi-slot sinks, then singles and ammo bins in the gaps."""
    engine, per_loc, _ = placement
    free = {l: mech['slotsbyloc'].get(l, 0) - sum(HS[t][2] * k for t, k in per_loc.get(l, {}).items())
            for l in model.LOCS}
    singles = dict(zip(types, cnt)).get('Single', 0) - engine.get('Single', 0)
    fill = collections.defaultdict(collections.Counter)
    for item, n in (('single', singles), ('ammo', ammo_bins)):
        for l in sorted(free, key=lambda l: -free[l]):
            k = min(n, free[l])
            if k:
                fill[l][item] += k; free[l] -= k; n -= k
    parts = []
    if engine:
        parts.append('engine: ' + ', '.join(f'{k} {HS_NAME[t]}' for t, k in engine.items()))
    for l in model.LOCS:
        items = [f'{k} {HS_NAME[t]}' for t, k in per_loc.get(l, {}).items()] + \
                [f'{k} {i}' for i, k in fill[l].items()]
        if items or free[l]:
            parts.append(f'{LOC_ABBR[l]}: ' + ', '.join(items + ([f'{free[l]} free'] if free[l] else [])))
    return '; '.join(parts)
