# -*- coding: utf-8 -*-
"""Draw the five data figures (Fig. 3-7) from the frozen audit data (Pillow only). Fig. 1-2 are drawn by make_scheme_figs.py."""
import json, os, sys, itertools
from collections import Counter
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
P5 = os.path.join(ROOT, 'p5')
OUT = os.path.join(HERE, 'figs')
os.makedirs(OUT, exist_ok=True)

FONT_DIR = 'C:/Windows/Fonts/'


def F(size, bold=False):
    return ImageFont.truetype(FONT_DIR + ('arialbd.ttf' if bold else 'arial.ttf'), size)


C = {
    'exact': '#2f6f6b', 'row': '#9fb9c9', 'diff': '#d8b56a', 'err': '#b05a5a', 'nosql': '#d9d9d9',
    'abstain': '#b8c9dc', 'parse': '#b0b0b0', 'nojson': '#e8e8e8', 'exec': '#9a8fb5', 'execnot': '#d8cba8',
    'pointp': '#b2182b', 'dirp': '#ef8a62', 'pointm': '#2166ac', 'dirm': '#92c5de',
    'zero': '#7f7f7f', 'undet': '#f2f2f2', 'ink': '#222222', 'grid': '#cccccc', 'bar': '#6d9db5',
}


def hx(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def new(w, h):
    im = Image.new('RGB', (w, h), 'white')
    return im, ImageDraw.Draw(im)


def text(d, xy, s, font, fill='#222222', anchor='la'):
    d.text(xy, s, font=font, fill=hx(fill) if isinstance(fill, str) else fill, anchor=anchor)


def tw(d, s, font):
    b = d.textbbox((0, 0), s, font=font)
    return b[2] - b[0], b[3] - b[1]


def wrap(d, s, font, width):
    words, lines, cur = s.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if tw(d, t, font)[0] <= width:
            cur = t
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


def legend(d, items, x, y, font, sw=34, gap=18, rowh=None):
    rowh = rowh or (sw + gap)
    for i, (lab, col, edge) in enumerate(items):
        yy = y + i * rowh
        d.rectangle([x, yy, x + sw, yy + sw], fill=hx(col), outline=hx(edge or '#888888'), width=2)
        text(d, (x + sw + 12, yy + sw // 2), lab, font, anchor='lm')
    return y + len(items) * rowh


# ---------------------------------------------------------------- Fig 3
def fig3():
    d0 = json.load(open(os.path.join(P5, '_audit_layers.json'), encoding='utf-8'))
    l9 = d0['l9']
    ranges = [('Requirement count (req_n)', 37.1, 79.8, 'req_n'),
              ('Uncovered set (unc_set)', 56.4, 84.1, 'unc'),
              ('Evidence source set (src_set)', 74.3, 90.7, 'src'),
              ('Planned source set (plan_set)', 70.1, 89.6, None),
              ('Planned source sequence (plan_seq)', 5.2, 44.2, 'plan_seq'),
              ('SQL text (sql)', 0.2, 5.8, 'sql')]
    W, H = 2000, 1000
    im, d = new(W, H)
    f_lab, f_ann, f_ax = F(30), F(25), F(25)
    x0, x1 = 620, 1580
    y0, rowh = 110, 118
    def X(val):
        return x0 + (x1 - x0) * val / 100.0
    for t in range(0, 101, 20):
        d.line([X(t), y0 - 24, X(t), y0 + 6 * rowh - 30], fill=hx('#e2e2e2'), width=2)
        text(d, (X(t), y0 + 6 * rowh - 18), str(t), f_ax, anchor='ma')
    text(d, ((x0 + x1) // 2, y0 + 6 * rowh + 26), 'exact agreement between the two runs of a pair (%)', F(27), anchor='ma')
    for i, (lab, lo, hi, key) in enumerate(ranges):
        y = y0 + i * rowh
        text(d, (x0 - 24, y + 30), lab, f_lab, anchor='rm')
        d.rectangle([X(lo), y + 12, X(hi), y + 48], fill=hx(C['bar']), outline=hx('#4d7a90'), width=2)
        text(d, (X(hi) + 14, y + 30), f'{lo:.1f}–{hi:.1f}', f_ann, anchor='lm')
        if key:
            vals = sorted(p[key] for p in l9.values())
            for val in vals:
                r = 7
                d.ellipse([X(val) - r, y + 30 - r, X(val) + r, y + 30 + r], fill='white', outline=hx('#1f3b4d'), width=2)
        else:
            text(d, (X(lo) + 10, y + 76), 'range only (pair values not in the audit table)', F(19), fill='#777777', anchor='lm')
    # legend
    lx, ly = 120, H - 92
    d.rectangle([lx, ly, lx + 40, ly + 26], fill=hx(C['bar']), outline=hx('#4d7a90'), width=2)
    text(d, (lx + 52, ly + 13), 'range over the eight run pairs', F(25), anchor='lm')
    d.ellipse([lx + 520, ly + 5, lx + 538, ly + 23], fill='white', outline=hx('#1f3b4d'), width=2)
    text(d, (lx + 552, ly + 13), 'one pair (n = 536–540 for parsed layers; 86–540 for SQL)', F(25), anchor='lm')
    im.save(os.path.join(OUT, 'fig3.png'), dpi=(220, 220))
    print('fig3 ok')


# ---------------------------------------------------------------- Fig 4
def fig4():
    """Fig. 4 with authoritative evaluation-time flags (V72).

    States are recomputed with the evaluation-time analysis flags: the two stale
    timeout flags in the per-cell dump are excluded (Appendix C.4 A2); both
    cells ran cleanly as ROWCOUNT_ONLY.  Left: n = 3,502, diagonal 2,996.
    Right: 96 retry-repaired cells, planned sequence changed in 82.
    """
    gold = json.load(open(os.path.join(P5, 'gold_cache_p5.json'), encoding='utf-8'))
    runs = [
        ('S1-r1', '_cells_s1_run1.json', 'p5_analysis_flash_01.json'),
        ('S1-r2', '_cells_rep2.json', 'p5_analysis_flash_rep2.json'),
        ('S1-r3', '_cells_rep3.json', 'p5_analysis_flash_rep3.json'),
        ('S1-NT-r1', '_cells_nothink1_v2.json', 'p5_analysis_flash_nothink_01.json'),
        ('S1-NT-r2', '_cells_nothink2_v2.json', 'p5_analysis_flash_nothink_rep2.json'),
        ('S2-r1', '_cells_qwen_run1.json', 'p5_analysis_qwen37plus_01.json'),
        ('S2-r2', '_cells_qwen_run2.json', 'p5_analysis_qwen37plus_rep2.json'),
        ('S3-r1', '_cells_glm_run1.json', 'p5_analysis_glm53flash_02.json'),
        ('S3-r2', '_cells_glm_run2.json', 'p5_analysis_glm53flash_rep2.json'),
        ('S3-r3', '_cells_glm_run3.json', 'p5_analysis_glm53flash_rep3.json'),
    ]
    arms = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
    pairs = [('S1-r1', 'S1-r2'), ('S1-r1', 'S1-r3'), ('S1-r2', 'S1-r3'),
             ('S1-NT-r1', 'S1-NT-r2'), ('S2-r1', 'S2-r2'),
             ('S3-r1', 'S3-r2'), ('S3-r1', 'S3-r3'), ('S3-r2', 'S3-r3')]
    cells_by_run = {}
    for rn, cf, af in runs:
        cells = json.load(open(os.path.join(P5, cf), encoding='utf-8'))
        flags = json.load(open(os.path.join(P5, af), encoding='utf-8')).get('flags') or {}
        d = {}
        for c in cells:
            if c['u'] != 1:
                continue
            fl = flags.get(c['sid'] + '|' + c['arm'])
            exec_fail = bool(fl) and not str(fl).startswith('gen_rows_gt_gold')
            rowcap = bool(fl) and str(fl).startswith('gen_rows_gt_gold')
            if exec_fail:
                st = 'EXEC_ERROR'
            elif rowcap:
                st = 'DIFFERENT'
            else:
                st = c.get('ag')
                if st == 'EXEC_ERROR':  # stale dump flag; executed cleanly
                    st = 'ROWCOUNT_ONLY' if c['sid'] in ('v2_d31031fbfa65', 'v2_84a559b23884') else st
            d[(c['sid'], c['arm'])] = st
        cells_by_run[rn] = d
    mat = Counter()
    for r1, r2 in pairs:
        sids = sorted({s for (s, a) in cells_by_run[r1]})
        for s in sids:
            for a in arms:
                s1 = cells_by_run[r1].get((s, a))
                s2 = cells_by_run[r2].get((s, a))
                if s1 is None or s2 is None or s1 == 'EXEC_ERROR' or s2 == 'EXEC_ERROR':
                    continue
                mat[(s1, s2)] += 1
    states = ['EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT']
    M = [[mat[(a, b)] for b in states] for a in states]
    totals = [sum(r) for r in M]
    assert sum(totals) == 3502 and sum(M[i][i] for i in range(3)) == 2996, (totals, M)
    W, H = 2200, 1000
    im, d = new(W, H)
    # left panel
    x0, y0, cw, chh = 300, 210, 200, 170
    f_pt, f_ax, f_cell, f_big = F(34, True), F(27), F(29, True), F(30, True)
    text(d, (x0 + 1.5 * cw, 40), f'Comparison state, run 1 \u2192 run 2 (n = {sum(totals):,})', F(28, True), anchor='ma')
    labels = ['EXACT', 'ROW\nCOUNT_ONLY', 'DIFFERENT']
    for j, b in enumerate(states):
        text(d, (x0 + (j + 0.5) * cw, y0 - 26), {'EXACT': 'EXACT', 'ROWCOUNT_ONLY': 'ROW\nCOUNT', 'DIFFERENT': 'DIFF'}[b], F(26, True), anchor='ma')
    text(d, (x0 + 1.5 * cw, y0 - 86), 'run 2', F(26, True), anchor='ma')
    text(d, (x0 - 150, y0 + 1.5 * chh), 'run 1', F(26, True), anchor='mm')
    for i, a in enumerate(states):
        for j, b in enumerate(states):
            n = M[i][j]
            pct = 100.0 * n / totals[i]
            shade = int(245 - 150 * (pct / 100.0))
            col = (shade, shade + 4 if shade < 242 else 242, 255 - int(60 * pct / 100.0))
            col = (max(0, min(255, col[0])), max(0, min(255, col[1])), max(0, min(255, col[2])))
            xx, yy = x0 + j * cw, y0 + i * chh
            d.rectangle([xx, yy, xx + cw, yy + chh], fill=col, outline='white', width=3)
            tc = '#ffffff' if pct > 55 else '#222222'
            text(d, (xx + cw // 2, yy + chh // 2 - 26), f'{n}', F(31, True), fill=tc, anchor='mm')
            text(d, (xx + cw // 2, yy + chh // 2 + 24), f'{pct:.1f}%', F(29), fill=tc, anchor='mm')
        text(d, (x0 + 3 * cw + 16, y0 + i * chh + chh // 2), f'n = {totals[i]}', F(26), anchor='lm')
    text(d, (x0 + 1.5 * cw, y0 + 3 * chh + 26), 'row-normalised; rows are run 1, columns run 2', F(23), fill='#555555', anchor='ma')
    # right panel
    rx0 = 1330
    text(d, (rx0, 40), 'Changed between attempts (96 repaired cells)', F(28, True), anchor='la')
    items = [('SQL text', 96, 96), ('Planned sequence', 82, 96), ('Requirement count', 50, 96), ('Evidence source set', 24, 96)]
    by0, rowh2, bw = 220, 150, 400
    f_l2 = F(27)
    for i, (lab, k, n) in enumerate(items):
        y = by0 + i * rowh2
        text(d, (rx0, y - 10), lab, f_l2, anchor='la')
        d.rectangle([rx0, y + 28, rx0 + bw, y + 70], fill=hx('#e6e6e6'), outline='#b0b0b0')
        wbar = max(2, int(bw * k / n))
        d.rectangle([rx0, y + 28, rx0 + wbar, y + 70], fill=hx(C['bar']), outline=hx('#4d7a90'), width=2)
        text(d, (rx0 + wbar + 12, y + 49), f'{k}/{n} ({100*k/n:.1f}%)', F(25), anchor='lm')
    im.save(os.path.join(OUT, 'fig4.png'), dpi=(220, 220))
    print('fig4 ok', totals, [round(100*M[i][j]/totals[i],1) for i in range(3) for j in range(3)])


# ---------------------------------------------------------------- Fig 5
def fig5():
    sys.path.insert(0, ROOT)
    from p5._final_verify import RUNS as RUNS_LIST
    runs = {r[0]: r for r in RUNS_LIST}
    def load_cells(cf):
        return json.load(open(os.path.join(P5, cf), encoding='utf-8'))
    def up_ok(c):
        return bool(c['u']) and c.get('ag') != 'EXEC_ERROR'
    lost = {}
    ever_exact = set()
    for rn in ('S1-r1', 'S2-r1', 'S3-r1'):
        run, rd, cf, af = runs[rn]
        cells = load_cells(cf)
        by_task = {}
        for c in cells:
            by_task.setdefault(c['sid'], []).append(c)
            if c['y'] == 1:
                ever_exact.add(c['sid'])
        lost[rn] = {s for s, cs in by_task.items() if any(not up_ok(c) for c in cs)}
    # all 5400 for never exact
    all_exact = set()
    for run, rd, cf, af in RUNS_LIST:
        for c in load_cells(cf):
            if c['y'] == 1:
                all_exact.add(c['sid'])
    all_sids = {c['sid'] for c in load_cells(runs['S1-r1'][2])}
    never = all_sids - all_exact
    A, B, Cc = lost['S1-r1'], lost['S2-r1'], lost['S3-r1']
    print('fig5 sets', len(A), len(B), len(Cc), 'triple', len(A & B & Cc), 'union', len(A | B | Cc), 'never', len(never))
    W, H = 2000, 980
    im, d = new(W, H)
    # left: Venn-like three circles
    cx, cy, R = 520, 500, 250
    centers = [(cx - 120, cy + 90), (cx + 120, cy + 90), (cx, cy - 110)]
    cols = ['#7fa8c9', '#d9a35f', '#8fbf8f']
    overlay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for (x, y), c in zip(centers, cols):
        od.ellipse([x - R, y - R, x + R, y + R], fill=hx(c) + (90,), outline=hx('#444444') + (255,), width=3)
    im.paste(Image.alpha_composite(im.convert('RGBA'), overlay).convert('RGB'), (0, 0))
    d = ImageDraw.Draw(im)
    text(d, (cx, 90), 'Tasks lost under U′ in the original run', F(34, True), anchor='ma')
    text(d, (cx, 138), 'of each configuration', F(34, True), anchor='ma')
    text(d, (centers[0][0] - 300, centers[0][1] + 10), 'S1-r1', F(28, True), anchor='mm')
    text(d, (centers[1][0] + 300, centers[1][1] + 10), 'S2-r1', F(28, True), anchor='mm')
    text(d, (centers[2][0], centers[2][1] - 170), 'S3-r1', F(28, True), anchor='mm')
    # region counts
    text(d, (centers[0][0] - 150, centers[0][1] + 105), '21', F(34, True), anchor='mm')
    text(d, (centers[1][0] + 150, centers[1][1] + 105), '15', F(34, True), anchor='mm')
    text(d, (centers[2][0], centers[2][1] - 95), '15', F(34, True), anchor='mm')
    text(d, (cx - 55, cy + 72), '1', F(30, True), anchor='mm')
    text(d, (cx + 55, cy + 72), '4', F(30, True), anchor='mm')
    text(d, (cx, cy - 22), '1', F(30, True), anchor='mm')
    text(d, (cx, cy + 34), '2', F(32, True), anchor='mm')
    # annotations right
    rx = 1080
    text(d, (rx, 210), 'S1-r1: 25 tasks   S2-r1: 22 tasks   S3-r1: 22 tasks', F(26), anchor='la')
    text(d, (rx, 262), 'Pairwise Jaccard indices: S1–S2 0.068, S1–S3 0.068, S2–S3 0.158', F(26), anchor='la')
    text(d, (rx, 314), 'Triple intersection: 2 (1.1%)   Union: 59 (32.8%)', F(26), anchor='la')
    d.line([rx, 372, rx + 760, 372], fill=hx('#999999'), width=2)
    text(d, (rx, 400), 'Tasks never EXACT in any of the 5,400 cells', F(26, True), anchor='la')
    bw, bh = 520, 70
    d.rectangle([rx, 450, rx + bw, 450 + bh], fill=hx('#e6e6e6'), outline='#b0b0b0')
    d.rectangle([rx, 450, rx + int(bw * 73 / 180), 450 + bh], fill=hx(C['exact']), outline=hx('#1f4a47'), width=2)
    text(d, (rx + bw + 14, 450 + bh // 2), '73/180 (40.6%)', F(27, True), anchor='lm')
    text(d, (rx, 560), 'Note: the two sets are not the same thing — execution loss at U′', F(23), fill='#555555', anchor='la')
    text(d, (rx, 596), 'is volatile across runs, whereas never-EXACT is a property of the task.', F(23), fill='#555555', anchor='la')
    im.save(os.path.join(OUT, 'fig5.png'), dpi=(220, 220))
    print('fig5 ok')


# ---------------------------------------------------------------- E2/E5 helpers
STATE_COL = {'EXACT': C['exact'], 'ROWCOUNT_ONLY': C['row'], 'DIFFERENT': C['diff'],
             'EXEC_ERROR': C['err'], 'NOSQL': C['nosql']}
STATE_LAB = {'EXACT': 'EXACT', 'ROWCOUNT_ONLY': 'ROW', 'DIFFERENT': 'DIFF', 'EXEC_ERROR': 'EXEC_ERROR', 'NOSQL': 'no usable SQL'}


def e2_states(path):
    out = {}
    for c in json.load(open(os.path.join(P5, path), encoding='utf-8')):
        ag = c.get('agreement')
        if not c.get('u'):
            st = 'NOSQL'
        elif ag == 'EXEC_ERROR' or (c.get('flag') and 'TIMEOUT' not in str(c.get('flag')) and 'Error' in str(c.get('flag'))):
            st = 'EXEC_ERROR'
        elif c.get('y') or ag == 'EXACT':
            st = 'EXACT'
        elif ag == 'ROWCOUNT_ONLY':
            st = 'ROWCOUNT_ONLY'
        elif ag == 'DIFFERENT':
            st = 'DIFFERENT'
        else:
            st = 'EXEC_ERROR'
        out[c['sid']] = st
    return out


# ---------------------------------------------------------------- Fig 6
def fig6():
    base = e2_states('e2_cells_eval_base01.json')
    r1 = e2_states('e2_cells_eval_01.json')
    r2 = e2_states('e2_cells_eval_02.json')
    sids = sorted(base, key=lambda s: (base[s] == 'EXACT', base[s] == 'ROWCOUNT_ONLY', r1[s], r2[s]))
    order = {'NOSQL': 0, 'EXEC_ERROR': 1, 'DIFFERENT': 2, 'ROWCOUNT_ONLY': 3, 'EXACT': 4}
    sids = sorted(base, key=lambda s: (order[base[s]], order[r1[s]], order[r2[s]]))
    W, H = 2400, 1540
    im, d = new(W, H)
    x0, y0, cw, rh = 300, 200, 500, 19
    cols = [('Baseline\n(original B prompt)', base), ('Forced-answer run 1', r1), ('Forced-answer run 2', r2)]
    for j, (lab, _) in enumerate(cols):
        lines = lab.split('\n')
        for k, ln in enumerate(lines):
            text(d, (x0 + j * cw + cw // 2, y0 - 80 + k * 32), ln, F(27, True), anchor='ma')
    text(d, (x0 - 30, y0 - 110), '60 selected tasks; rows sorted by baseline, then forced-run states', F(24), fill='#444444', anchor='lm')
    for j, (lab, m) in enumerate(cols):
        for i, s in enumerate(sids):
            y = y0 + i * rh
            d.rectangle([x0 + j * cw, y, x0 + (j + 1) * cw - 3, y + rh - 1], fill=hx(STATE_COL[m[s]]))
        d.rectangle([x0 + j * cw, y0, x0 + (j + 1) * cw - 3, y0 + 60 * rh], outline=hx('#333333'), width=2)
    # margin counts
    def cnt(m):
        c = Counter(m.values())
        return c
    text(d, (x0 + 3 * cw + 20, y0 + 8 * 32), 'Usable: 1/60 → 60/60', F(25, True), anchor='la')
    text(d, (x0 + 3 * cw + 20, y0 + 8 * 32 + 38), 'EXACT: 0 → 16, 17', F(25, True), anchor='la')
    text(d, (x0 + 3 * cw + 20, y0 + 8 * 32 + 76), 'EXACT in common: 15', F(25), anchor='la')
    text(d, (x0 + 3 * cw + 20, y0 + 8 * 32 + 114), 'flips: 3 tasks', F(25), anchor='la')
    text(d, (x0 + 3 * cw + 20, y0 + 8 * 32 + 152), 'label agreement: 55/60', F(25), anchor='la')
    # legend
    lx, ly = 300, H - 120
    for n, st in enumerate(['EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT', 'EXEC_ERROR', 'NOSQL']):
        x = lx + n * 330
        d.rectangle([x, ly, x + 34, ly + 34], fill=hx(STATE_COL[st]), outline='#666666', width=2)
        text(d, (x + 46, ly + 17), STATE_LAB[st], F(24), anchor='lm')
    im.save(os.path.join(OUT, 'fig6.png'), dpi=(220, 220))
    print('fig6 ok', cnt(base), cnt(r1), cnt(r2))


# ---------------------------------------------------------------- Fig 7
def fig7():
    near = [json.loads(l)['sample_id'] for l in open(os.path.join(P5, 'e5_inputs_near_miss31.jsonl'), encoding='utf-8')]
    h1 = e2_states('e5_cells_eval_01.json')
    h2 = e2_states('e5_cells_eval_02.json')
    RUNS = [('S1-r1', '_cells_s1_run1.json'), ('S1-r2', '_cells_rep2.json'), ('S1-r3', '_cells_rep3.json'),
            ('S1-NT-r1', '_cells_nothink1_v2.json'), ('S1-NT-r2', '_cells_nothink2_v2.json'),
            ('S2-r1', '_cells_qwen_run1.json'), ('S2-r2', '_cells_qwen_run2.json'),
            ('S3-r1', '_cells_glm_run1.json'), ('S3-r2', '_cells_glm_run2.json'), ('S3-r3', '_cells_glm_run3.json')]
    base = {}
    for rn, fn in RUNS:
        cs = json.load(open(os.path.join(P5, fn), encoding='utf-8'))
        base[rn] = {}
        for c in cs:
            if c['arm'] != 'B_no_constraint_aligned':
                continue
            ag = c.get('ag')
            if not c.get('u'):
                st = 'NOSQL'
            elif ag == 'EXACT':
                st = 'EXACT'
            elif ag == 'ROWCOUNT_ONLY':
                st = 'ROWCOUNT_ONLY'
            elif ag == 'DIFFERENT':
                st = 'DIFFERENT'
            else:
                st = 'EXEC_ERROR'
            base[rn][c['sid']] = st
    order = {'NOSQL': 0, 'EXEC_ERROR': 1, 'DIFFERENT': 2, 'ROWCOUNT_ONLY': 3, 'EXACT': 4}
    sids = sorted(near, key=lambda s: (order[h1[s]], order[h2[s]], order[base['S1-r1'][s]]))
    W, H = 2300, 1380
    im, d = new(W, H)
    x0, y0, cw, rh = 330, 210, 108, 33
    # headers
    text(d, (x0 + cw, y0 - 56), 'Hint runs', F(26, True), anchor='ma')
    text(d, (x0 + 7 * cw, y0 - 56), 'Frozen B-arm baseline (10 runs)', F(26, True), anchor='ma')
    text(d, (x0 + cw // 2, y0 - 18), 'E5-01', F(23, True), anchor='ma')
    text(d, (x0 + cw + cw // 2, y0 - 18), 'E5-02', F(23, True), anchor='ma')
    for j, (rn, _) in enumerate(RUNS):
        xx = x0 + (2 + j) * cw + cw // 2
        text(d, (xx, y0 - 18), rn.replace('S1-NT', 'NT'), F(19), anchor='ma')
    m = lambda st, arr: arr
    for i, s in enumerate(sids):
        y = y0 + i * rh
        for j, st in enumerate([h1[s], h2[s]] + [base[rn][s] for rn, _ in RUNS]):
            xx = x0 + j * cw
            d.rectangle([xx, y, xx + cw - 2, y + rh - 1], fill=hx(STATE_COL[st]))
        d.rectangle([x0, y, x0 + 12 * cw, y + 1], fill=hx('#f0f0f0'))
    d.rectangle([x0, y0, x0 + 12 * cw, y0 + 31 * rh], outline=hx('#333333'), width=2)
    # side panel
    px = x0 + 12 * cw + 50
    text(d, (px, y0 + 10), 'Control set (31 disjoint tasks)', F(25, True), anchor='la')
    text(d, (px, y0 + 58), 'Frozen B, 10 runs: 93/310 EXACT (30.0%)', F(23), anchor='la')
    text(d, (px, y0 + 96), 'per-run range: 3/31–12/31', F(23), anchor='la')
    text(d, (px, y0 + 134), 'Control hint, 1 run: 12/31 (38.7%)', F(23), anchor='la')
    text(d, (px, y0 + 210), 'Near-miss baseline: 0/310 EXACT', F(23, True), anchor='la')
    text(d, (px, y0 + 248), 'Hint runs: 2/31 and 3/31 EXACT', F(23), anchor='la')
    text(d, (px, y0 + 286), 'Recovered tasks: 3/31 (2 in both)', F(23), anchor='la')
    text(d, (px, y0 + 324), 'Identical SQL across hint runs: 0/31', F(23), anchor='la')
    # legend
    lx, ly = 330, H - 104
    for n, st in enumerate(['EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT', 'EXEC_ERROR', 'NOSQL']):
        x = lx + n * 360
        d.rectangle([x, ly, x + 32, ly + 32], fill=hx(STATE_COL[st]), outline='#666666', width=2)
        text(d, (x + 44, ly + 16), STATE_LAB[st], F(23), anchor='lm')
    im.save(os.path.join(OUT, 'fig7.png'), dpi=(220, 220))
    c = Counter()
    for rn, _ in RUNS:
        for s in near:
            c[base[rn][s]] += 1
    print('fig7 ok', dict(c), Counter(h1.values()), Counter(h2.values()))


if __name__ == '__main__':
    which = sys.argv[1:] or ['3', '4', '5', '6', '7']
    for n in which:
        {'3': fig3, '4': fig4, '5': fig5, '6': fig6, '7': fig7}[n]()
