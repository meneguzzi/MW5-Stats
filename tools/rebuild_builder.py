"""Rebuild the data sheets of 'MW5 Mech Builder.ods' from gamedata/ (see tools/model.py).

  python3 -I tools/rebuild_builder.py ["MW5 Mech Builder.ods"] ["MW5 Mech Builder (rebuilt).ods"]

The source file is only read. Every sheet not listed in REPLACED is copied byte for byte;
MechBuilder and MechComparor keep their formulas, with lookup ranges widened to the new data.
Formula cells written here carry cached values computed in Python, so the sheets display
correctly before LibreOffice recalculates. MechBuilder's own cells need one hard recalculation
(Data > Calculate > Recalculate Hard, Ctrl+Shift+F9).
"""
import sys, os, re, zipfile, datetime
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model

HERE = model.HERE
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'MW5 Mech Builder.ods')
DST = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, 'MW5 Mech Builder (rebuilt).ods')
MAXROW = 1000      # lookup ranges cover rows up to here
SIZES = ['XS', 'S', 'M', 'L', 'XL']
TYPES = ['Energy', 'Ballistic', 'Missile']


# ----------------------------------------------------------------- cell model
class F:
    """A formula with its cached value."""
    def __init__(self, formula, value):
        self.formula, self.value = formula, value


def num(v):
    return round(float(v), 6)


def cell_xml(c):
    if c is None or c == '':
        return '<table:table-cell/>'
    if isinstance(c, F):
        f = escape(c.formula, {'"': '&quot;'})
        v = c.value
        if isinstance(v, str):
            return (f'<table:table-cell table:formula="of:={f}" office:value-type="string" '
                    f'office:string-value="{escape(v, {chr(34): "&quot;"})}"><text:p>{escape(v)}</text:p></table:table-cell>')
        v = num(v)
        return (f'<table:table-cell table:formula="of:={f}" office:value-type="float" '
                f'office:value="{v!r}"><text:p>{v:g}</text:p></table:table-cell>')
    if isinstance(c, bool):
        c = 'Yes' if c else ''
        if not c:
            return '<table:table-cell/>'
    if isinstance(c, (int, float)):
        v = num(c)
        return f'<table:table-cell office:value-type="float" office:value="{v!r}"><text:p>{v:g}</text:p></table:table-cell>'
    return f'<table:table-cell office:value-type="string"><text:p>{escape(str(c))}</text:p></table:table-cell>'


def table_body(rows):
    width = max(len(r) for r in rows)
    out = [f'<table:table-column table:number-columns-repeated="{width}"/>']
    for r in rows:
        out.append('<table:table-row>' + ''.join(cell_xml(c) for c in r) + '</table:table-row>')
    return ''.join(out)


def col(n):  # 1-based column number -> letters
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def rng(sheet, last_col):
    return f'[$' + sheet + f'.$A$2:.${last_col}${MAXROW}]'


def vl(key_ref, sheet, last_col, idx, value):
    return F(f'VLOOKUP({key_ref};{rng(sheet, last_col)};{idx};0)', value)


# ------------------------------------------------------------------ mech data
def mech_sheets(M):
    LOCS = model.LOCS
    stats = [['Key', 'Name', 'Chassis', 'Variant', 'Source', 'TechBase', 'Hero', 'Tons', 'BaseTons',
              'BaseHeatCapacity', 'BaseCoolingRate', 'TurnSpeed', 'TopSpeed', 'EngineRating', 'XLEngine',
              'ArmorType', 'StructureType', 'HeatSinkType', 'EquipmentSlots']]
    health = [['Key'] + [f'MaxArmor {l}' for l in LOCS] + [f'MaxStructure {l}' for l in LOCS]]
    HP_COLS = [(t, s) for t in TYPES for s in ('L', 'M', 'S')] + [('Omni', s) for s in ('L', 'M', 'S')]
    hard = [['Key', 'Name'] + [f'{t} {s}' for t, s in HP_COLS] +
            ['Ballistic XS', 'AMS', 'Artillery', 'Hardpoints (location:type-size)']]
    for m in M:
        stats.append([m['key'], m['name'], m['chassis'], m['variant'], m['source'], m['techbase'], m['hero'],
                      m['tons'], m['basetons'], m['heatcap'], m['cooling'], m['turnspeed'], m['topspeed'],
                      m['engine'], m['xl'], m['armor'], m['structure'], m['heatsink'], m['slots']])
        health.append([m['key']] + [m['maxarmor'][l] for l in LOCS] + [m['structurepts'][l] for l in LOCS])
        hp = m['hardpoints']
        hard.append([m['key'], m['name']] + [hp.get(f'{t}-{s}', 0) for t, s in HP_COLS] +
                    [hp.get('Ballistic-XS', 0), hp.get('AMS', 0), hp.get('Artillery Missile', 0),
                     m['hardpoint_list']])
    return stats, health, hard


