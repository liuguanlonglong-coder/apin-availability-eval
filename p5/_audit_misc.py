# -*- coding: utf-8 -*-
"""复核 §3.3 / §3.5 / §3.6 / §3.7 / §3.2 条件正确率等。"""
import json, sys
from collections import Counter
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
RUNS = {
    'S1_run1': ('p5_census_flash_01', 'p5_analysis_flash_01.json', '_cells_s1_run1.json'),
    'S1_rep2': ('p5_census_flash_rep2', 'p5_analysis_flash_rep2.json', '_cells_rep2.json'),
    'S1_rep3': ('p5_census_flash_rep3', 'p5_analysis_flash_rep3.json', '_cells_rep3.json'),
    'S1NT_1': ('p5_census_flash_nothink_01', 'p5_analysis_flash_nothink_01.json', '_cells_nothink1_v2.json'),
    'S1NT_2': ('p5_census_flash_nothink_rep2', 'p5_analysis_flash_nothink_rep2.json', '_cells_nothink2_v2.json'),
    'S2_run1': ('p5_census_qwen37plus_01', 'p5_analysis_qwen37plus_01.json', '_cells_qwen_run1.json'),
    'S2_rep2': ('p5_census_qwen37plus_rep2', 'p5_analysis_qwen37plus_rep2.json', '_cells_qwen_run2.json'),
    'S3_run1': ('p5_census_glm53flash_02', 'p5_analysis_glm53flash_02.json', '_cells_glm_run1.json'),
    'S3_rep2': ('p5_census_glm53flash_rep2', 'p5_analysis_glm53flash_rep2.json', '_cells_glm_run2.json'),
    'S3_rep3': ('p5_census_glm53flash_rep3', 'p5_analysis_glm53flash_rep3.json', '_cells_glm_run3.json'),
}
ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
recs = [json.loads(l) for l in open(HERE / 'p5_inputs.jsonl', encoding='utf-8')]
SIDS = sorted(r['sample_id'] for r in recs)
def isef(f): return bool(f) and not str(f).startswith('gen_rows_gt_gold')

DATA = {}
for lab, (rdn, anf, cf) in RUNS.items():
    an = json.load(open(HERE / anf, encoding='utf-8'))
    cells = {(c['sid'], c['arm']): c for c in json.load(open(HERE / cf, encoding='utf-8'))}
    d = PROTO / 'runs_p5' / rdn
    preds = {(p['sample_id'], p['arm']): p for p in (json.loads(l) for l in open(d / 'predictions.jsonl', encoding='utf-8'))}
    raw = {}
    for p in preds.values():
        raw[(p['sample_id'], p['arm'])] = json.loads((d / 'raw' / f"{p['arm']}__{p['sample_id']}.json").read_text(encoding='utf-8'))
    DATA[lab] = {'an': an, 'fl': an.get('flags') or {}, 'cells': cells, 'preds': preds, 'raw': raw, 'rd': d}

print('=== §3.3 判决分布 U / U′ ===')
cntU = Counter(); by_fam = {}
for lab in RUNS:
    an = DATA[lab]['an']
    for k, p in an['pairs'].items():
        v = p['verdict'].replace('DIRECTION-IDENTIFIED', 'DIR').replace('POINT-IDENTIFIED', 'POINT')
        cntU[v] += 1
print('U', cntU, 'decidable', sum(v for k, v in cntU.items() if 'UNDET' not in k))
# U' judge
def verdict(lo, hi):
    if lo == hi and lo > 0: return 'POINT+'
    if lo == hi and lo < 0: return 'POINT-'
    if lo == hi == 0: return 'POINT0'
    if lo > 0: return 'DIR+'
    if hi < 0: return 'DIR-'
    return 'UNDET'
