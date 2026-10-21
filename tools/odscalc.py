"""Tiny evaluator for the ODF formulas used in the Mech Builder (no LibreOffice needed).

  python3 -I tools/odscalc.py FILE.ods check            -> compare every formula with its cached value
  python3 -I tools/odscalc.py FILE.ods eval SHEET A1 ... -> print computed values
Supports: + - * / ^ & comparisons, unary minus, %, cell/range refs (same or other sheet),
SUM MAX MIN IF IFERROR OR AND NOT ROUND VLOOKUP CONCAT(ENATE) COM.MICROSOFT.CEILING.
"""
import sys, re, zipfile, math, xml.etree.ElementTree as ET

T = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
X = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
O = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'


class Err(Exception):
    pass


def col_num(s):
    n = 0
    for ch in s:
        n = n * 26 + ord(ch) - 64
    return n


def load(path):
    root = ET.fromstring(zipfile.ZipFile(path).read('content.xml'))
    sheets = {}
    for t in root.iter(T + 'table'):
        cells, r = {}, 0
        for row in t.iter(T + 'table-row'):
            rrep = int(row.get(T + 'number-rows-repeated', '1'))
            c = 0; rowcells = []
            for cell in row:
                if cell.tag not in (T + 'table-cell', T + 'covered-table-cell'):
                    continue
                crep = int(cell.get(T + 'number-columns-repeated', '1'))
                f = cell.get(T + 'formula')
                vt = cell.get(O + 'value-type')
                if vt in ('float', 'percentage', 'currency'):
                    v = float(cell.get(O + 'value'))
                elif vt == 'boolean':
                    v = cell.get(O + 'boolean-value') == 'true'
                elif vt == 'string':
                    v = cell.get(O + 'string-value')
                    if v is None:
                        v = '\n'.join(''.join(p.itertext()) for p in cell.findall(X + 'p'))
                else:
                    v = None
                if f or v is not None:
                    for k in range(min(crep, 64)):
                        rowcells.append((c + k + 1, f, v))
                c += crep
            for k in range(min(rrep, 2) if rowcells else 0):
                for cc, f, v in rowcells:
                    cells[(r + k + 1, cc)] = (f, v)
            r += rrep
        sheets[t.get(T + 'name')] = cells
    return sheets


TOK = re.compile(r'\s*(?:(\[[^\]]*\])|("(?:[^"]|"")*")|(\d+\.?\d*(?:[eE][-+]?\d+)?)|'
                 r'([A-Za-z_][A-Za-z0-9_.]*)\s*(?=\()|(<>|<=|>=|[-+*/^&=<>();%]))')
REF = re.compile(r"\[\$?'?([^.'\]]*)'?\.\$?([A-Z]+)\$?(\d+)(?::\.\$?([A-Z]+)\$?(\d+))?\]")