def summary_sheet(M, armor_per_ton):
    h1 = [''] * 44; h2 = [''] * 44; h3 = [''] * 44
    for c, v in {2: '---', 3: '---', 4: 'Tons', 5: 'BaseTons', 6: 'BaseHeatCapacity', 7: 'BaseCoolingRate',
                 8: 'TurnSpeed', 9: 'TopSpeed (km/h)', 10: 'Max Armor Tonnage', 11: 'Hardpoints', 25: 'Score',
                 27: 'ArmorType', 28: 'Max Armor', 29: 'Head', 30: 'CenterTorso', 31: 'LeftTorso',
                 32: 'RightTorso', 33: 'LeftArm', 34: 'RightArm', 35: 'LeftLeg', 36: 'RightLeg',
                 37: 'Free Tonage', 38: 'Omni Hardpoints', 41: 'Ballistic XS', 42: 'AMS', 43: 'Source',
                 44: 'TechBase'}.items():
        h1[c - 1] = v
    for c, v in {11: 'Energy', 14: 'Ballistic', 17: 'Missile', 22: 'Totals'}.items():
        h2[c - 1] = v
    for c, v in {11: 'L', 12: 'M', 13: 'S', 14: 'L', 15: 'M', 16: 'S', 17: 'L', 18: 'M', 19: 'S',
                 22: 'Energy', 23: 'Ballistic', 24: 'Missile', 38: 'L', 39: 'M', 40: 'S'}.items():
        h3[c - 1] = v
    rows = [h1, h2, h3]
    for i, m in enumerate(M):
        r = i + 4; k = f'[.$C{r}]'; hp = m['hardpoints']
        st = lambda idx, v: vl(k, 'MechStats', 'S', idx, v)
        hd = lambda idx, v: vl(k, 'MechHardpoints', 'R', idx, v)
        he = lambda idx, v: vl(k, 'MechHealthStats', 'Q', idx, v)
        h = [hp.get(f'{t}-{s}', 0) for t in TYPES for s in ('L', 'M', 'S')]
        armor_total = sum(m['maxarmor'].values())
        armor_tons = armor_total / armor_per_ton.get(m['armor'], 32.0)
        row = [i + 1, m['name'], m['key'],
               st(8, m['tons']), st(9, m['basetons']), st(10, m['heatcap']), st(11, m['cooling']),
               st(12, m['turnspeed']),
               F(f'VLOOKUP({k};{rng("MechStats", "S")};13;0)/28.125', m['topspeed'] / 28.125),
               F(f'[.AB{r}]*VLOOKUP([.AA{r}];[$ArmorStats.$A$2:.$C$20];2;0)', armor_tons)]
        row += [hd(3 + j, h[j]) for j in range(9)]
        row += ['', '',
                F(f'SUM([.K{r}:.M{r}])', sum(h[0:3])), F(f'SUM([.N{r}:.P{r}])', sum(h[3:6])),
                F(f'SUM([.Q{r}:.S{r}])', sum(h[6:9])),
                F(f'3*SUM([.K{r}]*0.5;[.N{r}];[.Q{r}])+2*SUM([.L{r}]*0.5;[.O{r}];[.R{r}])+SUM([.M{r}];[.P{r}];[.S{r}])',
                  3 * (h[0] * .5 + h[3] + h[6]) + 2 * (h[1] * .5 + h[4] + h[7]) + (h[2] + h[5] + h[8])),
                '', st(16, m['armor']), F(f'SUM([.AC{r}:.AJ{r}])', armor_total)]
        row += [he(2 + j, v) for j, v in enumerate(m['maxarmor'].values())]
        row += [F(f'[.D{r}]-[.E{r}]-[.J{r}]', m['tons'] - m['basetons'] - armor_tons)]
        row += [hd(12, hp.get('Omni-L', 0)), hd(13, hp.get('Omni-M', 0)), hd(14, hp.get('Omni-S', 0)),
                hd(15, hp.get('Ballistic-XS', 0)), hd(16, hp.get('AMS', 0)),
                st(5, m['source']), st(6, m['techbase'])]
        rows.append(row)
    return rows


