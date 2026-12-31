"""Tests of the optimiser's model and search on made-up data (no game data needed).

  python -m unittest discover -s tests       (from the repository, with the package installed or src/ on PYTHONPATH)
The last test class also checks results on real game data, and runs only when MW5OPT_DATA points to it.
"""
import itertools
import math
import os
import shutil
import unittest

from fixtures import WEAPONS, mech
from mw5opt import fill, heatsinks, loadout
from mw5opt import traits as upgrades
from mw5opt.goals import GOALS, Env
from mw5opt.search import Optimiser, select


def optimiser(m, goal, hs=('Single',), weapons=WEAPONS, use_slots=True, armor=1.0):
    return Optimiser(m, weapons, GOALS[goal], hs, armor, 3, use_slots)


def brute_force(opt, goal):
    """Best score over every weapon fit and heat-sink mix, by enumeration."""
    slots = loadout.hardpoint_slots(opt.mech)
    options = [[None] + [w for w in opt.pool if loadout.fits(w, t, s)] for t, s in slots]
    best = -math.inf
    fx = upgrades.Effects(())
    for choice in itertools.product(*options):
        b, tons, aslots = loadout.EMPTY, 0.0, 0
        for (t, s), w in zip(slots, choice):
            if w is not None:
                met = opt.metrics(w, fx)
                b = loadout.add_weapon(b, t, s, met); tons += met['tons'] + met['ammo']; aslots += met['aslots']
        if tons > opt.free + 1e-9 or aslots > opt.max_slots:
            continue
        for r in opt.evaluate(b, tons, aslots, fx):
            best = max(best, r.scores[0])
    return best


class HeatModel(unittest.TestCase):
    def test_heat_neutral_build_keeps_all_out_dps(self):
        self.assertEqual(loadout.sustained_dps(5.0, 1.0, 2.0, 30), 5.0)
        self.assertTrue(math.isinf(loadout.time_to_overheat(1.0, 2.0, 30)))

    def test_overheating_build_fires_part_of_the_time(self):
        d = (30 - 3) / (4.0 - 1.0)          # seconds to overheat
        c = 30 / 1.0                         # seconds to cool down
        self.assertAlmostEqual(loadout.sustained_dps(10.0, 4.0, 1.0, 30), 10.0 * d / (d + c))

    def test_alpha_must_stay_below_capacity(self):
        self.assertTrue(loadout.alpha_fireable(29.9, 30))
        self.assertFalse(loadout.alpha_fireable(30, 30))


class WeaponSelection(unittest.TestCase):
    """Which weapon assets model.weapons turns into records, on a made-up data folder."""

    @staticmethod
    def asset(key, damage, quirk=0):
        return {'Asset': {
            '_class': 'MWTraceWeaponDataAsset', 'Stats': {'KeyName': key}, 'Tonnage': 1,
            'TechBase': {'TagName': 'TechBase.InnerSphere'},
            'WeaponSlotTypeAssetId': {'Id': {'PrimaryAssetName': 'Test_SlotType'}},
            'StatsData': {'Cooldown': 1, 'Trace': {'DamageOverDuration': damage}},
            'QuirkSet': {'QuirkList': [{'Quirk': 'DamagePercentage_Quirk_C', 'Value': quirk}] if quirk else []}}}

    def setUp(self):
        import json, tempfile
        from mw5opt import datadir
        self.datadir = datadir
        self.tmp = tempfile.TemporaryDirectory()
        data = {
            'weapons.json': {
                'Weapons/Plain': self.asset('Plain', 10),
                'Weapons/Plain_Lvl3': self.asset('Plain', 10, 0.1),
                'Weapons/Shot': self.asset('Shot_Cluster', 20),          # file name differs from the key
                'Weapons/Shot_LvL3': self.asset('Shot_Cluster', 20, 0.5),  # its tier file follows the file name
                'Weapons/APlain_Vehicle': self.asset('Plain', 99),        # copy that shares a key, sorted first
            },
            'slottypes.json': {'Slots/Test': {'Test_SlotType': {
                '_class': 'MWSlotTypeDataAsset', 'SlotName': 'Medium Energy', 'SlotSize': 1}}},
            'ammo.json': {},
        }
        for name, content in data.items():
            with open(os.path.join(self.tmp.name, name), 'w') as f:
                json.dump(content, f)
        datadir.use(self.tmp.name)

    def tearDown(self):
        self.datadir.use(None)
        self.tmp.cleanup()

    def damage(self, tier):
        from mw5opt import model
        return {w['name']: round(w['dmg'], 6) for w in model.weapons(tier)[0]}

    def test_every_base_asset_gives_one_record(self):
        self.assertEqual(self.damage(1), {'Plain': 10, 'Shot_Cluster': 20})

    def test_tier_files_follow_the_base_file_name(self):
        self.assertEqual(self.damage(3), {'Plain': 11, 'Shot_Cluster': 30})