cntUp = Counter(); a_minus_b = {}
for lab in RUNS:
    fl = DATA[lab]['fl']; cells = DATA[lab]['cells']
    a_minus_b[lab] = None
    for P, Q in [('A_full_constraint', 'B_no_constraint_aligned'), ('A_full_constraint', 'C_no_constraint_no_retry'), ('B_no_constraint_aligned', 'C_no_constraint_no_retry')]:
        D = E = Z = 0; sP = sQ = 0
        for s in SIDS:
            up = cells[(s, P)]['u'] == 1 and not isef(fl.get(f'{s}|{P}'))
            uq = cells[(s, Q)]['u'] == 1 and not isef(fl.get(f'{s}|{Q}'))
            sp = cells[(s, P)]['s'] if up else 0
            sq = cells[(s, Q)]['s'] if uq else 0
            sP += sp; sQ += sq
            if up and uq: pass
            elif up: D += 1
            elif uq: E += 1
            else: Z += 1
        lo = (sP - sQ) - (D + Z); hi = (sP - sQ) + (E + Z)
        cntUp[verdict(lo, hi)] += 1
        if P.startswith('A') and Q.startswith('B'):
            a_minus_b[lab] = sP - sQ
print('U′', cntUp)
print('A-B Δ tasks', a_minus_b)

print('\n=== §3.2 条件正确率 EX|U（格级）===')
for lab in RUNS:
    cells = DATA[lab]['cells']
    U = sum(cells[(s, a)]['u'] for s in SIDS for a in ARMS)
    S = sum(cells[(s, a)]['s'] for s in SIDS for a in ARMS)
    print(lab, 'EX|U', round(100 * S / U, 1), 'U', U, 'S', S)

print('\n=== §3.5 阈值（U′）===')
maxabs = 0; minthr = 999; maxt = 0; reached = 0
for lab in RUNS:
    fl = DATA[lab]['fl']; cells = DATA[lab]['cells']
    for P, Q in [('A_full_constraint', 'B_no_constraint_aligned'), ('A_full_constraint', 'C_no_constraint_no_retry'), ('B_no_constraint_aligned', 'C_no_constraint_no_retry')]:
        D = E = Z = 0; sP = sQ = 0
        for s in SIDS:
            up = cells[(s, P)]['u'] == 1 and not isef(fl.get(f'{s}|{P}'))
            uq = cells[(s, Q)]['u'] == 1 and not isef(fl.get(f'{s}|{Q}'))
            if up: sP += cells[(s, P)]['s']
            if uq: sQ += cells[(s, Q)]['s']
            if up and uq: pass
            elif up: D += 1
            elif uq: E += 1
            else: Z += 1
        delta = sP - sQ
        maxabs = max(maxabs, abs(delta))
        thrp = (D + Z) / 180; thrm = (E + Z) / 180
        minthr = min(minthr, thrp, thrm); maxt = max(maxt, thrp, thrm)
        if (delta > 0 and delta / 180 > thrp) or (delta < 0 and -delta / 180 > thrm):
            reached += 1
print('U′ max|Δ| pp', round(100*maxabs/180, 2), 'min thr pp', round(100*minthr, 2), 'max thr pp', round(100*maxt, 2), 'reached', reached)
# U thresholds
maxabsU = 0; minthrU = 999; reachedU = 0; maxtU = 0
for lab in RUNS:
    an = DATA[lab]['an']
    for k, p in an['pairs'].items():
        maxabsU = max(maxabsU, abs(p['delta_obs_tasks']))
        thrp = (p['D_only_first_usable'] + p['Z_neither_usable']) / 180
        thrm = (p['E_only_second_usable'] + p['Z_neither_usable']) / 180
        minthrU = min(minthrU, thrp, thrm); maxtU = max(maxtU, thrp, thrm)
        d = p['delta_obs_tasks']
        if (d > 0 and d / 180 > thrp) or (d < 0 and -d / 180 > thrm): reachedU += 1
print('U max|Δ| pp', round(100*maxabsU/180, 2), 'min thr pp', round(100*minthrU, 2), 'max thr pp', round(100*maxtU, 2), 'reached', reachedU)