# ---------------------------------------------------------------- weapon data
def weapon_order(W):
    return sorted(W, key=lambda w: (TYPES.index(w['type']), w['techbase'] == 'Clan', w['name'].lower()))


def weapon_sheets(W):
    P = [['---', 'Tonnage', 'DPS', 'HPS', 'ActualCooldown', 'CBillBaseValue', 'Cooldown', 'ProjectileNum',
          'DamagePer', 'HeatPer', 'DelayBetweenFiring', 'TimesToFire', 'AmmoPerShot', 'AmmoPerTon', 'Size',
          'MaxRange (m)', 'OptimalRange (m)', 'Speed (m/s)', 'MaxJamChance', 'TechBase', 'Source', 'Display name',
          'Quirks applied']]
    Mi = [['---', 'Tonnage', 'DPS', 'HPS', 'Actual CD', 'CBillBaseValue', 'Cooldown', 'NumOfMissiles',
           'DamagePerMissile', 'HeatGeneratedPerMissile', 'MissileInterval', 'Volleys', 'VolleyDelay',
           'AmmoPerShot', 'AmmoPerTon', 'Size', 'MaxRange (m)', 'OptimalRange (m)', 'HeatDamagePerMissile',
           'TechBase', 'Source', 'Display name', 'Quirks applied']]
    T = [['---', 'Tonnage', 'DPS', 'HPS', 'CBillBaseValue', 'Total CD', 'Cooldown', 'Duration',
          'DamageOverDuration', 'HeatDamageOverDuration', 'HeatGeneratedOverDuration', 'AmmoPerShot',
          'AmmoPerTon', 'Size', 'MaxRange (m)', 'OptimalRange (m)', 'TechBase', 'Source', 'Display name',
          'Quirks applied']]
    for w in weapon_order(W):
        aps = w['ammopershot'] if w['ammoperton'] else 0
        if w['kind'] == 'Projectile':
            r = len(P) + 1
            cyc = w['cooldown'] + (w['times'] - 1) * w['delay']
            P.append([w['name'], w['tons'],
                      F(f'[.I{r}]*[.H{r}]/[.E{r}]', w['dmg'] * w['proj'] / cyc),
                      F(f'[.J{r}]*[.H{r}]/[.E{r}]', w['heat'] * w['proj'] / cyc),
                      F(f'[.G{r}]+([.L{r}]-1)*[.K{r}]', cyc),
                      w['cbill'], w['cooldown'], w['proj'], w['dmg'], w['heat'], w['delay'], w['times'],
                      aps, w['ammoperton'], w['size'], w['maxrange'], w['optrange'], w['speed'], w['jam'],
                      w['techbase'], w['source'], w['display'], w['quirks']])
        elif w['kind'] == 'Missile':
            r = len(Mi) + 1
            per_volley = w['missiles'] / w['volleys']
            cyc = w['cooldown'] + (per_volley - 1) * w['interval'] + (w['volleys'] - 1) * w['delay']
            Mi.append([w['name'], w['tons'],
                       F(f'[.H{r}]*[.I{r}]/[.E{r}]', w['missiles'] * w['dmg'] / cyc),
                       F(f'[.H{r}]*[.J{r}]/[.E{r}]', w['missiles'] * w['heat'] / cyc),
                       F(f'[.G{r}]+([.H{r}]/[.L{r}]-1)*[.K{r}]+([.L{r}]-1)*[.M{r}]', cyc),
                       w['cbill'], w['cooldown'], w['missiles'], w['dmg'], w['heat'], w['interval'],
                       w['volleys'], w['delay'], aps, w['ammoperton'], w['size'], w['maxrange'],
                       w['optrange'], w['heatdmg'], w['techbase'], w['source'], w['display'], w['quirks']])
        else:
            r = len(T) + 1
            cyc = w['cooldown'] + w['duration']
            dps = w['dmg'] if w['duration'] == 0 else w['dmg'] / cyc
            hps = w['heat'] if w['duration'] == 0 else w['heat'] / cyc
            T.append([w['name'], w['tons'],
                      F(f'IF([.H{r}]=0;[.I{r}];[.I{r}]/[.F{r}])', dps),
                      F(f'IF([.H{r}]=0;[.K{r}];[.K{r}]/[.F{r}])', hps),
                      w['cbill'], F(f'[.G{r}]+[.H{r}]', cyc), w['cooldown'], w['duration'], w['dmg'],
                      w['heatdmg'], w['heat'], aps, w['ammoperton'], w['size'], w['maxrange'], w['optrange'],
                      w['techbase'], w['source'], w['display'], w['quirks']])
    return P, Mi, T


