"""Minimal read-only reader for UE4 pak v11 (unencrypted, uncompressed entries).

  python -m mw5opt.pak list PAK [regex]            -> path, size
  python -m mw5opt.pak extract PAK OUTDIR [regex]  -> writes matching files under OUTDIR
                                                      (default regex: extract.EXTRACT, the files the optimiser needs)
The pak is only ever opened with mode 'rb'.
"""
import sys, os, re, struct, io

MAGIC = 0x5A6F12E1


def fstr(b):
    n, = struct.unpack('<i', b.read(4))
    if n == 0: return ''
    if n < 0:
        return b.read(-n * 2).decode('utf-16-le').rstrip('\0')
    return b.read(n).decode('latin-1').rstrip('\0')


def open_index(path):
    f = open(path, 'rb')
    f.seek(0, 2); size = f.tell()
    f.seek(size - 1024); tail = f.read()
    i = tail.rfind(struct.pack('<I', MAGIC))
    ver, ioff, isz = struct.unpack_from('<IQQ', tail, i + 4)
    assert ver == 11, ver
    f.seek(ioff); b = io.BytesIO(f.read(isz))
    mount = fstr(b)
    nent, = struct.unpack('<i', b.read(4))
    b.read(8)  # path hash seed
    if struct.unpack('<i', b.read(4))[0]: b.read(8 + 8 + 20)
    has_fdi, = struct.unpack('<i', b.read(4))
    assert has_fdi
    fdi_off, fdi_sz = struct.unpack('<qq', b.read(16)); b.read(20)
    enc_sz, = struct.unpack('<i', b.read(4))
    enc = b.read(enc_sz)
    f.seek(fdi_off); d = io.BytesIO(f.read(fdi_sz))
    files = []
    ndir, = struct.unpack('<i', d.read(4))
    for _ in range(ndir):
        dname = fstr(d)
        nf, = struct.unpack('<i', d.read(4))
        for _ in range(nf):
            fname = fstr(d)
            eo, = struct.unpack('<i', d.read(4))
            files.append((mount + dname + fname, eo))
    return f, enc, files


def decode(enc, pos):
    v, = struct.unpack_from('<I', enc, pos); pos += 4
    if (v & 0x3f) == 0x3f: pos += 4
    cmeth = (v >> 23) & 0x3f
    if v & (1 << 31): off, = struct.unpack_from('<I', enc, pos); pos += 4
    else: off, = struct.unpack_from('<Q', enc, pos); pos += 8
    if v & (1 << 30): usz, = struct.unpack_from('<I', enc, pos); pos += 4
    else: usz, = struct.unpack_from('<Q', enc, pos); pos += 8
    if cmeth: raise ValueError('compressed entry not supported')
    if v & (1 << 22): raise ValueError('encrypted entry not supported')
    return off, usz


def read_file(f, enc, eo):
    off, usz = decode(enc, eo)
    f.seek(off)
    hdr = f.read(53)  # serialized FPakEntry for an uncompressed v11 entry
    o, sz, us, cm = struct.unpack_from('<qqqi', hdr, 0)
    assert o == 0 and us == usz and cm == 0, (o, us, usz, cm)
    return f.read(usz)


def extract(pak, out, pattern=None):
    """Copy the pak entries matching `pattern` (default: extract.EXTRACT, the files the optimiser needs)
    under the folder `out`, and return how many it wrote. It only reads the pak."""
    if pattern is None:
        from .extract import EXTRACT as pattern
    rx = re.compile(pattern)
    f, enc, files = open_index(pak)
    root = os.path.realpath(out)
    n = 0
    with f:
        for p, eo in files:
            if not rx.search(p):
                continue
            dst = os.path.realpath(os.path.join(root, p.replace('../../../', '')))
            if os.path.commonpath([root, dst]) != root:     # a crafted entry name must not escape `out`
                raise ValueError(f'pak entry {p!r} would be written outside {out}')
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'wb') as o:
                o.write(read_file(f, enc, eo))
            n += 1
    return n


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2 or argv[0] not in ('list', 'extract'):
        sys.exit(__doc__)
    cmd, pak = argv[0], argv[1]
    if cmd == 'list':
        f, enc, files = open_index(pak)
        rx = re.compile(argv[2]) if len(argv) > 2 else None
        for p, eo in files:
            if rx and not rx.search(p): continue
            try: sz = decode(enc, eo)[1] if eo >= 0 else -1
            except ValueError as e: sz = str(e)
            print(p, sz)
    else:
        n = extract(pak, argv[2], argv[3] if len(argv) > 3 else None)
        print(n, 'files extracted to', argv[2])


if __name__ == '__main__':
    main()
