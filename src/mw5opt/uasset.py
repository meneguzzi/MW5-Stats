"""Decode cooked UE4 (4.2x, tagged-property) assets to JSON.

  uasset.py FILE.uasset            -> JSON of every export to stdout
DataTable exports become {"Rows": {rowName: {...}}}. Unknown values fall back to hex.
"""
import sys, struct, json, io, os

NATIVE = {  # struct name -> fn(reader) for binary-serialized structs
    'Vector': lambda r: dict(zip('XYZ', r.unpack('<3f'))),
    'Vector2D': lambda r: dict(zip('XY', r.unpack('<2f'))),
    'Vector4': lambda r: dict(zip('XYZW', r.unpack('<4f'))),
    'Rotator': lambda r: dict(zip(('Pitch', 'Yaw', 'Roll'), r.unpack('<3f'))),
    'Quat': lambda r: dict(zip('XYZW', r.unpack('<4f'))),
    'LinearColor': lambda r: dict(zip('RGBA', r.unpack('<4f'))),
    'Color': lambda r: dict(zip('BGRA', r.unpack('<4B'))),
    'IntPoint': lambda r: dict(zip('XY', r.unpack('<2i'))),
    'Guid': lambda r: r.read(16).hex(),
    'DateTime': lambda r: r.unpack('<q')[0],
    'Timespan': lambda r: r.unpack('<q')[0],
    'GameplayTagContainer': lambda r: [r.name() for _ in range(r.unpack('<i')[0])],
    'SoftObjectPath': lambda r: r.softpath(),
    'SoftClassPath': lambda r: r.softpath(),
}


class R:
    def __init__(self, data, names, imports, exports):
        self.b = io.BytesIO(data); self.names = names
        self.imports = imports; self.exports = exports

    def read(self, n): return self.b.read(n)
    def tell(self): return self.b.tell()
    def seek(self, p): self.b.seek(p)
    def unpack(self, fmt):
        return struct.unpack(fmt, self.b.read(struct.calcsize(fmt)))

    def fstr(self):
        n, = self.unpack('<i')
        if n == 0: return ''
        if n < 0: return self.b.read(-n * 2).decode('utf-16-le').rstrip('\0')
        return self.b.read(n).decode('utf-8', 'replace').rstrip('\0')

    def name(self):
        i, num = self.unpack('<ii')
        s = self.names[i]
        return f'{s}_{num - 1}' if num else s

    def obj(self):
        i, = self.unpack('<i')
        if i < 0: return self.imports[-i - 1]
        if i > 0: return self.exports[i - 1]
        return None

    def softpath(self):
        p = self.name(); sub = self.fstr()
        return p + (':' + sub if sub else '')

    # ---- tagged properties ----
    def props(self, end=None):
        out = {}
        while end is None or self.tell() < end:
            n = self.name()
            if n == 'None': break
            t = self.name()
            size, idx = self.unpack('<ii')
            extra = {}
            if t == 'StructProperty':
                extra['struct'] = self.name(); self.read(16)
            elif t == 'BoolProperty':
                extra['bool'] = self.read(1)[0]
            elif t in ('ByteProperty', 'EnumProperty'):
                extra['enum'] = self.name()
            elif t in ('ArrayProperty', 'SetProperty'):
                extra['inner'] = self.name()
            elif t == 'MapProperty':
                extra['inner'] = self.name(); extra['value'] = self.name()
            if self.read(1)[0]: self.read(16)
            start = self.tell()
            try:
                v = self.value(t, size, extra)
            except Exception as e:
                self.seek(start); v = {'_raw': self.read(size).hex(), '_err': str(e)}
            if self.tell() != start + size:  # resync on any mis-parse
                self.seek(start); v = {'_raw': self.read(size).hex(), '_type': t, **extra}
            key = n if idx == 0 else f'{n}[{idx}]'
            out[key] = v
        return out

    def value(self, t, size, ex, in_container=False):
        if t == 'BoolProperty': return bool(ex['bool']) if not in_container else bool(self.read(1)[0])
        if t == 'FloatProperty': return round(self.unpack('<f')[0], 6)
        if t == 'DoubleProperty': return self.unpack('<d')[0]
        if t == 'IntProperty': return self.unpack('<i')[0]
        if t == 'UInt32Property': return self.unpack('<I')[0]
        if t == 'Int64Property': return self.unpack('<q')[0]
        if t == 'UInt16Property': return self.unpack('<H')[0]
        if t == 'Int16Property': return self.unpack('<h')[0]
        if t == 'Int8Property': return self.unpack('<b')[0]
        if t == 'StrProperty': return self.fstr()
        if t == 'NameProperty': return self.name()
        if t in ('ObjectProperty', 'ClassProperty', 'InterfaceProperty', 'WeakObjectProperty',
                 'LazyObjectProperty'): return self.obj()
        if t in ('SoftObjectProperty', 'SoftClassProperty'): return self.softpath()
        if t == 'EnumProperty': return self.name()
        if t == 'ByteProperty':
            if ex.get('enum', 'None') == 'None' or (in_container and size == 1):
                return self.read(1)[0]
            return self.name()
        if t == 'TextProperty': return self.text()
        if t == 'StructProperty': return self.struct(ex['struct'], size)
        if t in ('ArrayProperty', 'SetProperty'):
            if t == 'SetProperty': self.unpack('<i')
            n, = self.unpack('<i'); inner = ex['inner']
            if inner == 'StructProperty':
                self.name(); self.name(); isz, _ = self.unpack('<ii')
                sname = self.name(); self.read(16)
                if self.read(1)[0]: self.read(16)
                return [self.struct(sname, None) for _ in range(n)]
            return [self.value(inner, None, {'enum': 'x'}, True) for _ in range(n)]
        if t == 'MapProperty':
            self.unpack('<i'); n, = self.unpack('<i')
            kt, vt = ex['inner'], ex['value']
            res = {}
            for _ in range(n):
                k = self.value(kt, None, {'enum': 'x'}, True) if kt != 'StructProperty' else self.props()
                v = self.value(vt, None, {'enum': 'x'}, True) if vt != 'StructProperty' else self.props()
                res[json.dumps(k) if not isinstance(k, str) else k] = v
            return res
        raise ValueError('unhandled ' + t)

    def struct(self, sname, size):
        if sname in NATIVE: return NATIVE[sname](self)
        if sname == 'RichCurveKey':
            mode, tmode, tw = self.read(3)
            tm, v, at, aw, lt, lw = self.unpack('<6f')
            return {'Time': tm, 'Value': v}
        return self.props()

    def text(self):
        flags, = self.unpack('<I'); ht = self.unpack('<b')[0]
        if ht == -1:
            if self.read(1)[0] if False else self.unpack('<i')[0]: return self.fstr()
            return ''
        if ht == 0:
            ns = self.fstr(); key = self.fstr(); src = self.fstr()
            return src
        if ht == 11:  # StringTableEntry
            tbl = self.name(); key = self.fstr()
            return f'{tbl}:{key}'
        raise ValueError('text history %d' % ht)