def weapon_summary(W, P, Mi, T):
    rows = [['---', 'Damage and Heat per Shot', '', '', '', '', 'Time Between Shots', '', '',
             'Damage and Heat Per Second', '', 'Total Tonnage including Heat Sinks and Ammo'],
            ['Name', '# of Projectiles', 'Damage/Projectile', 'Damage/Shot', 'Heat/Projectile', 'Heat / Shot',
             'Cooldown', 'Firing Duration', 'Total Cooldown', 'DPS', 'HPS', 'HS Tonnage', 'AmmoPerShot',
             'Ammo/Ton', 'Ammo Tonnage', 'Base Tonnage', 'Total Tonnage', 'Range (m)', 'Size',
             'DPS/Tonnage Efficiency', 'TechBase'],
            ['', '', '', '', '', '', '', '', '(Incl. fire duration)', '', '', '', '', '',
             '(3 min constant firing)']]
    sheet_rows = {}
    for sh, name in ((P, 'ProjectileWeaponStats'), (Mi, 'MissileWeaponStats'), (T, 'TraceWeaponStats')):
        for row in sh[1:]:
            sheet_rows[row[0]] = (name, row)
    cur = None
    for w in weapon_order(W):
        if w['type'] != cur:
            cur = w['type']; rows.append([f'{cur.upper()} WEAPONS'])
        r = len(rows) + 1; a = f'[.$A{r}]'
        sh, srow = sheet_rows[w['name']]
        val = lambda c: srow[c - 1].value if isinstance(srow[c - 1], F) else srow[c - 1]
        L = lambda c: vl(a, sh, 'W', c, val(c))
        if sh == 'ProjectileWeaponStats':
            nproj, dmgp, heatp, cd, cyc = val(8), val(9), val(10), val(7), val(5)
            ammo_c, apt_c, size_c, range_c = 13, 14, 15, 16
            B, C, E, G, I = L(8), L(9), L(10), L(7), L(5)
            Hf = F(f'VLOOKUP({a};{rng(sh, "W")};5;0)-[.G{r}]', cyc - cd)
        elif sh == 'MissileWeaponStats':
            nproj, dmgp, heatp, cd, cyc = val(8), val(9), val(10), val(7), val(5)
            ammo_c, apt_c, size_c, range_c = 14, 15, 16, 17
            B, C, E, G, I = L(8), L(9), L(10), L(7), L(5)
            Hf = F(f'VLOOKUP({a};{rng(sh, "W")};5;0)-[.G{r}]', cyc - cd)
        else:
            cd, dur = val(7), val(8)
            cyc = cd + dur
            dps, hps = val(3), val(4)
            nproj, dmgp, heatp = 1, dps * cyc, hps * cyc
            ammo_c, apt_c, size_c, range_c = 12, 13, 14, 15
            B = 1
            C = F(f'[.J{r}]*[.I{r}]', dmgp); E = F(f'[.K{r}]*[.I{r}]', heatp)
            G = L(7); Hf = L(8); I = F(f'[.G{r}]+[.H{r}]', cyc)
        dmgshot, heatshot = nproj * dmgp, nproj * heatp
        dps, hps = dmgshot / cyc, heatshot / cyc
        aps, apt = val(ammo_c), val(apt_c)
        ammo_t = 3 * aps * (60 / cyc) / apt if apt else 0
        hs_t = hps / 0.1
        total = hs_t + w['tons'] + ammo_t
        if sh == 'TraceWeaponStats':  # DPS/HPS come from the stats sheet; per-shot values derive from them
            Jf, Kf = L(3), L(4)
        else:
            Jf, Kf = F(f'[.D{r}]/[.I{r}]', dps), F(f'[.F{r}]/[.I{r}]', hps)
        rows.append([w['name'], B, C, F(f'[.B{r}]*[.C{r}]', dmgshot), E, F(f'[.B{r}]*[.E{r}]', heatshot),
                     G, Hf, I, Jf, Kf,
                     F(f'[.K{r}]/0.1', hs_t), L(ammo_c), L(apt_c),
                     F(f'IF([.N{r}]>0;3*[.M{r}]*(60/[.I{r}])/[.N{r}];0)', ammo_t), L(2),
                     F(f'[.L{r}]+[.P{r}]+[.O{r}]', total), L(range_c), L(size_c),
                     F(f'IF([.Q{r}]>0;[.J{r}]/[.Q{r}];0)', dps / total if total else 0), w['techbase']])
    return rows


