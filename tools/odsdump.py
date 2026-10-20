"""Print cells of an .ods sheet with A1 addresses, cached values and formulas.

  python3 -I tools/odsdump.py FILE.ods SHEET [first_row [last_row [max_col]]]
"""
import sys, zipfile, xml.etree.ElementTree as ET

T = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
X = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
O = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'


def col_letter(i):
    s = ''
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def rows(table, max_col=200):
    """Yield (row_number, [(col, cell_element)]) with repeats expanded (capped)."""
    rn = 0
    for r in table.iter(T + 'table-row'):
        rep = int(r.get(T + 'number-rows-repeated', '1'))
        cells, c = [], 0
        for cell in r:
            if cell.tag not in (T + 'table-cell', T + 'covered-table-cell'):
                continue
            crep = int(cell.get(T + 'number-columns-repeated', '1'))
            for _ in range(min(crep, max_col - c)):
                cells.append((c, cell)); c += 1
            if c >= max_col:
                break
        for _ in range(min(rep, 5)):
            rn += 1
            yield rn, cells
        rn += max(0, rep - 5)


def text(cell):
    return ' '.join(''.join(p.itertext()) for p in cell.findall(X + 'p'))


if __name__ == '__main__':
    f, sheet = sys.argv[1], sys.argv[2]
    lo = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    hi = int(sys.argv[4]) if len(sys.argv) > 4 else lo + 5
    mc = int(sys.argv[5]) if len(sys.argv) > 5 else 60
    root = ET.fromstring(zipfile.ZipFile(f).read('content.xml'))
    for t in root.iter(T + 'table'):
        if t.get(T + 'name') != sheet:
            continue
        for rn, cells in rows(t, mc):
            if rn < lo: continue
            if rn > hi: break
            for c, cell in cells:
                v, fm = text(cell), cell.get(T + 'formula')
                if v or fm:
                    print(f'{col_letter(c)}{rn}\t{v!r}\t{fm or ""}')