print('\n=== §3.6 跨重复稳定性 ===')
PAIRS = [('S1_run1', 'S1_rep2'), ('S1_run1', 'S1_rep3'), ('S1_rep2', 'S1_rep3'),
         ('S1NT_1', 'S1NT_2'), ('S2_run1', 'S2_rep2'),
         ('S3_run1', 'S3_rep2'), ('S3_run1', 'S3_rep3'), ('S3_rep2', 'S3_rep3')]
for r1, r2 in PAIRS:
    c1, c2 = DATA[r1]['cells'], DATA[r2]['cells']
    p1, p2 = DATA[r1]['preds'], DATA[r2]['preds']
    uflip = both = yflip = sq = s_ch = 0; tasks = set()
    for s in SIDS:
        for a in ARMS:
            x, y = c1[(s, a)], c2[(s, a)]
            if x['u'] != y['u']: uflip += 1
            if x['u'] == 1 and y['u'] == 1:
                both += 1
                if x['s'] != y['s']: yflip += 1
                if (p1[(s, a)]['output'].get('generated_sql') or '').strip() == (p2[(s, a)]['output'].get('generated_sql') or '').strip(): sq += 1
            if x['s'] != y['s']:
                s_ch += 1; tasks.add(s)
    print(r1, r2, 'Uflip', uflip, 'both', both, 'Yflip', yflip, f'{100*yflip/both:.2f}%', 'sql_same', sq, f'{100*sq/both:.2f}%', 'Schg', s_ch, 'tasks', len(tasks))

print('\n=== any-arm 不可用任务并集 ===')
def any_unusable(lab, mode):
    p = DATA[lab]['preds']; fl = DATA[lab]['fl']
    out = set()
    for s in SIDS:
        if mode == 'U':
            if any(p[(s, a)]['usability'] == 0 for a in ARMS): out.add(s)
        else:
            if any(not (p[(s, a)]['usability'] == 1 and not isef(fl.get(f'{s}|{a}'))) for a in ARMS): out.add(s)
    return out
for fam, mode in [(['S1_run1', 'S1_rep2', 'S1_rep3'], 'U'), (['S1_run1', 'S1_rep2', 'S1_rep3'], 'Up'),
                  (['S2_run1', 'S2_rep2'], 'Up'), (['S3_run1', 'S3_rep2', 'S3_rep3'], 'Up'),
                  (['S1NT_1', 'S1NT_2'], 'U')]:
    u = set().union(*[any_unusable(l, mode) for l in fam])
    print(fam, mode, len(u), round(100 * len(u) / 180, 1))

print('\n=== §3.7 重试 ===')
for lab in RUNS:
    preds = DATA[lab]['preds']; raw = DATA[lab]['raw']
    first_fail = 0; repaired = 0; retried = 0
    for s in SIDS:
        for a in ['A_full_constraint', 'B_no_constraint_aligned']:
            r = raw[(s, a)]
            cats = [x.get('category') for x in r['attempts'] if 'category' in x]
            if cats and cats[0] != 'valid_sql':
                first_fail += 1
                if preds[(s, a)]['usability'] == 1: repaired += 1
            if preds[(s, a)]['n_calls'] == 2: retried += 1
    c_fail = sum(1 for s in SIDS if preds[(s, 'C_no_constraint_no_retry')]['usability'] == 0)
    print(lab, 'first_fail', first_fail, 'repaired', repaired, f'{100*repaired/first_fail:.1f}%', 'retried', retried, 'C_fail', c_fail)

print('\n=== 部署悬崖 empty_sql ===')
for lab in RUNS:
    preds = DATA[lab]['preds']
    c = Counter(p['p2_category'] for p in preds.values())
    print(lab, 'empty', c.get('empty_sql', 0), round(100*c.get('empty_sql', 0)/540, 1), 'parse_failed', c.get('parse_failed', 0))
