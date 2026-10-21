"""Evaluate a build in the rebuilt MechBuilder sheet without LibreOffice.

  python3 -I tools/verify_build.py "MARAUDER II MAD-4A" 1.8 D12=BinaryLaser:3 D14=MediumPulseLaser:2

Arguments: mech name (as in MechStatsSummary column B), cooling (MechBuilder F9), then one
CELL=WEAPON:QTY per weapon row (D12..D35; quantity goes in column F of the same row).
Prints the MechBuilder outputs. The file itself is not modified.
"""
import sys, os, re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import odscalc

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'MW5 Mech Builder (rebuilt).ods')
OUT = [('S12', 'Alpha damage'), ('S3', 'All-out damage'), ('S6', 'All-out DPS'), ('K36', 'Heat/second'),
       ('I9', 'Heat capacity'), ('S9', 'All-out duration (s)'), ('K9', 'Weapon uptime'), ('S15', 'Sustained DPS'),
       ('H37', 'Tons used'), ('L9', 'Free tonnage after max armor'), ('N9', 'Armor % of max')]


def main():
    mech, cooling, cells = sys.argv[1], float(sys.argv[2]), sys.argv[3:]
    sheets = odscalc.load(FILE)
    mb = sheets['MechBuilder']

    def put(addr, v):
        m = re.match(r'([A-Z]+)(\d+)$', addr)
        mb[(int(m.group(2)), odscalc.col_num(m.group(1)))] = (None, v)
    put('B9', mech); put('F9', cooling)
    for r in range(12, 36):
        put(f'D{r}', ''); put(f'F{r}', 0.0)
    for c in cells:
        addr, rest = c.split('='); weapon, qty = rest.split(':')
        put(addr, weapon); put('F' + addr[1:], float(qty))
    calc = odscalc.Calc(sheets)
    for addr, label in OUT:
        m = re.match(r'([A-Z]+)(\d+)$', addr)
        v = calc.value('MechBuilder', int(m.group(2)), odscalc.col_num(m.group(1)))
        print(f'{label:32s} {v:.2f}' if isinstance(v, float) else f'{label:32s} {v}')


if __name__ == '__main__':
    main()
