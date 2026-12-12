#!/usr/bin/env python3
"""Parse 'Dienstreihenfolge' pages into {planKey: {name,type,weeks:[{Mo..So}]}}. Usage: parse_plans.py pdf first last out.json"""
import sys, re, json, importlib.util, os
spec = importlib.util.spec_from_file_location('p', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'parse_dienste.py'))
p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)
DAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']
CELL = re.compile(r'^([A-Z]\d{3}[+Ä]?|VFG|---F---|F)$')

pdf, first, last, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
pages = p.words_by_page(pdf)
plans, warns = {}, []
for pno in range(first, last + 1):
    ws = pages[pno - 1]
    rs = p.rows(ws)
    text_rows = [(y, r, ' '.join(w[4] for w in r)) for y, r in rs]
    # plan titles: 'Dienstplan <key>' with optional '(type)'
    titles = []
    for y, r, t in text_rows:
        for i, w in enumerate(r):
            if w[4] == 'Dienstplan' and i + 1 < len(r):
                toks = []
                for w2 in r[i + 1:]:
                    if w2[4] in ('Dienstplan', 'ab'): break
                    toks.append(w2[4])
                s = ' '.join(toks)
                m = re.match(r'^(\d+(?: [A-Z])?)(?: \((.+)\))?', s)
                if m and not re.match(r'^\d+$', s.split()[0]) or (m and m.group(1).isdigit() and len(m.group(1)) == 3) or m:
                    titles.append({'key': m.group(1).replace(' ', ''), 'type': m.group(2), 'x': w[0], 'y': y})
    # day header rows: rows containing Mo..So sequences
    heads = []
    for y, r, t in text_rows:
        ds = [w for w in r if w[4] in DAYS]
        for k in range(0, len(ds) - 6):
            seq = ds[k:k + 7]
            if [w[4] for w in seq] == DAYS:
                heads.append({'y': y, 'cols': [((w[0] + w[2]) / 2) for w in seq]})
        # (handles two plans side by side: 14 day words)
    heads = [h for i, h in enumerate(heads)]
    if not heads:
        continue
    # assign each header to nearest title above it, horizontally overlapping
    for h in heads:
        cand = [t for t in titles if t['y'] < h['y'] and abs(t['x'] - h['cols'][0]) < 120]
        if not cand:
            warns.append(f'p{pno}: en-tête sans titre y={h["y"]:.0f}'); continue
        t = max(cand, key=lambda t: t['y'])
        h['plan'] = t
    for h in heads:
        if 'plan' not in h: continue
        t = h['plan']; key = t['key']
        x0, x1 = h['cols'][0] - 20, h['cols'][-1] + 20
        # rows below header until next header in same column band
        below = [hh['y'] for hh in heads if hh['y'] > h['y'] and abs(hh['cols'][0] - h['cols'][0]) < 120]
        ylim = min(below) if below else 1e9
        weeks = []
        for y, r, _ in text_rows:
            if not (h['y'] < y < ylim): continue
            cells = [w for w in r if x0 <= (w[0] + w[2]) / 2 <= x1 and CELL.match(w[4])]
            num = [w for w in r if w[4].isdigit() and h['cols'][0] - 45 < w[2] < h['cols'][0] - 5]
            if len(cells) < 5: continue
            row = {}
            for w in cells:
                c = (w[0] + w[2]) / 2
                d = min(range(7), key=lambda i: abs(h['cols'][i] - c))
                if DAYS[d] in row: warns.append(f'{key} p{pno}: 2 valeurs pour {DAYS[d]} y={y:.0f}')
                row[DAYS[d]] = 'F' if w[4] == '---F---' else w[4]
            if len(row) != 7:
                warns.append(f'{key} p{pno}: semaine incomplète {row} (n°{num[0][4] if num else "?"})')
            weeks.append(row)
        if key in plans:
            warns.append(f'{key}: suite sur p{pno}')
            plans[key]['weeks'] += weeks
        else:
            plans[key] = {'type': t['type'], 'weeks': weeks, 'page': pno}
json.dump(plans, open(out, 'w'), ensure_ascii=False, indent=1)
for k, v in plans.items():
    print(k, v['type'], len(v['weeks']), 'semaines', 'p', v['page'])
for w in warns: print('  !', w)
