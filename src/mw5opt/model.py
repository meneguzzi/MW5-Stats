"""Normalise the decoded game data (see datadir) into flat mech and weapon records.

`write_summary()` also writes model.json, the flattened records, into the data folder; `mw5-data` calls it.
"""
import os, re, json, collections, datetime

from . import datadir
LOCS = ['Head', 'CenterTorso', 'LeftTorso', 'RightTorso', 'LeftArm', 'RightArm', 'LeftLeg', 'RightLeg']
SIZE_WORD = {'Extra Small': 'XS', 'Extra Large': 'XL', 'Large': 'L', 'Medium': 'M', 'Small': 'S'}
SLOT_RX = re.compile(r'(Extra Small|Extra Large|Large|Medium|Small) (Energy|Ballistic|Missile|Omni)$')
SKIP_MECH = re.compile(r'_(Boss|Cinematic|Test|Tutorial)$', re.I)


def jl(name):
    with open(datadir.path(name)) as f:
        return json.load(f)


def first(objs, cls_suffix):
    return next(e for e in objs.values() if str(e.get('_class', '')).endswith(cls_suffix))


def asset_name(ref):
    return ((ref or {}).get('Id') or {}).get('PrimaryAssetName')


def source_of(path):
    m = re.match(r'(DLC\d+)/', path)
    return m.group(1) if m else 'Base'


# ---------------------------------------------------------------- slot types
def slot_types():
    out = {}
    for objs in jl('slottypes.json').values():
        for k, e in objs.items():
            if e.get('_class') != 'MWSlotTypeDataAsset':
                continue
            m = SLOT_RX.match(e.get('SlotName') or '')
            kind = (m.group(2), SIZE_WORD[m.group(1)]) if m else (e.get('SlotName') or k, '')
            out[k.lower()] = {'name': e.get('SlotName'), 'type': kind[0], 'size': kind[1],
                              'slots': e.get('SlotSize', 0)}
    return out