def validation_sheet(W):
    order = weapon_order(W)
    fits = lambda w, t, s: w['type'] == t and SIZES.index(w['size']) <= SIZES.index(s)
    cols = [('All Weapons', [w['name'] for w in order])]
    for t, label in (('Missile', 'Missile'), ('Ballistic', 'Ballistic'), ('Energy', 'Energy')):
        for s, sl in (('L', 'Large'), ('M', 'Medium'), ('S', 'Small')):
            ws = sorted((w for w in order if fits(w, t, s)),
                        key=lambda w: (-SIZES.index(w['size']), w['techbase'] == 'Clan', w['name'].lower()))
            cols.append((f'{label} {sl}', [w['name'] for w in ws]))
    for s, sl in (('L', 'Large'), ('M', 'Medium'), ('S', 'Small')):
        cols.append((f'Omni {sl}', [w['name'] for w in order if SIZES.index(w['size']) <= SIZES.index(s)]))
    n = max(len(c[1]) for c in cols) + 1
    rows = [[c[0] for c in cols]] + [[c[1][i] if i < len(c[1]) else '' for c in cols] for i in range(n - 1)]
    return rows, {c[0]: len(c[1]) + 1 for c in cols}  # last row of each list


# ------------------------------------------------------------- ODS splicing
def replace_table(content, name, rows):
    m = re.search(r'(<table:table table:name="' + re.escape(name) + r'"[^>]*>)(.*?)(</table:table>)', content, re.S)
    assert m, name
    return content[:m.start()] + m.group(1) + table_body(rows) + m.group(3) + content[m.end():]


def insert_table_after(content, after, name, rows):
    m = re.search(r'<table:table table:name="' + re.escape(after) + r'"[^>]*>.*?</table:table>', content, re.S)
    new = f'<table:table table:name="{name}">' + table_body(rows) + '</table:table>'
    return content[:m.end()] + new + content[m.end():]


def widen(content, nmechs, list_end):
    # Lookup ranges into the rebuilt sheets (MechBuilder, MechComparor)
    content = re.sub(r'(MechStatsSummary\.\$?[A-Z]+\$?\d+:\.\$?[A-Z]+\$?)\d+', lambda m: m.group(1) + str(MAXROW), content)
    content = re.sub(r'(WeaponStatsSummary\.\$?[A-Z]+\$?\d+:\.\$?[A-Z]+\$?)\d+', lambda m: m.group(1) + '400', content)
    # Dropdown lists: mech names and weapons per hardpoint type/size
    content = content.replace('[$MechStatsSummary.$B$4:.$B$' + str(MAXROW) + ']',
                              f'[$MechStatsSummary.$B$4:.$B${nmechs + 3}]')
    for letter, label in zip('BCDEFGHIJ', ['Missile Large', 'Missile Medium', 'Missile Small', 'Ballistic Large',
                                            'Ballistic Medium', 'Ballistic Small', 'Energy Large', 'Energy Medium',
                                            'Energy Small']):
        content = re.sub(r'\[\$Validation\.\$' + letter + r'\$2:\.\$' + letter + r'\$\d+\]',
                         f'[$Validation.${letter}$2:.${letter}${list_end[label]}]', content)
    return content


