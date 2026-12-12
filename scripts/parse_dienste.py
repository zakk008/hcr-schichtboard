#!/usr/bin/env python3
"""Parse HCR Diensterklärung PDFs (via pdftotext -bbox) into SchichtBoard services.json format.
Usage: parse_de.py out.json pdf1 [pdf2 ...]   -> writes {code: service} plus warnings to stderr."""
import sys, re, json, subprocess, html
from collections import OrderedDict

TIME = re.compile(r'^\d{1,2}:\d{2}$')
CODE = re.compile(r'^(?:[A-Z]\d{3}|V[A-Z]{2}\d{1,2})[+Ä]?$')

TAGS = {
    'Mo (S)+Mi (S)+Do (S)': 'Mo/Mi/Do(S)', 'Di (S)': 'Di(S)', 'Fr (S)': 'Fr(S)',
    'Mo (F)+Di (F)+Mi (F)+Do (F)': 'Mo-Do(F)', 'Fr (F)': 'Fr(F)', 'SA': 'Sa', 'SF': 'So/FT',
    'SF (NE)': 'SF/NE', '24.12.': '24.12.', '31.12.': '31.12.',
    '25.12.2026 - 01.01.2027': '25.12.2026–01.01.2027',
}

def words_by_page(pdf):
    out = subprocess.run(['pdftotext', '-bbox', pdf, '-'], capture_output=True, text=True, check=True).stdout
    pages = []
    for pg in re.split(r'<page ', out)[1:]:
        ws = []
        for m in re.finditer(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>', pg):
            x0, y0, x1, y1 = map(float, m.groups()[:4])
            ws.append((x0, y0, x1, y1, html.unescape(m.group(5))))
        pages.append(ws)
    return pages

def rows(ws):
    ws = sorted(ws, key=lambda w: (w[1], w[0]))
    rs = []
    for w in ws:
        if rs and abs(rs[-1][0] - w[1]) < 2.5:
            rs[-1][1].append(w)
        else:
            rs.append([w[1], [w]])
    return [(y, sorted(r, key=lambda w: w[0])) for y, r in rs]

COLS = ['nr', 'lg', 'ul', 'abl', 'ort', 't0', 't1', 'end', 'pr', 'nx', 'deb', 'fin', 'dur', 'bez']

def header_bounds(rs):
    """Column centres from the header rows, return list of (name, xmin_boundary)."""
    hdr = {}
    for y, r in rs:
        for w in r:
            t = w[4]
            c = (w[0] + w[2]) / 2
            if t == 'Linie': hdr['lg'] = c
            elif t == 'Umlauf-': hdr['ul'] = c
            elif t == 'Ablöse-': hdr['abl'] = c
            elif t == 'Einsatzort': hdr['ort'] = c
            elif t == 'Einsetz-': hdr['t0'] = c
            elif t == 'Endzeit': hdr['t1'] = c
            elif t in ('End-/Abl.-', 'End-/Abl.-Ort'): hdr['end'] = c
            elif t == 'vorher.': hdr['pr'] = c
            elif t == 'nächst.': hdr['nx'] = c
            elif t == 'beginn': hdr['deb'] = c
            elif t == 'ende': hdr['fin'] = c
            elif t == 'dauer': hdr['dur'] = c
            elif t == 'bez.': hdr['bez'] = c
            elif t == 'Dienst-' and 'nr' not in hdr: hdr['nr'] = c
    if 't0' not in hdr and 't1' in hdr: hdr['t0'] = hdr['t1'] - 34
    if len(hdr) != len(COLS):
        return None
    cs = [hdr[k] for k in COLS]
    bounds = [-1e9] + [(cs[i] + cs[i + 1]) / 2 for i in range(len(cs) - 1)]
    # text columns are left-aligned under centred headers: shift ort/abl boundaries left
    i_ort = COLS.index('ort'); bounds[i_ort] = hdr['ort'] - 18
    i_t0 = COLS.index('t0'); bounds[i_t0] = hdr['t0'] - 16
    i_end = COLS.index('end'); bounds[i_end] = hdr['end'] - 22
    return list(zip(COLS, bounds))

def colof(bounds, w):
    x = w[0] if True else None
    c = (w[0] + w[2]) / 2
    name = bounds[0][0]
    for n, b in bounds:
        ref = w[0] if n in ('abl', 'ort', 'end') else c
        if c >= b: name = n
    return name

def hm(t):
    h, m = t.split(':'); return int(h) * 60 + int(m)

def fmt(t):
    h, m = t.split(':'); return f'{int(h):02d}:{m}'

def diff(a, b):
    return (hm(b) - hm(a)) % 1440

def parse(pdfs, warn):
    services = OrderedDict()
    cur = None
    for pdf in pdfs:
        for pno, ws in enumerate(words_by_page(pdf), 1):
            rs = rows(ws)
            bounds = header_bounds(rs)
            if not bounds:
                warn(f'{pdf} p{pno}: pas d\'en-tête'); continue
            btag = '?'
            for y, r in rs:
                b = [w for w in r if w[4] == 'Betriebstag']
                if b:
                    btag = ' '.join(w[4] for w in r if w[0] > b[0][2]).strip()
                    break
            hdr_y = max(y for y, r in rs if any(w[4] == 'Zeit' for w in r))
            for y, r in rs:
                if y <= hdr_y + 1: continue
                if any(w[4].startswith('Seite') and '/79' in ''.join(x[4] for x in r) for w in r): continue
                cells = {}
                for w in r:
                    if w[0] < 70 and w[4] in ('Seite',) or re.match(r'^\d+/\d+$', w[4]) and w[0] < 70:
                        continue
                    n = colof(bounds, w)
                    cells.setdefault(n, []).append(w[4])
                cells = {k: ' '.join(v) for k, v in cells.items()}
                if 'nr' in cells and re.match(r'^\d{2}\.\d{2}\.\d{4}', cells['nr']):
                    continue  # footer
                if 'nr' in cells and CODE.match(cells['nr'].split()[-1]):
                    code = cells['nr'].split()[-1]
                    if code in services:
                        code = code + '#' + btag
                    cur = {'_bt': btag, '_rows': [], '_src': f'{pdf.split("/")[-1]} p{pno}'}
                    services[code] = cur
                if cur is None:
                    if cells: warn(f'{pdf} p{pno}: ligne orpheline {cells}')
                    continue
                cur['_rows'].append(cells)
    return services

def build(code, raw, warn):
    parts_raw, notes = [], []
    tot = None
    for c in raw['_rows']:
        if c.get('t0') and TIME.match(c['t0']):
            parts_raw.append({'lg': c.get('lg', ''), 'ul': c.get('ul', ''), 'abl': c.get('abl', '').replace('-', '').strip(),
                              'ort': c.get('ort', ''), 't0': c['t0'], 't1': c.get('t1', ''), 'end': c.get('end', ''),
                              'pr': c.get('pr', ''), 'nx': c.get('nx', ''), 'notes': list(notes)})
            notes = []
        elif c.get('ort') and not c.get('t0'):
            notes.append(c['ort'])
        elif c:
            pass
        if c.get('deb') and c.get('fin') and c.get('dur'):
            tot = (c['deb'], c['fin'], c['dur'], c.get('bez', ''))
    trailing = notes
    tag = TAGS.get(raw['_bt'], raw['_bt'])
    if not parts_raw or not tot:
        warn(f'{code}: incomplet (parts={len(parts_raw)}, totaux={tot})')
        if not parts_raw:
            return None
    for p in parts_raw:
        for k in ('t0', 't1'):
            if not TIME.match(p[k] or ''):
                warn(f'{code}: heure illisible {k}={p[k]!r}')
                return None
        if p['pr'] and not CODE.match(p['pr']) or p['nx'] and not CODE.match(p['nx']):
            warn(f'{code}: vorher/nächst suspect {p["pr"]!r}/{p["nx"]!r}')
    deb, fin, dur, bez = (fmt(tot[0]), fmt(tot[1]), tot[2], tot[3]) if tot else ('—', '—', '—', '')
    if tot and diff(deb, fin) != hm(dur):
        warn(f'{code}: durée {dur} ≠ {deb}→{fin}')
    parts = []
    first = parts_raw[0]
    if tot and first['ort'].startswith('BETRIEB') and not first['abl']:
        parts.append({'t': 'dep', 'h0': deb, 'h1': fmt(first['t0']), 'info': f'Betriebshof {first["ort"]} — Vorbereitung'})
    prev = None
    for p in parts_raw:
        h0, h1 = fmt(p['t0']), fmt(p['t1'])
        if prev is not None:
            gap = diff(prev['h1'], h0)
            ns = ' '.join(p['notes'])
            if 'Unbezahlte Pause' in ns:
                parts.append({'t': 'pau', 'h0': prev['h1'], 'h1': h0, 'min': gap, 'pay': False, 'loc': prev['end'], 'info': f'Unbezahlte Pause — {gap} min'})
            elif 'Standortwechsel' in ns:
                parts.append({'t': 'chg', 'h0': prev['h1'], 'h1': h0, 'info': 'Standortwechsel'})
            elif gap >= 15:
                parts.append({'t': 'pau', 'h0': prev['h1'], 'h1': h0, 'min': gap, 'pay': False, 'loc': prev['end'], 'info': f'Pause — {gap} min'})
        if p['lg'] == 'Vfg':
            parts.append({'t': 'svc', 'h0': h0, 'h1': h1, 'lg': 'Vfg', 'ul': '', 'loc': p['ort']})
        else:
            src = f'{p["abl"]}/{p["ort"]}' if p['abl'] else p['ort']
            parts.append({'t': 'svc', 'h0': h0, 'h1': h1, 'lg': p['lg'] or '-', 'ul': p['ul'], 'loc': f'{src} → {p["end"]}' if p['end'] else src})
        prev = {'h1': h1, 'end': p['end'] or p['ort']}
    if tot:
        info = 'Dienstende · Abrechnungszeit'
        if trailing: info = ' · '.join(trailing) + ' · ' + info
        parts.append({'t': 'dep', 'h0': prev['h1'], 'h1': fin, 'info': info})
    uniq = lambda xs: '·'.join(OrderedDict.fromkeys(x for x in xs if x)) or '—'
    real = [p for p in parts_raw if p['lg'] != 'Vfg']
    prs = [p['pr'] for p in parts_raw if p['pr']]
    nxs = [p['nx'] for p in parts_raw if p['nx']]
    return {'tag': tag, 'lg': uniq(p['lg'] for p in real), 'ul': uniq(p['ul'] for p in real),
            'deb': deb, 'fin': fin, 'dur': dur, 'bs': first['ort'], 'be': parts_raw[-1]['end'] or parts_raw[-1]['ort'],
            'pr': prs[0] if prs else '—', 'nx': nxs[-1] if nxs else '—', 'parts': parts,
            '_bez': bez, '_src': raw['_src']}

if __name__ == '__main__':
    out, pdfs = sys.argv[1], sys.argv[2:]
    warns = []
    w = lambda s: warns.append(s)
    raw = parse(pdfs, w)
    res = OrderedDict()
    for code, r in raw.items():
        s = build(code, r, w)
        if s: res[code] = s
    json.dump(res, open(out, 'w'), ensure_ascii=False, indent=0)
    print(f'{len(res)} services, {len(warns)} avertissements', file=sys.stderr)
    for x in warns: print('  !', x, file=sys.stderr)