class AvailabilityYear(unittest.TestCase):
    def test_intro_date_counts_ticks_from_year_one(self):
        from mw5opt import model
        self.assertEqual(model.intro_year(725493888000000000), 2300)   # the Medium Laser's IntroDate
        self.assertEqual(model.intro_year(0), None)
        self.assertEqual(model.intro_year(None), None)

    def test_filter_keeps_the_year_itself_and_undated_weapons(self):
        from mw5opt.availability import in_year
        self.assertTrue(in_year({'year': 3037}, 3037))
        self.assertFalse(in_year({'year': 3037}, 3036))
        self.assertTrue(in_year({'year': None}, 3000))
        self.assertTrue(in_year({'year': 3037}, None))

    def types(self, arg, year, chassis='Single'):
        from mw5opt import availability
        return availability.heatsink_types(arg, heatsinks.heatsink_types(arg, chassis), year, chassis)

    def warn(self, year, arg='mixed', chassis='Single', stock=None, tech='InnerSphere'):
        from mw5opt import availability
        m = mech({'Energy-L': 1}, heatsink=chassis)
        return availability.warnings(m, stock or {}, year, arg, self.types(arg, year, chassis), [{'techbase': tech}])

    def test_mixed_heat_sinks_use_what_the_year_offers(self):
        self.assertEqual(self.types('mixed', 3039), ['Single'])
        self.assertEqual(self.types('mixed', 3040), ['Single', 'Double'])
        self.assertEqual(self.types('mixed', None), ['Single', 'Double'])
        self.assertEqual(self.warn(3039), [])

    def test_explicit_double_heat_sinks_stay_with_a_warning(self):
        for arg, types in (('double', ['Double']), ('single,double', ['Single', 'Double']),
                           ('clan-double', ['Double.Clan'])):
            self.assertEqual(self.types(arg, 3025), types)
            text, = self.warn(3025, arg)
            self.assertIn('3040', text)
            self.assertIn(f'--heatsinks {arg} asks for them', text)
            self.assertEqual(self.warn(3040, arg), [])

    def test_a_mech_keeps_the_double_heat_sinks_it_comes_with(self):
        for arg, types in (('mixed', ['Single', 'Double']), ('chassis', ['Double'])):
            self.assertEqual(self.types(arg, 3025, 'Double'), types)
            self.assertIn('the mech comes with them', self.warn(3025, arg, 'Double')[0])
        self.assertEqual(self.warn(3025, 'single', 'Double'), [])

    def test_later_stock_equipment_gives_a_warning(self):
        stock = {'ER PPC': 3037, 'Medium Laser': 2300}
        text, = self.warn(3025, stock=stock)
        self.assertIn('TST-1 comes with equipment from after 3025', text)
        self.assertIn('ER PPC (3037)', text)
        self.assertNotIn('Medium Laser', text)
        self.assertEqual(self.warn(3037, stock=stock), [])
        self.assertEqual(self.warn(None, stock=stock), [])

    def test_clan_weapons_before_the_invasion_give_a_warning(self):
        self.assertIn('Clan', self.warn(3048, tech='Clan')[0])
        self.assertEqual(self.warn(3049, tech='Clan'), [])