class Calc:
    def __init__(self, sheets):
        self.s = sheets; self.memo = {}; self.stack = set()

    def value(self, sheet, r, c):
        key = (sheet, r, c)
        if key in self.memo:
            return self.memo[key]
        f, v = self.s.get(sheet, {}).get((r, c), (None, None))
        if f:
            if key in self.stack:
                raise Err('circular')
            self.stack.add(key)
            try:
                v = self.formula(f, sheet)
            except Err as e:
                v = Err(str(e))
            finally:
                self.stack.discard(key)
        self.memo[key] = v
        return v

    def formula(self, f, sheet):
        src = f.split(':', 1)[1].lstrip('=') if f.startswith('of:') else f.lstrip('=')
        saved = (getattr(self, 'toks', None), getattr(self, 'i', 0), getattr(self, 'sheet', None))
        self.toks = [m for m in TOK.findall(src)]; self.i = 0; self.sheet = sheet
        try:
            out = self.expr(0)
        finally:
            self.toks, self.i, self.sheet = saved  # referenced cells are evaluated re-entrantly
        if isinstance(out, list):
            out = out[0][0] if out and out[0] else None
        return out

    # ---- parsing (precedence climbing)
    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else ('', '', '', '', '')

    def take(self):
        t = self.peek(); self.i += 1; return t

    BIN = {'=': 1, '<>': 1, '<': 1, '>': 1, '<=': 1, '>=': 1, '&': 2, '+': 3, '-': 3, '*': 4, '/': 4, '^': 5}

    def expr(self, prec):
        left = self.unary()
        while True:
            op = self.peek()[4]
            if op not in self.BIN or self.BIN[op] < prec + (0 if prec == 0 else 0) or self.BIN[op] <= prec - 1:
                if op not in self.BIN or self.BIN[op] < prec:
                    break
            if self.BIN[op] < prec:
                break
            self.take()
            right = self.expr(self.BIN[op] + (0 if op == '^' else 1))
            left = self.binop(op, left, right)
        return left

    def unary(self):
        t = self.peek()
        if t[4] == '-':
            self.take(); return -self.num(self.unary())
        if t[4] == '+':
            self.take(); return self.unary()
        v = self.primary()
        if self.peek()[4] == '%':
            self.take(); v = self.num(v) / 100
        return v

    def primary(self):
        ref, s, n, fn, op = self.take()
        if ref:
            return self.ref(ref)
        if s:
            return s[1:-1].replace('""', '"')
        if n:
            return float(n)
        if fn:
            self.take()  # (
            args = []
            if self.peek()[4] != ')':
                while True:
                    start = self.i
                    try:
                        args.append(('v', self.expr(0)))
                    except Err as e:
                        args.append(('e', Err(str(e))))
                        depth = 0  # skip to the end of this argument
                        while self.i < len(self.toks):
                            o = self.peek()[4]
                            if o == '(': depth += 1
                            elif o == ')':
                                if depth == 0: break
                                depth -= 1
                            elif o == ';' and depth == 0: break
                            self.i += 1
                    if self.peek()[4] == ';':
                        self.take(); continue
                    break
            self.take()  # )
            return self.call(fn.upper(), args)
        if op == '(':
            v = self.expr(0); self.take(); return v
        raise Err(f'parse {op!r}')

    def ref(self, text):
        m = REF.match(text)
        if not m:
            raise Err('ref ' + text)
        sh = m.group(1) or self.sheet
        c1, r1 = col_num(m.group(2)), int(m.group(3))
        if m.group(4):
            c2, r2 = col_num(m.group(4)), int(m.group(5))
            return [[self.value(sh, r, c) for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)]
        v = self.value(sh, r1, c1)
        if isinstance(v, Err):
            raise v
        return v

    # ---- semantics
    def num(self, v):
        if isinstance(v, list): v = v[0][0]
        if isinstance(v, Err): raise v
        if v is None or v == '': return 0.0
        if isinstance(v, bool): return float(v)
        if isinstance(v, str):  # like LibreOffice: only plain numerals convert ("INF" does not)
            if not re.fullmatch(r'\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*', v): raise Err('#VALUE')
            return float(v)
        return float(v)

    def binop(self, op, a, b):
        if op == '&':
            return self.text(a) + self.text(b)
        if op in ('=', '<>', '<', '>', '<=', '>='):
            a = '' if a is None else a; b = '' if b is None else b
            if isinstance(a, list): a = a[0][0]
            if isinstance(b, list): b = b[0][0]
            if isinstance(a, str) != isinstance(b, str):
                if a == '' or b == '':
                    a = a if a != '' else 0.0; b = b if b != '' else 0.0
                    if isinstance(a, str) or isinstance(b, str):
                        return op == '<>'
                else:
                    return {'=': False, '<>': True}.get(op, isinstance(a, str) if op in ('>', '>=') else isinstance(b, str))
            if isinstance(a, str): a, b = a.lower(), b.lower()
            return {'=': a == b, '<>': a != b, '<': a < b, '>': a > b, '<=': a <= b, '>=': a >= b}[op]
        x, y = self.num(a), self.num(b)
        if op == '+': return x + y
        if op == '-': return x - y
        if op == '*': return x * y
        if op == '/':
            if y == 0: raise Err('#DIV/0')
            return x / y
        if op == '^': return x ** y

    def text(self, v):
        if isinstance(v, list): v = v[0][0]
        if isinstance(v, Err): raise v
        if v is None: return ''
        if isinstance(v, float): return f'{v:g}'
        return str(v)

    def flat(self, args):
        for kind, v in args:
            if kind == 'e': raise v[1] if isinstance(v, tuple) else v
            if isinstance(v, list):
                for row in v:
                    for x in row:
                        if isinstance(x, Err): raise x
                        if isinstance(x, (int, float)) and not isinstance(x, bool): yield float(x)
            else:
                yield self.num(v)

    def call(self, fn, args):
        val = lambda k: (_ for _ in ()).throw(args[k][1]) if args[k][0] == 'e' else args[k][1]
        if fn == 'IFERROR':
            if args[0][0] == 'e' or isinstance(args[0][1], Err): return val(1)
            return args[0][1]
        if fn == 'IF':
            c = val(0)
            if isinstance(c, str): c = c != ''
            if self.num(c) if not isinstance(c, bool) else c:
                return val(1) if len(args) > 1 else True
            return val(2) if len(args) > 2 else False
        if fn == 'SUM': return sum(self.flat(args))
        if fn == 'MAX': return max(list(self.flat(args)) or [0])
        if fn == 'MIN': return min(list(self.flat(args)) or [0])
        if fn == 'OR': return any(bool(self.num(val(k))) if not isinstance(val(k), bool) else val(k) for k in range(len(args)))
        if fn == 'AND': return all(bool(self.num(val(k))) if not isinstance(val(k), bool) else val(k) for k in range(len(args)))
        if fn == 'NOT': v = val(0); return not (v if isinstance(v, bool) else self.num(v))
        if fn == 'ROUND':
            x, d = self.num(val(0)), int(self.num(val(1))) if len(args) > 1 else 0
            return math.floor(x * 10 ** d + 0.5) / 10 ** d if x >= 0 else -math.floor(-x * 10 ** d + 0.5) / 10 ** d
        if fn in ('CONCAT', 'CONCATENATE'): return ''.join(self.text(val(k)) for k in range(len(args)))
        if fn == 'COM.MICROSOFT.CEILING':
            x, s = self.num(val(0)), self.num(val(1))
            return math.ceil(x / s) * s if s else 0.0
        if fn == 'VLOOKUP':
            key, table, idx = val(0), val(1), int(self.num(val(2)))
            exact = len(args) < 4 or not self.num(val(3))
            if isinstance(key, list): key = key[0][0]
            for row in table:
                k = row[0]
                if k is None: continue
                if (isinstance(k, str) and isinstance(key, str) and k.lower() == key.lower()) or (
                        not isinstance(k, str) and not isinstance(key, str) and k == key):
                    v = row[idx - 1]
                    if isinstance(v, Err): raise v
                    return 0.0 if v is None else v
            if exact: raise Err('#N/A')
            raise Err('#N/A approx')
        raise Err('unsupported ' + fn)


def close(a, b):
    if isinstance(a, float) and isinstance(b, (int, float)) and not isinstance(b, bool):
        return abs(a - b) <= 1e-4 * max(1, abs(a), abs(b))
    return str(a) == str(b)


if __name__ == '__main__':
    path, cmd = sys.argv[1], sys.argv[2]
    sheets = load(path); calc = Calc(sheets)
    if cmd == 'check':
        only = sys.argv[3:] or list(sheets)
        for sh in only:
            bad = n = 0
            for (r, c), (f, v) in sorted(sheets[sh].items()):
                if not f: continue
                n += 1
                got = calc.value(sh, r, c)
                if isinstance(got, Err) or not close(got, v):
                    bad += 1
                    if bad <= 8:
                        cl = ''
                        k = c
                        while k: k, rem = divmod(k - 1, 26); cl = chr(65 + rem) + cl
                        print(f'  {sh}!{cl}{r}: cached={v!r} computed={got!r} {f[:110]}')
            print(f'{sh}: {n} formulas, {bad} differ')
    else:
        sh = sys.argv[3]
        for a in sys.argv[4:]:
            m = re.match(r'([A-Z]+)(\d+)', a)
            print(a, calc.value(sh, int(m.group(2)), col_num(m.group(1))))