# --------------------------------------------------------------------- mechs
def mechs():
    st = slot_types()
    strings = next(iter(jl('strings.json').values()))
    armor = {k: v for objs in jl('armor.json').values() for k, v in objs.items()}
    hps = {}
    for path, objs in jl('hardpoints.json').items():
        e = first(objs, 'HardpointAsset')
        hps[path.split('/')[-1][:-4].lower()] = {
            s['HardpointSlotID']: (s['SlotTypeAssetId']['Id']['PrimaryAssetName'],
                                   s.get('MechPart', '').split('::')[-1])
            for s in e['MechHardpoints']['WeaponSlots']}
    rows = []
    for path, objs in sorted(jl('mechs.json').items()):
        key = path.split('/')[-1][:-4]          # file stem without _MDA
        if SKIP_MECH.search(key):
            continue
        md = first(objs, 'MWMechDataAsset')['MechData']
        ms = md['MechDataStats']; bs = ms['BaseStats']; mv = ms['MoveStats']
        imp = ms.get('MechImportData', {}).get('BaseMechInformation', {})
        hs = md['HealthDataStats']
        chassis = strings.get(md.get('ChassisFullName', '').split(':')[-1], '')
        variant = strings.get(md.get('VariantName', '').split(':')[-1], '') or key
        model = (md.get('MechModel') or '').replace('_MDL', '').lower()
        hp_set = hps.get(model)
        sel = md.get('SelectedWeaponHardPoints', [])
        if hp_set is None or not all(s in hp_set for s in sel):
            hp_set = next(h for h in hps.values() if all(s in h for s in sel))
        counts = collections.Counter(); detail = []
        for s in sel:
            stype, part = hp_set[s]
            info = st.get(stype.lower())
            if info is None or info['type'] in ('Large Weapon', 'Medium Hand', 'Small Lower Arm',
                                                'Medium Battle Fist', 'Small Barrel Fist',
                                                'Energized Weapon', 'Small Melee Punch'):
                continue  # melee actuators and weapons
            counts[(info['type'], info['size'])] += 1
            detail.append(f"{part}:{info['type']}{('-' + info['size']) if info['size'] else ''}")
        ea = md.get('EquipmentAllocation', {})
        arm = asset_name(ea.get('ArmorDataAssetId')) or 'StandardArmor'
        slots = collections.Counter(); engine_hs = 0
        for sd in ea.get('SlotData', []):
            kind = asset_name(sd.get('SlotTypeDataAssetId'))
            if kind == 'General_SlotType':
                for loc, n in sd.get('SlotCounts', {}).items():
                    slots[loc.split('::')[-1]] += n
            elif kind == 'EngineHeatsink_SlotType':
                engine_hs += sum(sd.get('SlotCounts', {}).values())
        rows.append({
            'key': key, 'chassis': chassis, 'variant': variant,
            'name': f'{chassis.upper()} {variant}'.strip(),
            'source': source_of(path), 'techbase': (md.get('TechBase') or {}).get('TagName', '').split('.')[-1],
            'tons': bs.get('Tons', 0), 'basetons': bs.get('BaseTons', 0),
            'heatcap': bs.get('BaseHeatCapacity', 0), 'cooling': bs.get('BaseCoolingRate', 0),
            'turnspeed': mv.get('TurnSpeed', 0), 'topspeed': mv.get('TopSpeed', 0),
            'engine': md.get('EngineRating') or imp.get('EngineRating', 0),
            'xl': bool(imp.get('bXLEngine')),
            'armor': arm, 'armorperton': armor.get(arm, {}).get('ArmorPerTon', 32.0),
            'structure': asset_name(ea.get('StructureDataAssetId')) or 'StandardStructure',
            'heatsink': ((ea.get('AllowedHeatSinkType') or {}).get('TagName') or '').replace('Equipment.HeatSinks.', ''),
            'maxarmor': {l: hs['MaxArmor'].get(l, 0) for l in LOCS},
            'structurepts': {l: hs['MaxStructure'].get(l, 0) for l in LOCS},
            'slots': sum(slots.values()),
            'slotsbyloc': {l: slots.get(l, 0) for l in LOCS},   # general equipment slots per location
            'enginehs': engine_hs,                               # engine heat-sink slots (one heat sink each)
            'traitslots': ea.get('TotalTraitSlots', 0),          # upgrade slots (mech traits)
            'hardpoints': {f'{t}-{z}' if z else t: n for (t, z), n in counts.items()},
            'hardpoint_list': ', '.join(detail),
            'hero': bool(md.get('bIsSpecialMech')),
        })
    # display names must be unique for VLOOKUP; disambiguate with the file key
    dup = collections.Counter(r['name'] for r in rows)
    for r in rows:
        if dup[r['name']] > 1:
            r['name'] = f"{r['name']} [{r['key']}]"
    return rows


# ------------------------------------------------------------------- weapons
TIER_FILE = re.compile(r'_lvl\d+$', re.I)