class WeaponClasses(unittest.TestCase):
    W = [{'name': n, 'tag': t} for n, t in (
        ('LRM10', 'Weapon.Missile.LRM.LRM10'), ('LRM10_Artemis', 'Weapon.ArtemisMissile.LRM.LRM10'),
        ('SRM2', 'Weapon.Missile.SRM.SRM2'), ('Flamer', 'Weapon.Energy.Flamer'),
        ('C-Flamer', 'Weapon.Energy.Flamer.Clan'), ('MediumPulseLaser', 'Weapon.Energy.Laser.Pulse.Medium'),
        ('MediumXPulseLaser', 'Weapon.Energy.Laser.Pulse.Medium.XPulse'),
        ('MediumLaser', 'Weapon.Energy.Laser.Standard.Medium'))]

    def resolve(self, arg):
        from mw5opt import weaponclass
        return weaponclass.resolve(arg, self.W)[0]

    def test_a_class_covers_both_missile_trees(self):
        self.assertEqual(self.resolve('LRM'), {'LRM10', 'LRM10_Artemis'})

    def test_spelling_of_a_class_does_not_matter(self):
        for item in ('PulseLaser', 'pulse', 'pulse-lasers', 'PULSE_LASER'):
            self.assertEqual(self.resolve(item), {'MediumPulseLaser', 'MediumXPulseLaser'}, item)

    def test_tech_base_classes(self):
        from mw5opt import weaponclass
        W = [{'name': 'HeavyRifle', 'tag': 'Weapon.Ballistic.Rifle.HeavyRifle', 'techbase': 'Retro'},
             {'name': 'PPC', 'tag': 'Weapon.Energy.ParticleCannon.PPC', 'techbase': 'InnerSphere'}]
        self.assertEqual(weaponclass.resolve('retro', W)[0], {'HeavyRifle'})

    def test_an_exact_weapon_name_comes_before_a_class(self):
        self.assertEqual(self.resolve('Flamer'), {'Flamer'})
        self.assertEqual(self.resolve('flamer'), {'Flamer', 'C-Flamer'})

    def test_names_and_classes_combine(self):
        self.assertEqual(self.resolve('srm, mediumlaser ,'), {'SRM2', 'MediumLaser'})
        self.assertEqual(self.resolve(''), set())

    def test_an_unknown_item_is_an_error(self):
        with self.assertRaisesRegex(ValueError, 'Bogus'):
            self.resolve('lrm,Bogus')


class ShotgunWeapons(unittest.TestCase):
    def test_heat_is_per_firing_and_damage_per_pellet(self):
        # a one-firing, 8-pellet shot (like the PPC-X): 8 x 3 damage, but the heat of one firing
        from fixtures import cannon
        from mw5opt import model
        w = cannon('Shotgun', 'M', 7, 3, 7, 2.5, 0)
        w.update(times=1, proj=8, ammopershot=0)
        m = loadout.weapon_metrics(model.apply_quirks(w, {}), 3)
        self.assertAlmostEqual(m['dmg'], 24)
        self.assertAlmostEqual(m['heat'], 7)


class HeatSinkPlacement(unittest.TestCase):
    def test_doubles_go_whole_into_one_location(self):
        m = mech({}, slots_by_loc={'LeftTorso': 4, 'RightTorso': 2}, enginehs=0)
        # an IS double takes 3 slots: one fits in the left torso, none in the right torso
        self.assertIsNotNone(heatsinks.place_heatsinks(['Double'], (1,), m, True))
        self.assertIsNone(heatsinks.place_heatsinks(['Double'], (2,), m, True))

    def test_engine_slots_fill_first(self):
        m = mech({}, slots_by_loc={'LeftTorso': 1}, enginehs=2)
        engine, per_loc, used = heatsinks.place_heatsinks(['Double'], (2,), m, True)
        self.assertEqual(engine, {'Double': 2})
        self.assertEqual(used, 0)


class Search(unittest.TestCase):
    MECH = mech({'Energy-L': 1, 'Energy-M': 1, 'Ballistic-L': 1})

    def test_dps_matches_brute_force(self):
        opt = optimiser(self.MECH, 'dps', hs=('Single', 'Double'))
        best = select(opt.run(None), opt.goal, 1)[0].scores[0]
        self.assertAlmostEqual(best, brute_force(opt, 'dps'))

    def test_alpha_matches_brute_force_and_is_fireable(self):
        opt = optimiser(self.MECH, 'alpha', hs=('Single', 'Double'))
        r = select(opt.run(None), opt.goal, 1)[0]
        self.assertAlmostEqual(r.scores[0], brute_force(opt, 'alpha'))
        self.assertLess(r.build.aheat, r.cap)

    def test_builds_respect_tonnage(self):
        opt = optimiser(self.MECH, 'dps', hs=('Single', 'Double'))
        for r in opt.run(None):
            self.assertLessEqual(r.tons + r.hs_tons, opt.free + 1e-9)

    def test_pareto_frontier_is_not_dominated(self):
        opt = optimiser(self.MECH, 'pareto', hs=('Single', 'Double'))
        front = opt.run(None)
        for a in front:
            for b in front:
                if a is not b:
                    self.assertFalse(b.scores[0] >= a.scores[0] and b.scores[1] >= a.scores[1]
                                     and b.scores != a.scores)