OMNI_FIRST, OMNI_ROWS = 30, 6       # Omni L/M/S blocks occupy MechBuilder rows 30-35
REF_RX = re.compile(r'\[\.(\$?)([A-Z]+)(\$?)(\d+)(?::\.(\$?)([A-Z]+)(\$?)(\d+))?\]')


def shift_refs(formula):
    """Same-sheet refs: rows >= 30 move down 6; ranges ending at row 29 grow to cover the Omni rows."""
    def fix(m):
        d1, c1, e1, r1, d2, c2, e2, r2 = m.groups()
        r1 = int(r1)
        if r2 is None:
            return f'[.{d1}{c1}{e1}{r1 + OMNI_ROWS if r1 >= OMNI_FIRST else r1}]'
        r2 = int(r2)
        if r1 >= OMNI_FIRST:
            r1 += OMNI_ROWS; r2 += OMNI_ROWS
        elif r2 == OMNI_FIRST - 1:
            r2 += OMNI_ROWS
        elif r2 >= OMNI_FIRST:
            r2 += OMNI_ROWS
        return f'[.{d1}{c1}{e1}{r1}:.{d2}{c2}{e2}{r2}]'
    return REF_RX.sub(fix, formula)


def add_omni_rows(content, list_end):
    m = re.search(r'(<table:table table:name="MechBuilder"[^>]*>)(.*?)(</table:table>)', content, re.S)
    body = m.group(2)
    first_row = body.index('<table:table-row')
    head, rest = body[:first_row], body[first_row:]
    rows = re.findall(r'<table:table-row[^>]*>.*?</table:table-row>', rest, re.S)
    assert ''.join(rows) == rest[:len(''.join(rows))]
    tail = rest[len(''.join(rows)):]
    shifted = [re.sub(r'table:formula="([^"]*)"', lambda f: f'table:formula="{shift_refs(f.group(1))}"', r)
               for r in rows]
    tpl = rows[OMNI_FIRST - 3:OMNI_FIRST - 1]          # rows 28-29: the Missile Small block
    new = []
    for k, (size, col_idx) in enumerate((('L', 37), ('M', 38), ('S', 39))):
        top, bot = OMNI_FIRST + 2 * k, OMNI_FIRST + 2 * k + 1
        for j, r in enumerate(tpl):
            r = re.sub(r'\[\.(\$?[A-Z]+\$?)(28|29)\]',
                       lambda x: f'[.{x.group(1)}{top if x.group(2) == "28" else bot}]', r)
            r = r.replace('[$MechStatsSummary.$B$4:.$S$1000];18;0)', f'[$MechStatsSummary.$B$4:.$AN$1000];{col_idx};0)')
            r = r.replace('table:content-validation-name="val10"', f'table:content-validation-name="valOmni{size}"')
            r = r.replace('<text:p>S</text:p>', f'<text:p>{size}</text:p>')
            r = r.replace('office:value-type="string" calcext:value-type="string" table:number-columns-spanned="2" '
                          'table:number-rows-spanned="1"><text:p>SRM4</text:p>',
                          'table:number-columns-spanned="2" table:number-rows-spanned="1"><text:p/>')
            r = r.replace('office:value="1" calcext:value-type="float"><text:p>1</text:p>',
                          'office:value="0" calcext:value-type="float"><text:p>0</text:p>')
            new.append(r)
    rows = shifted[:OMNI_FIRST - 1] + new + shifted[OMNI_FIRST - 1:]
    # conditional formats: shift addresses, then clone the Missile Small rules for each Omni block
    def shift_addr(a):
        return re.sub(r'(MechBuilder\.\$?[A-Z]+\$?)(\d+)',
                      lambda x: x.group(1) + str(int(x.group(2)) + (OMNI_ROWS if int(x.group(2)) >= OMNI_FIRST else 0)), a)
    tail = re.sub(r'calcext:(target-range-address|base-cell-address)="([^"]*)"',
                  lambda x: f'calcext:{x.group(1)}="{shift_addr(x.group(2))}"', tail)
    tail = re.sub(r'calcext:value="([^"]*)"', lambda x: f'calcext:value="{shift_refs(x.group(1))}"', tail)
    rules = re.findall(r'<calcext:conditional-format calcext:target-range-address="[^"]*MechBuilder\.[A-Z]+2[89]\b.*?</calcext:conditional-format>', tail, re.S)
    clones = ''
    for k in range(3):
        top = OMNI_FIRST + 2 * k
        for rule in rules:
            clones += re.sub(r'(MechBuilder\.[A-Z]+|\[\.\$?[A-Z]+\$?)(28|29)\b',
                             lambda x: x.group(1) + str(top if x.group(2) == '28' else top + 1), rule)
    tail = tail.replace('</calcext:conditional-formats>', clones + '</calcext:conditional-formats>')
    body = head + ''.join(rows) + tail
    content = content[:m.start()] + m.group(1) + body + m.group(3) + content[m.end():]
    # MechBuilder ranges into MechStatsSummary must now reach column AN
    content = content.replace('[$MechStatsSummary.$B$4:.$S$1000]', '[$MechStatsSummary.$B$4:.$AN$1000]')
    vals = ''
    for k, (size, letter, label) in enumerate((('L', 'K', 'Omni Large'), ('M', 'L', 'Omni Medium'), ('S', 'M', 'Omni Small'))):
        vals += (f'<table:content-validation table:name="valOmni{size}" table:condition="of:cell-content-is-in-list('
                 f'[$Validation.${letter}$2:.${letter}${list_end[label]}])" table:allow-empty-cell="true" '
                 f'table:display-list="unsorted" table:base-cell-address="MechBuilder.D{OMNI_FIRST + 2 * k}">'
                 f'<table:error-message table:message-type="stop" table:display="true"/></table:content-validation>')
    content = content.replace('</table:content-validations>', vals + '</table:content-validations>')
    return content