def load(path):
    h = open(path, 'rb').read()
    exp_path = path[:-7] + '.uexp'
    body = open(exp_path, 'rb').read() if os.path.exists(exp_path) else b''
    b = io.BytesIO(h)
    u = lambda f: struct.unpack(f, b.read(struct.calcsize(f)))
    tag, legacy = u('<Ii'); assert tag == 0x9E2A83C1
    if legacy != -4: u('<i')
    ue4, lic = u("<ii")
    ue4 = ue4 or 522  # unversioned cook: assume UE 4.26
    ncv, = u('<i'); b.read(ncv * 20)
    total_hdr, = u('<i')
    n, = u('<i'); b.read(n if n >= 0 else -n * 2)  # folder name
    pflags, = u('<I')
    name_count, name_off = u('<ii')
    if ue4 >= 516 and not (pflags & 0x80000000):  # localization id, absent when cooked
        n, = u('<i'); b.read(n if n >= 0 else -n * 2)
    if ue4 >= 459: u('<ii')
    exp_count, exp_off, imp_count, imp_off = u('<iiii')
    # names
    b.seek(name_off); names = []
    for _ in range(name_count):
        n, = u('<i')
        s = b.read(n).decode('latin-1') if n >= 0 else b.read(-n * 2).decode('utf-16-le')
        names.append(s.rstrip('\0')); b.read(4)
    nm = lambda: (lambda i, k: names[i] + (f'_{k-1}' if k else ''))(*u('<ii'))
    b.seek(imp_off); imports = []
    for _ in range(imp_count):
        cpkg = nm(); cls = nm(); outer, = u('<i'); oname = nm()
        imports.append(oname)
    b.seek(exp_off); exports = []
    for _ in range(exp_count):
        cls, sup, tmpl, outer = u('<iiii'); oname = nm(); oflags, = u('<I')
        ssize, soff = u('<qq')
        b.read(4 * 3)  # forced export, not for client, not for server
        b.read(16); b.read(4)  # package guid, package flags
        b.read(4)  # not always loaded for editor game
        b.read(4)  # is asset
        b.read(4 * 5)  # dependency indices
        exports.append({'name': oname, 'class': cls, 'size': ssize, 'off': soff, 'flags': oflags})
    data = h + body
    exnames = [e['name'] for e in exports]
    clsname = lambda i: imports[-i - 1] if i < 0 else (exnames[i - 1] if i > 0 else None)
    out = {}
    for e in exports:
        r = R(data, names, imports, exnames)
        r.seek(e['off']); end = e['off'] + e['size']
        obj = {'_class': clsname(e['class'])}
        obj.update(r.props(end))
        if not (e['flags'] & 0x10):  # not CDO: bool HasGuid (+ guid)
            if r.tell() + 4 <= end and r.unpack('<i')[0]: r.read(16)
        if obj['_class'] in ('DataTable', 'CompositeDataTable') or 'DataTable' in str(obj['_class']):
            rows = {}
            nrows, = r.unpack('<i')
            for _ in range(nrows):
                rn = r.name(); rows[rn] = r.props()
            obj['Rows'] = rows
        out[e['name']] = obj
    return out


if __name__ == '__main__':
    json.dump(load(sys.argv[1]), sys.stdout, indent=1, default=str)