class SpareTonnage(unittest.TestCase):
    def test_fill_keeps_the_score_and_uses_spare_tonnage(self):
        m = mech({'Energy-L': 1}, tons=60)
        opt = optimiser(m, 'alpha', hs=('Single',))
        r = select(opt.run(None), opt.goal, 1)[0]
        f = fill.complete(opt, r, fill.STEPS)
        self.assertEqual(f.scores, r.scores)
        self.assertGreaterEqual(f.hs_tons, r.hs_tons)
        self.assertLessEqual(f.tons + f.hs_tons + (f.armor_tons or 0), opt.free + 1e-9)

    def test_fill_adds_ammunition_to_ballistics(self):
        m = mech({'Ballistic-L': 1}, tons=60)
        opt = optimiser(m, 'alpha')
        r = select(opt.run(None), opt.goal, 1)[0]
        f = fill.complete(opt, r, ('ammo',))
        self.assertGreater(sum(f.ammo_extra.values()), 0)

    def test_parse(self):
        self.assertEqual(fill.parse('none'), ())
        self.assertEqual(fill.parse('armor,ammo'), ('armor', 'ammo'))
        with self.assertRaises(ValueError):
            fill.parse('ammo,ammo')


class Upgrades(unittest.TestCase):
    T = {'dmg-e': upgrades.Trait('X_Trait1', 'dmg-e', 'Energy Damage', 'X', 1, 1,
                                 ((('dmg',), 0.1, ('Weapon.Energy',)),), {}, '')}

    def test_damage_upgrade_raises_alpha(self):
        m = mech({'Energy-L': 1})
        opt = optimiser(m, 'alpha')
        base = select(opt.run(self.T), opt.goal, 1)[0].scores[0]
        boosted = select(opt.run(self.T, fixed=(self.T['dmg-e'],)), opt.goal, 1)[0].scores[0]
        self.assertAlmostEqual(boosted, base * 1.1)

    def test_upgrade_covers_by_tag_prefix(self):
        self.assertTrue(upgrades.covers(('Weapon.Energy',), 'Weapon.Energy.Laser.Test'))
        self.assertFalse(upgrades.covers(('Weapon.Energy',), 'Weapon.EnergyX'))


class DataVersion(unittest.TestCase):
    """datadir.staleness compares source.json with the pak it names (here, a small stand-in file)."""

    def setUp(self):
        import json, tempfile, time
        from mw5opt import datadir
        self.datadir, self.json, self.time = datadir, json, time
        self.tmp = tempfile.TemporaryDirectory()
        self.pak = os.path.join(self.tmp.name, 'game.pak')
        with open(self.pak, 'wb') as f:
            f.write(b'0' * 100)

    def tearDown(self):
        self.datadir.use(None)
        self.tmp.cleanup()

    def record(self, **changes):
        st = os.stat(self.pak)
        src = {'pak': self.pak, 'pak_size': st.st_size,
               'pak_modified': self.time.strftime('%Y-%m-%d %H:%M', self.time.localtime(st.st_mtime))}
        src.update(changes)
        with open(os.path.join(self.tmp.name, 'source.json'), 'w') as f:
            self.json.dump(src, f)
        self.datadir.use(self.tmp.name)

    def test_matching_pak_gives_no_warning(self):
        self.record()
        self.assertIsNone(self.datadir.staleness())

    def test_changed_pak_gives_a_warning(self):
        self.record(pak_size=99)
        self.assertIn('run mw5-data again', self.datadir.staleness())

    def test_unreachable_pak_gives_no_warning(self):
        self.record(pak=os.path.join(self.tmp.name, 'missing.pak'))
        self.assertIsNone(self.datadir.staleness())

    def test_missing_record_gives_a_warning(self):
        self.datadir.use(self.tmp.name)
        self.assertIn('no source.json', self.datadir.staleness())


