# -*- coding: utf-8 -*-
"""Draw the two scheme figures (Fig. 1 protocol overview, Fig. 2 run frame) with Pillow only.

No data are recomputed here: every count drawn in these figures is a number already
reported in Sections 3-4 and verified against the frozen records.
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'figs')
os.makedirs(OUT, exist_ok=True)
FONT_DIR = 'C:/Windows/Fonts/'

C = {
    'ink': '#222222', 'muted': '#555555', 'line': '#444444', 'boxline': '#8a9499',
    'arrow': '#3c4a50',
    'box': '#f7f9fa',
    'l1': '#eef3f5', 'l2': '#e2eeea', 'l3': '#d5e8e1', 'l4': '#c4ded5',
    'loss': '#9a4f4a',
    'card': '#fdf6e8', 'cardline': '#c9a86a',
    'rho': '#eaf0f7', 'rholine': '#7c9bb8',
    'pointp': '#b2182b', 'dirp': '#ef8a62', 'pointm': '#2166ac', 'dirm': '#92c5de',
    'zero': '#7f7f7f', 'undet': '#f2f2f2',
    's1': '#2f6f6b', 's1nt': '#7fa8c9', 's2': '#d9a35f', 's3': '#8fbf8f',
    'cell': '#f5f8f9', 'cellline': '#8fa0a8', 'warn': '#f4ece2', 'warnline': '#b08a5a',
}


def hx(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def F(size, bold=False, italic=False):
    name = 'arialbi.ttf' if (bold and italic) else 'arialbd.ttf' if bold else 'ariali.ttf' if italic else 'arial.ttf'
    return ImageFont.truetype(FONT_DIR + name, size)


def tw(d, s, font):
    b = d.textbbox((0, 0), s, font=font)
    return b[2] - b[0]


def new(w, h):
    im = Image.new('RGB', (w, h), 'white')
    return im, ImageDraw.Draw(im)


def T(d, xy, s, font, fill='#222222', anchor='la'):
    d.text(xy, s, font=font, fill=hx(fill), anchor=anchor)


def block(d, box, lines, radius=16, fill='#f7f9fa', outline='#8a9499', width=2, gap=10, align='center'):
    """lines: list of (text, font, colour). Vertically centred inside box."""
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=hx(fill), outline=hx(outline), width=width)
    heights = [f.size for _, f, _ in lines]
    total = sum(heights) + gap * (len(lines) - 1)
    y = (y0 + y1) / 2 - total / 2
    for (s, f, col), h in zip(lines, heights):
        if align == 'center':
            T(d, ((x0 + x1) / 2, y + h / 2 - 2), s, f, col, anchor='mm')
        else:
            T(d, (x0 + 26, y + h / 2 - 2), s, f, col, anchor='lm')
        y += h + gap


def arrow(d, x0, y0, x1, y1, col='#3c4a50', w=4, head=16):
    d.line([x0, y0, x1, y1], fill=hx(col), width=w)
    if abs(y1 - y0) < 1:
        d.polygon([(x1, y1), (x1 - head, y1 - head * 0.72), (x1 - head, y1 + head * 0.72)], fill=hx(col))
    elif abs(x1 - x0) < 1:
        d.polygon([(x1, y1), (x1 - head * 0.72, y1 - head), (x1 + head * 0.72, y1 - head)], fill=hx(col))


def chip(d, x, y, w, h, label, fill, fg='#ffffff', font=None, outline=None):
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=hx(fill), outline=hx(outline or fill), width=2)
    T(d, (x + w / 2, y + h / 2 - 1), label, font, fg, anchor='mm')


# ------------------------------------------------------------------ Fig. 1
def fig1():
    W, H = 2400, 1490
    im, d = new(W, H)

    # ============================ panel (a)
    T(d, (40, 26), '(a)  Evaluation frame and the availability ladder', F(42, True), '#222222', anchor='la')

    boxes = [
        ('180 tasks · 12 databases', 'fixed frame, not a probability sample'),
        ('10 runs · 4 configurations', 'S1 ×3 · S1-NT ×2 · S2 ×2 · S3 ×3'),
        ('3 arms per task', 'A · B · C, same 180 tasks'),
        ('5,400 cells', '10 runs × 180 tasks × 3 arms'),
    ]
    x = 40
    bw, gap = 540, 60
    for i, (t1, t2) in enumerate(boxes):
        block(d, (x, 92, x + bw, 226), [(t1, F(40, True), '#1f2d33'), (t2, F(30), '#4f5f66')], gap=12)
        if i < 3:
            arrow(d, x + bw + 8, 159, x + bw + gap - 8, 159)
        x += bw + gap

    # ladder
    ly0, ly1 = 320, 452
    stages = [
        ('L1', 'valid JSON', '5,400 − L1: no valid JSON', C['l1'], 39),
        ('L2', 'parseable non-empty SQL = U', 'L1 − L2: parse loss', C['l2'], 33),
        ('L3', 'execution-evaluable = U′', 'L2 − L3: execution failure', C['l3'], 33),
        ('L4', 'EXACT', 'L3 − L4: executable, not EXACT', C['l4'], 39),
    ]
    sx, sw, sgap = 40, 508, 96
    for i, (code, name, loss, fill, nfs) in enumerate(stages):
        block(d, (sx, ly0, sx + sw, ly1), [
            (code, F(36, True), '#2a3b41'),
            (name, F(nfs, True), '#16262c'),
        ], fill=fill, outline='#4f636b', gap=4)
        if i < 3:
            arrow(d, sx + sw + 12, (ly0 + ly1) / 2, sx + sw + sgap - 14, (ly0 + ly1) / 2)
            T(d, (sx + sw + sgap / 2, ly1 + 26), loss, F(27, True), C['loss'], anchor='mm')
        sx += sw + sgap

    # notes under the ladder
    T(d, (40, 532), 'U″ (sensitivity only): timeouts are removed from the execution-failure set; never the primary definition.',
      F(31), C['ink'], anchor='la')
    T(d, (40, 578), 'EXACT is agreement of result sets under the stated comparator (Section 3.6), not semantic equivalence of SQL.',
      F(29), C['muted'], anchor='la')
    T(d, (40, 618), 'A cell unavailable at a gate keeps y unobserved; since u = 0, its contribution to the observed sum is uy = 0.',
      F(29), C['muted'], anchor='la')

    # ============================ panel (b)
    by = 668
    T(d, (40, by), '(b)  Paired comparison, decision, sensitivity radius and reporting card', F(42, True), '#222222', anchor='la')

    r1y0, r1y1 = by + 66, by + 246
    b1 = (40, r1y0, 560, r1y1)
    b2 = (636, r1y0, 1236, r1y1)
    b3 = (1312, r1y0, 1786, r1y1)
    b4 = (1862, r1y0, 2360, r1y1)
    block(d, b1, [
        ('Ordered arm pair (X, Y)', F(36, True), '#16262c'),
        ('ordered by the gate in force', F(29), '#55656c'),
    ])
    block(d, b2, [
        ('Four cells over the n = 180 tasks', F(33, True), '#16262c'),
        ('C c  ·  D d  ·  E e  ·  Z z', F(29), '#33454c'),
        ('u_X = c + d,   u_Y = c + e', F(29), '#33454c'),
    ], gap=5)
    block(d, b3, [
        ('Identified interval', F(35, True), '#16262c'),
        ('[ Δ − (d + z),  Δ + (e + z) ]', F(29), '#1f3a42'),
        ('width  W = d + e + 2z', F(28), '#55656c'),
    ], gap=6)
    block(d, b4, [
        ('Rule 1  (identification)', F(34, True), '#16262c'),
        ('DIR+  iff  Δ > n − u_Y', F(29), '#1f3a42'),
        ('DIR−  iff  −Δ > n − u_X', F(29), '#1f3a42'),
    ], gap=5, fill='#eef4f6')
    for bx in (b1, b2, b3):
        arrow(d, bx[2] + 8, (r1y0 + r1y1) / 2, bx[2] + 68, (r1y0 + r1y1) / 2)

    # verdict row
    vy0, vy1 = r1y1 + 70, r1y1 + 146
    T(d, (40, (vy0 + vy1) / 2 - 1), 'Decision', F(34, True), '#222222', anchor='lm')
    chips = [
        ('POINT+', C['pointp'], '#ffffff'), ('POINT−', C['pointm'], '#ffffff'),
        ('POINT0', C['zero'], '#ffffff'), ('DIR+', C['dirp'], '#222222'),
        ('DIR−', C['dirm'], '#222222'), ('UNDET', C['undet'], '#222222'),
    ]
    cx = 300
    for lab, fill, fg in chips:
        cw = 236
        chip(d, cx, vy0, cw, vy1 - vy0, lab, fill, fg, F(33, True), outline='#666666' if lab == 'UNDET' else None)
        cx += cw + 22
    T(d, (300, vy1 + 14), 'POINT+: lo = hi > 0  ·  POINT−: lo = hi < 0  ·  POINT0: lo = hi = 0  ·  '
                           'DIR+: interval excludes 0 upward  ·  DIR− downward  ·  UNDET: interval contains 0',
      F(26), C['muted'], anchor='la')
    T(d, (300, vy1 + 48), 'POINT0 and UNDET carry no directional claim and receive no ρ.',
      F(24), C['muted'], anchor='la')

    # rho + card row
    ry0, ry1 = vy1 + 108, vy1 + 256
    rbox = (40, ry0, 1050, ry1)
    cbox = (1180, ry0, 2360, ry1)
    block(d, rbox, [
        ('Sensitivity radius ρ', F(36, True), '#16262c'),
        ('for DIR+, DIR−, POINT+, POINT− only: the minimum number of', F(28), '#33454c'),
        ('reclassifications u: 1 → 0 that remove the directional claim', F(28), '#33454c'),
        ('availability reclassification for one arm at a time; y, comparator and gold held fixed', F(25), '#55656c'),
    ], fill=C['rho'], outline=C['rholine'], gap=6)
    block(d, cbox, [
        ('Reporting card (minimum data to check a decision)', F(35, True), '#16262c'),
        ('n  ·  Δ_obs  ·  U_A  ·  U_B  ·  retry_budget  ·  comparator', F(31), '#1f3a42'),
    ], fill=C['card'], outline=C['cardline'], gap=8)
    arrow(d, rbox[2] + 10, (ry0 + ry1) / 2, cbox[0] - 14, (ry0 + ry1) / 2)

    # re-run strip
    sy0, sy1 = ry1 + 42, ry1 + 122
    T(d, (40, (sy0 + sy1) / 2 - 1), 'Re-run on the same comparisons', F(31, True), '#3b4d55', anchor='lm')
    opts = ['gate  U / U′ / U″', 'retry  on / off', 'comparator  perm6 / alternatives', 'gold convention  (audit of ROUND)']
    ox = 606
    for s in opts:
        f = F(29)
        w = tw(d, s, f) + 52
        d.rounded_rectangle([ox, sy0, ox + w, sy1], radius=(sy1 - sy0) // 2, fill=hx('#f3f6f7'), outline=hx('#8a9499'), width=2)
        T(d, (ox + w / 2, (sy0 + sy1) / 2 - 1), s, f, '#2b3c43', anchor='mm')
        ox += w + 22

    assert ox - 22 <= 2390, ox
    im.save(os.path.join(OUT, 'fig1.png'), dpi=(220, 220))
    print('scheme fig1 ok, right edge', ox - 22)


# ------------------------------------------------------------------ Fig. 2
def fig2():
    W, H = 2400, 1310
    im, d = new(W, H)

    runs = [
        ('S1', ['S1-r1', 'S1-r2', 'S1-r3'], C['s1']),
        ('S1-NT', ['S1-NT-r1', 'S1-NT-r2'], C['s1nt']),
        ('S2', ['S2-r1', 'S2-r2'], C['s2']),
        ('S3', ['S3-r1', 'S3-r2', 'S3-r3'], C['s3']),
    ]

    # headers
    x0, y0 = 430, 190
    cw, gapw, rh = 320, 18, 62
    colx = [x0 + j * (cw + gapw) for j in range(3)]
    heads = [('A', 'constraint layer + one retry allowed'),
             ('B', 'no constraint layer + the same retry policy'),
             ('C', 'no constraint layer, no retry')]
    for j, (lab, sub) in enumerate(heads):
        cx = colx[j] + cw / 2
        T(d, (cx, 18), lab, F(54, True), '#16262c', anchor='ma')
        words = sub.split()
        lines, cur = [], ''
        for w in words:
            t = (cur + ' ' + w).strip()
            if tw(d, t, F(25)) <= cw - 4:
                cur = t
            else:
                lines.append(cur); cur = w
        if cur:
            lines.append(cur)
        for k, ln in enumerate(lines):
            T(d, (cx, 86 + k * 31), ln, F(25), '#4f5f66', anchor='ma')
    T(d, (x0 - 24, 34), 'run', F(27, True), '#4f5f66', anchor='ra')

    # matrix rows with group separators
    y = y0
    for gi, (cfg, rs, col) in enumerate(runs):
        gy0 = y - 6
        for k, rn in enumerate(rs):
            T(d, (x0 - 24, y + (rh - 8) / 2 - 2), rn, F(28, True), '#22343b', anchor='rm')
            for j in range(3):
                xx = colx[j]
                d.rounded_rectangle([xx, y, xx + cw, y + rh - 8], radius=10,
                                    fill=hx(C['cell']), outline=hx(C['cellline']), width=2)
                d.rectangle([xx, y, xx + 9, y + rh - 8], fill=hx(col))
                T(d, (xx + cw / 2 + 4, y + (rh - 8) / 2 - 1), '180 tasks', F(27), '#3a4b52', anchor='mm')
            y += rh
        gy1 = y - 8
        bx = x0 - 236
        d.line([bx, gy0 + 8, bx, gy1 - 2], fill=hx(col), width=8)
        labx = bx - 18
        T(d, (labx, (gy0 + gy1) / 2 - 2), cfg, F(32, True), '#22343b', anchor='rm')
        assert labx - tw(d, cfg, F(32, True)) > 10, (cfg, labx - tw(d, cfg, F(32, True)))
        if gi < 3:
            d.line([bx, gy1 + 4, colx[2] + cw, gy1 + 4], fill=hx('#c8d1d5'), width=2)
            y += 12

    ymat_end = y - 8

    # column totals
    for j in range(3):
        T(d, (colx[j] + cw / 2, ymat_end + 14), '1,800 cells', F(28, True), '#33454c', anchor='ma')
    T(d, (colx[0], ymat_end + 58), '30 blocks  ·  180 tasks each  ·  10 runs × 540 cells = 5,400 evaluation cells',
      F(31, True), '#16262c', anchor='la')

    # ---------------- right panel: arms and contrasts
    px0, px1 = 1520, 2360
    T(d, (px0, 168), 'Three arms, one missing combination', F(36, True), '#16262c', anchor='la')
    arms = [
        ('A', 'constraint layer present; retry allowed', C['s1']),
        ('B', 'constraint layer absent; same retry policy', '#4f7f9a'),
        ('C', 'constraint layer absent; no retry', '#8a6a3e'),
    ]
    ay = 226
    for lab, sub, col in arms:
        d.rounded_rectangle([px0, ay, px1, ay + 84], radius=14, fill=hx('#f5f7f8'), outline=hx('#9aa8ae'), width=2)
        d.ellipse([px0 + 20, ay + 18, px0 + 68, ay + 66], fill=hx(col))
        T(d, (px0 + 44, ay + 41), lab, F(34, True), '#ffffff', anchor='mm')
        T(d, (px0 + 92, ay + 41), sub, F(27), '#24363d', anchor='lm')
        ay += 96
    # missing arm
    d.rounded_rectangle([px0, ay + 4, px1, ay + 82], radius=14, fill=hx('#f4ece2'), outline=hx('#b08a5a'), width=3)
    T(d, (px0 + 22, ay + 42), 'constraint layer present, no retry  —  not run', F(27, True), '#7a5a2f', anchor='lm')
    ay += 82

    T(d, (px0, ay + 36), 'Conditional contrasts from the arms that exist', F(32, True), '#16262c', anchor='la')
    cons = [
        ('A − B', 'the constraint-layer contrast, only under retry'),
        ('B − C', 'the retry contrast, only without the constraint layer'),
        ('A − C', 'mixes the constraint and retry differences'),
    ]
    cy = ay + 92
    for lab, sub in cons:
        d.rounded_rectangle([px0, cy, px0 + 160, cy + 66], radius=12, fill=hx('#eef4f6'), outline=hx('#8a9499'), width=2)
        T(d, (px0 + 80, cy + 32), lab, F(30, True), '#16262c', anchor='mm')
        T(d, (px0 + 184, cy + 32), sub, F(26), '#33454c', anchor='lm')
        cy += 78
    T(d, (px0, cy + 8), 'The constraint × retry interaction is not identified.', F(27, True), C['loss'], anchor='la')

    # ---------------- bottom: configurations and outside frame
    by0 = 986
    cfgs = [
        ('S1 · 3 runs', 'deepseek-flash, default thinking', C['s1']),
        ('S1-NT · 2 runs', 'same model, thinking disabled', C['s1nt']),
        ('S2 · 2 runs', 'qwen3.7-plus, thinking disabled', C['s2']),
        ('S3 · 3 runs', 'glm-5.3-flash, low reasoning effort', C['s3']),
    ]
    cx, cwid, cgap = 40, 574, 20
    for lab, sub, col in cfgs:
        d.rounded_rectangle([cx, by0, cx + cwid, by0 + 112], radius=14, fill=hx('#f7f9fa'), outline=hx('#9aa8ae'), width=2)
        d.rectangle([cx, by0 + 18, cx + 10, by0 + 94], fill=hx(col))
        T(d, (cx + 28, by0 + 20), lab, F(32, True), '#16262c', anchor='la')
        T(d, (cx + 28, by0 + 66), sub, F(26), '#4f5f66', anchor='la')
        cx += cwid + cgap
    T(d, (40, by0 + 128), 'S1 runs share one backend fingerprint; S2 and S3 return none, so every cross-system statement is as-deployed.',
      F(26), C['muted'], anchor='la')

    ey0, ey1 = 1166, 1268
    d.rounded_rectangle([40, ey0, 2360, ey1], radius=14, fill=hx('#fbf6ee'), outline=hx('#c9a86a'), width=2)
    T(d, (70, ey0 + 18), 'Outside the frame (Section 7):', F(28, True), '#7a5a2f', anchor='la')
    T(d, (70, ey0 + 56), 'E2 — 60 abstaining tasks, 1 baseline + 2 forced-answer runs (S1-NT)  ·  '
                         'E5 — 31 near-miss + 31 control tasks, 2 hint runs + 1 control run (S1)',
      F(26), '#4c3d26', anchor='la')
    T(d, (2360 - 22, (ey0 + ey1) / 2 - 2), 'not in the 5,400 cells or the 30 comparisons', F(26, True), '#7a5a2f', anchor='rm')

    im.save(os.path.join(OUT, 'fig2.png'), dpi=(220, 220))
    print('scheme fig2 ok')


if __name__ == '__main__':
    fig1()
    fig2()
