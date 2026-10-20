"""Convert headings and tables of a MediaWiki-rendered HTML page to Markdown.

Usage: html2md.py in.html out.md "Title" source_url
Handles rowspan/colspan by repeating cell text; nested tables are flattened into the parent cell.
"""
import sys, re, html
from html.parser import HTMLParser

SKIP = {'script', 'style', 'sup'}  # sup = citation markers


class P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []          # list of ('h', level, text) | ('t', rows)
        self.tables = []       # stack of tables: list of rows; row = list of (text, rs, cs, is_th)
        self.cell = None       # [text_parts, rs, cs, is_th]
        self.head = None       # [level, parts]
        self.skip = 0
        self.depth_cell = []   # cell stack for nested tables

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag in SKIP or 'mw-editsection' in (a.get('class') or ''):
            self.skip += 1; self._skiptag = tag; return
        if self.skip:
            if tag == getattr(self, '_skiptag', None): self.skip += 1
            return
        if re.fullmatch(r'h[2-5]', tag) and not self.tables:
            self.head = [int(tag[1]), []]
        elif tag == 'table':
            if self.cell is not None:
                self.depth_cell.append(self.cell); self.cell = None
            self.tables.append([])
        elif tag == 'tr' and self.tables:
            self.tables[-1].append([])
        elif tag in ('td', 'th') and self.tables:
            if not self.tables[-1]: self.tables[-1].append([])
            n = lambda k: int(re.sub(r'\D', '', a.get(k) or '1') or 1)
            self.cell = [[], n('rowspan'), n('colspan'), tag == 'th']
        elif tag == 'br':
            self._text(' <br> ')
        elif tag == 'img' and a.get('alt'):
            self._text(a['alt'])
        elif tag in ('li', 'p', 'div') and self.cell is not None:
            self._text(' ')

    def handle_endtag(self, tag):
        if self.skip:
            if tag == getattr(self, '_skiptag', None): self.skip -= 1
            return
        if self.head and re.fullmatch(r'h[2-5]', tag):
            t = clean(''.join(self.head[1]))
            if t: self.out.append(('h', self.head[0], t))
            self.head = None
        elif tag in ('td', 'th') and self.cell is not None and self.tables:
            c = self.cell
            self.tables[-1][-1].append((clean(''.join(c[0])), c[1], c[2], c[3]))
            self.cell = None
        elif tag == 'table' and self.tables:
            rows = self.tables.pop()
            if self.depth_cell:  # nested: flatten into parent cell
                self.cell = self.depth_cell.pop()
                self.cell[0].append(' ' + ' / '.join(' '.join(x[0] for x in r) for r in rows) + ' ')
            else:
                self.out.append(('t', rows))

    def _text(self, d):
        if self.cell is not None: self.cell[0].append(d)
        elif self.head is not None: self.head[1].append(d)

    def handle_data(self, d):
        if not self.skip: self._text(d)


def clean(s):
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'(\s*<br>\s*)+', '<br>', s).strip()
    s = re.sub(r'^(<br>)+|(<br>)+$', '', s)
    return s.replace('|', '\\|')


def grid(rows):
    g, pending = [], {}
    for r in rows:
        line, col, it = [], 0, iter(r)
        cells = list(r)
        i = 0
        while i < len(cells) or col in pending:
            if col in pending:
                txt, left, th = pending[col]
                line.append((txt, th))
                if left > 1: pending[col] = (txt, left - 1, th)
                else: del pending[col]
                col += 1; continue
            txt, rs, cs, th = cells[i]; i += 1
            for _ in range(cs):
                line.append((txt, th))
                if rs > 1: pending[col] = (txt, rs - 1, th)
                col += 1
        if line: g.append(line)
    return g


def table_md(rows):
    g = grid(rows)
    if not g: return ''
    w = max(len(r) for r in g)
    pad = lambda r: [t for t, _ in r] + [''] * (w - len(r))
    is_title = lambda r: w > 1 and len({t for t, _ in r}) == 1 and len(r) == w
    is_hdr = lambda r: all(th for _, th in r) and not is_title(r)
    # Split into segments at title rows (one colspan cell naming the weapon);
    # column-header rows are remembered and reused for later segments.
    segs, cur, head = [], None, None
    for r in g:
        if is_title(r):
            cur = [r[0][0], []]; segs.append(cur)
        elif is_hdr(r) and (cur is None or not cur[1]):
            h = pad(r)
            head = h if head is None or cur is None else [
                a if a == b else (a + ' – ' + b if a and b else a or b) for a, b in zip(head, h)]
            if cur is None: cur = [None, []]; segs.append(cur)
        else:
            if cur is None: cur = [None, []]; segs.append(cur)
            cur[1].append(pad(r))
    if head is None:
        head = segs[0][1].pop(0) if segs and segs[0][1] else [''] * w
    out = []
    for title, body in segs:
        if not body: continue
        if title: out += [f'**{title}**', '']
        out += ['| ' + ' | '.join(head) + ' |', '|' + '---|' * w]
        out += ['| ' + ' | '.join(r) + ' |' for r in body] + ['']
    return '\n'.join(out).rstrip()


src, dst, title, url = sys.argv[1:5]
p = P(); p.feed(open(src, encoding='utf-8').read())
md = [f'# {title}', '', f'Tables extracted from <{url}> (Sarna.net, CC BY-NC-SA 3.0).', '']
items = p.out
cut = next((i for i, it in enumerate(items) if it[0] == 'h' and it[2] == 'See also'), len(items))
items = [it for it in items[:cut] if not (it[0] == 'h' and it[2] in ('Contents', 'Overview'))]
for item in items:
    if item[0] == 'h':
        md += ['#' * item[1] + ' ' + item[2], '']
    else:
        t = table_md(item[1])
        if t: md += [t, '']
open(dst, 'w', encoding='utf-8').write('\n'.join(md).rstrip() + '\n')
print(dst, sum(1 for i in p.out if i[0] == 't'), 'tables')