@unittest.skipUnless(shutil.which('cbc'), 'the cbc program is not installed')
class MilpAgreesWithSearch(unittest.TestCase):
    def test_cbc_cli_matches_python(self):
        from mw5opt import backend
        m = mech({'Energy-L': 1, 'Energy-M': 1, 'Ballistic-L': 1})
        for goal in ('alpha', 'dps'):
            p = backend.Problem(m, WEAPONS, GOALS[goal], ('Single', 'Double'), 1.0, 3, True, {}, (), False, 1)
            py = backend.get('python').run(p)[0][0].scores[0]
            cbc = backend.get('cbc-cli').run(p)[0][0].scores[0]
            self.assertAlmostEqual(py, cbc, places=6)


@unittest.skipUnless(os.environ.get('MW5OPT_DATA'), 'set MW5OPT_DATA to a generated data folder')
class RealData(unittest.TestCase):
    """Known results on the game data of the patch of 2026-10-27 (see the README's examples)."""

    def best(self, *args):
        import contextlib, io
        from mw5opt import optimize
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            optimize.main(list(args) + ['--top', '1'])
        line = next(l for l in out.getvalue().splitlines() if l.startswith('#1'))
        return float(line.split()[2].rstrip(',') if 'alpha' in line.split()[1] else line.split()[3])

    def test_every_base_weapon_asset_is_modelled(self):
        # every mech weapon asset that is not a tier file (_Lvl<n>) must give a record, whatever its file name
        import json, re
        from mw5opt import datadir, model
        datadir.use(os.environ['MW5OPT_DATA'])
        with open(datadir.path('weapons.json')) as f:
            raw = json.load(f)
        st = model.slot_types()
        keys = set()
        for path, objs in raw.items():
            e = next((v for v in objs.values() if str(v.get('_class', '')).endswith('WeaponDataAsset')), None)
            if not e or re.search(r'(?i)_lvl\d+$', path):
                continue
            slot = st.get((model.asset_name(e.get('WeaponSlotTypeAssetId')) or '').lower())
            kind = e['_class'].replace('MW', '').replace('WeaponDataAsset', '')
            if kind in ('Projectile', 'Missile', 'Trace') and slot and slot['type'] in ('Energy', 'Ballistic', 'Missile'):
                keys.add((e.get('Stats') or {}).get('KeyName'))
        modelled = {w['name'] for w in model.weapons(1)[0]}
        self.assertEqual(keys - modelled, set())

    def test_stock_equipment_dates(self):
        from mw5opt import availability, datadir, model
        datadir.use(os.environ['MW5OPT_DATA'])
        M = {m['key']: m for m in model.mechs()}
        self.assertEqual(availability.stock_years(M['AS7-D-H'])['IS double heat sinks'], 3040)
        self.assertLessEqual(max(availability.stock_years(M['AS7-D-H']).values()), 3061)
        self.assertLessEqual(max(availability.stock_years(M['MAD-3R']).values()), 3025)   # a 3025-era mech

    def test_every_weapon_belongs_to_a_specific_class(self):
        from mw5opt import datadir, model, weaponclass
        datadir.use(os.environ['MW5OPT_DATA'])
        W = model.weapons(1)[0]
        wide = ('energy', 'ballistic', 'missile', 'laser', 'autocannon')
        found = set().union(*(weaponclass.members(c, W) for c in weaponclass.CLASSES if c not in wide))
        self.assertEqual({w['name'] for w in W} - found, set())
        for c in weaponclass.CLASSES:
            self.assertTrue(weaponclass.members(c, W), c)

    def test_every_weapon_belongs_to_a_tech_option(self):
        from mw5opt import datadir, model
        from mw5opt.optimize import TECH
        datadir.use(os.environ['MW5OPT_DATA'])
        self.assertEqual({w['techbase'] for w in model.weapons(1)[0]} - set(TECH['all']), set())

    def test_mad_4a(self):
        self.assertAlmostEqual(self.best('MAD-4A', '--goal', 'alpha'), 84.0, places=2)
        self.assertAlmostEqual(self.best('MAD-4A', '--goal', 'dps', '--min-range', '300'), 16.01, places=2)


if __name__ == '__main__':
    unittest.main()