def intro_year(ticks):
    """The year of an asset's IntroDate, which counts 100 ns ticks from 1 January of year 1; None without one."""
    if not ticks:
        return None
    return (datetime.datetime(1, 1, 1) + datetime.timedelta(microseconds=ticks // 10)).year
QUIRK_FIELDS = {'DamagePercentage_Quirk_C': 'dmg', 'HeatGeneratedPercentage_Quirk_C': 'heat',
                'CooldownPercentage_Quirk_C': 'cd', 'RangePercentage_Quirk_C': 'range',
                'SpeedPercentage_Quirk_C': 'speed', 'DurationPercentage_Quirk_C': 'dur',
                'Cooldown_Quirk_C': 'cd_s'}  # cd_s is in seconds (checked against Sarna's Large Chemical Laser tiers)
# Quirks with no effect on the modelled stats: MinRange, SpreadRadius, IdealJamRatio, MinimumCooldown (UAC double-tap).


def apply_quirks(w, q):
    """Set w's quirked stats from its raw (unquirked) stats `w['_raw']` and quirk totals q."""
    r = w['_raw']; g = lambda k: q.get(k, 0)
    w['cooldown'] = r['cooldown'] * (1 + g('cd')) + g('cd_s')
    w['maxrange'] = r['maxrange'] * (1 + g('range')); w['optrange'] = r['optrange'] * (1 + g('range'))
    w['dmg'] = r['dmg'] * (1 + g('dmg')); w['heat'] = r['heat'] * (1 + g('heat'))
    if 'speed' in r: w['speed'] = r['speed'] * (1 + g('speed'))
    if 'duration' in r: w['duration'] = r['duration'] * (1 + g('dur'))
    return w


def with_quirks(w, extra):
    """Copy of weapon record w with `extra` quirks (e.g. mech upgrades) added to its own; quirks of one
    kind add up before the record applies them."""
    if not any(extra.values()):
        return w
    q = dict(w['_q'])
    for k, v in extra.items():
        q[k] = q.get(k, 0) + v
    return apply_quirks(dict(w), q)


def weapons(tier=1):
    """One record per player weapon, named by its KeyName. Inner Sphere weapons use tier `tier`: 1 is the
    base asset with no brand quirks; 0 and 2-5 use the `<file>_Lvl<tier>` asset with its QuirkSet applied
    (falling back to tier 1 when a weapon has no such asset). Clan weapons exist only at tier 6, with their
    quirks.

    The base asset of a weapon is any asset that is not a tier file (`_Lvl<n>`, in any case). Its file name
    need not equal its KeyName: the LBX cluster autocannons (`LBXAutocannon10`, key
    `LBXAutocannon10_Cluster`), the single-shot Ultra ACs (`UltraAutocannon10_Single`), `LargeXPulse` and the
    misspelt `C-SmallPulselLaser` do not, and tier files take the base file's name, not the key. When several
    assets share a KeyName (vehicle and NPC copies such as `MediumLaser_Leopard`), the one whose file name
    equals the key wins."""
    st = slot_types()
    ammo = {}
    for objs in jl('ammo.json').values():
        e = first(objs, 'AmmoDataAsset')
        tag = (e.get('AmmoType') or {}).get('TagName')
        per_ton = e.get('Capacity', 0) / (e.get('Tons') or 1)
        ammo.setdefault(tag, per_ton)
        ammo[tag] = max(ammo[tag], per_ton)
    out, unknown_quirks = [], collections.Counter()
    all_weapons = jl('weapons.json')
    by_stem = {path.split('/')[-1].lower(): objs for path, objs in all_weapons.items()}
    bases = {}   # KeyName -> (path, objs) of its base asset
    for path, objs in sorted(all_weapons.items()):
        e = first(objs, 'WeaponDataAsset')
        cls = e['_class'].replace('MW', '').replace('WeaponDataAsset', '')
        key = (e.get('Stats') or {}).get('KeyName')
        stem = path.split('/')[-1]
        if cls not in ('Projectile', 'Missile', 'Trace') or not key or TIER_FILE.search(stem):
            continue  # melee, AMS, tier variants
        if key not in bases or stem.lower() == key.lower():
            bases[key] = (path, objs)
    for key, (path, objs) in sorted(bases.items()):
        e = first(objs, 'WeaponDataAsset')
        cls = e['_class'].replace('MW', '').replace('WeaponDataAsset', '')
        stem = path.split('/')[-1]
        slot = st.get((asset_name(e.get('WeaponSlotTypeAssetId')) or '').lower())
        if not slot or slot['type'] not in ('Energy', 'Ballistic', 'Missile'):
            continue  # turret / vehicle weapons without a mech slot
        techbase = (e.get('TechBase') or {}).get('TagName', '').split('.')[-1]
        got_tier = 6 if techbase == 'Clan' else 1
        if techbase != 'Clan' and tier != 1:
            variant = by_stem.get(f'{stem}_lvl{tier}'.lower())
            if variant:
                e = first(variant, 'WeaponDataAsset'); got_tier = tier
        q = collections.defaultdict(float)
        for item in (e.get('QuirkSet') or {}).get('QuirkList', []):
            f = QUIRK_FIELDS.get(item['Quirk'])
            if f: q[f] += item['Value']
            elif not item['Quirk'].startswith('CBill'): unknown_quirks[item['Quirk']] += 1
        sd = e['StatsData']
        rng = sd.get('Range') or sd.get('Ranges') or {}
        raw = {'cooldown': sd.get('Cooldown', 0), 'maxrange': rng.get('MaxRange', 0) / 100,
               'optrange': rng.get('OptimalRange', 0) / 100}
        w = {'name': key, 'kind': cls, 'type': slot['type'], 'size': slot['size'], 'tier': got_tier,
             'tag': (e.get('WeaponType') or {}).get('TagName', ''),
             'tons': e.get('Tonnage', 0), 'cbill': (sd.get('CBillBaseValueBigInt') or {}).get('Value', 0),
             'techbase': techbase, 'year': intro_year(e.get('IntroDate')),
             'source': source_of(path), 'display': e.get('Name', key),
             'quirks': ', '.join((f'{k}{v:+.2f}s' if k == 'cd_s' else f'{k}{v:+.0%}') for k, v in sorted(q.items()) if v)}
        tag = (sd.get('AmmoType') or {}).get('TagName')
        w['ammoperton'] = ammo.get(tag, 0) if tag and tag != 'None' else 0
        if cls == 'Projectile':
            p = sd['Projectile']
            times = max(1, p.get('NumberOfTimesToFire', 0)); proj = max(1, p.get('NumberOfProjectiles', 0))
            raw.update(dmg=p.get('Damage', 0), heat=p.get('HeatGenerated', 0), speed=p.get('Speed', 0) / 100)
            w.update(times=times, proj=proj * times, delay=p.get('DelayBetweenFiring', 0),
                     ammopershot=times if p.get('bConsumeAmmoOnSubsequentFire') else 1,
                     jam=sd.get('MaxJamChance', 0) if sd.get('bWeaponCanJam') else 0)
        elif cls == 'Missile':
            m = sd['MissileStats']; p = m['Projectile']
            vol = max(1, p.get('NumberOfTimesToFire', 0)); n = m.get('NumberOfMissiles', 0)
            raw.update(dmg=p.get('Damage', 0), heat=p.get('HeatGenerated', 0))
            w.update(volleys=vol, missiles=n * vol, interval=m.get('MissileInterval', 0),
                     delay=p.get('DelayBetweenFiring', 0),
                     heatdmg=p.get('HeatDamage', 0),
                     ammopershot=n * (vol if p.get('bConsumeAmmoOnSubsequentFire') else 1))
        else:
            t = sd['Trace']
            raw.update(duration=t.get('Duration', 0), dmg=t.get('DamageOverDuration', 0),
                       heat=t.get('HeatGeneratedOverDuration', 0))
            w.update(heatdmg=t.get('HeatDamageOverDuration', 0), ammopershot=1 if w['ammoperton'] else 0)
        w['_raw'] = raw; w['_q'] = dict(q)  # kept so that mech upgrades can re-apply quirks (with_quirks)
        out.append(apply_quirks(w, q))
    return out, unknown_quirks


def stock_equipment_years(mech):
    """{name: year} for the dated armor, structure and stock weapons of mech record `mech`."""
    out = {}
    armor = {k: v for objs in jl('armor.json').values() for k, v in objs.items()}
    for name in (mech['armor'], mech['structure']):
        year = armor.get(name, {}).get('YearAvailable')
        if year:
            out[re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', name)] = year
    loadout = next((o for p, o in jl('loadouts.json').items() if p.split('/')[-1] == mech['key'] + '_Loadout'), None)
    if loadout:
        assets = {p.split('/')[-1]: o for p, o in jl('weapons.json').items()}

        def ids(o):
            if isinstance(o, dict):
                if 'PrimaryAssetName' in o:
                    yield o['PrimaryAssetName']
                o = list(o.values())
            if isinstance(o, list):
                for v in o:
                    yield from ids(v)
        for name in set(ids(loadout)) & set(assets):
            e = first(assets[name], 'WeaponDataAsset')
            year = intro_year(e.get('IntroDate'))
            if year:
                out[e.get('Name', name)] = year
    return out


def write_summary(verbose=True):
    """Write model.json (the flattened records) into the data folder and print a summary."""
    M = mechs(); W, uq = weapons()
    if verbose:
        print('mechs', len(M), dict(collections.Counter(r['source'] for r in M)))
        print('weapons', len(W), dict(collections.Counter(f"{w['kind']} {w['type']}" for w in W)))
        print('quirks not modelled', dict(uq))
        missing = [w['name'] for w in W if w['type'] in ('Ballistic', 'Missile') and not w['ammoperton']]
        if missing:
            print('WARNING: ballistic or missile weapons without ammunition data:', missing)
    with open(os.path.join(datadir.get(), 'model.json'), 'w') as f:
        json.dump({'mechs': M, 'weapons': [{k: v for k, v in w.items() if not k.startswith('_')} for w in W]},
                  f, indent=1)
    return M, W