def main():
    M = model.mechs(); W, _ = model.weapons()
    armor_rows = [['ArmorType', 'TonsPerPoint', 'ArmorPerTon']]
    apt = {}
    for objs in model.jl('armor.json').values():
        for k, e in objs.items():
            if e.get('_class') == 'MWArmorDataAsset':
                apt[k] = e['ArmorPerTon']
    for i, (k, v) in enumerate(sorted(apt.items())):
        armor_rows.append([k, F(f'1/[.C{i + 2}]', 1 / v), v])
    stats, health, hard = mech_sheets(M)
    P, Mi, T = weapon_sheets(W)
    val_rows, list_end = validation_sheet(W)
    with zipfile.ZipFile(SRC) as z:
        content = z.read('content.xml').decode('utf-8')
        others = [(i, z.read(i.filename)) for i in z.infolist() if i.filename != 'content.xml']
    content = replace_table(content, 'MechStats', stats)
    content = replace_table(content, 'MechHealthStats', health)
    content = insert_table_after(content, 'MechHealthStats', 'MechHardpoints', hard)
    content = replace_table(content, 'ArmorStats', armor_rows)
    content = replace_table(content, 'MechStatsSummary', summary_sheet(M, apt))
    content = replace_table(content, 'ProjectileWeaponStats', P)
    content = replace_table(content, 'MissileWeaponStats', Mi)
    content = replace_table(content, 'TraceWeaponStats', T)
    content = replace_table(content, 'WeaponStatsSummary', weapon_summary(W, P, Mi, T))
    content = replace_table(content, 'Validation', val_rows)
    content = widen(content, len(M), list_end)
    content = add_omni_rows(content, list_end)
    content = content.replace('(THIS TOOL DOES NOT INCLUDE DLC MECHS)',
                              f'(Data rebuilt from the game files on {datetime.date.today()}, all DLCs included)')
    with zipfile.ZipFile(DST, 'w') as z:
        for info, data in others:
            if info.filename == 'mimetype':
                z.writestr(info, data, compress_type=zipfile.ZIP_STORED)
        z.writestr('content.xml', content, compress_type=zipfile.ZIP_DEFLATED)
        for info, data in others:
            if info.filename != 'mimetype':
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    print(f'wrote {DST}: {len(M)} mechs, {len(W)} weapons')


if __name__ == '__main__':
    main()
