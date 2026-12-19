# -*- coding: utf-8 -*-
"""核对 APIN_DEEP_AUDIT_12/13 与主表 §3.1–3.11 的数字（L9-L13 + 主表 + 阶梯 + 判决 + 协议敏感性）。"""
import json, sys, re, itertools
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROTO / 'p2'))
import p2_parser as PAR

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
by_sid = {r['sample_id']: r for r in recs}
SIDS = [r['sample_id'] for r in recs]  # frame order
SIDS_SORT = sorted(SIDS)
gold = json.load(open(HERE / 'gold_cache_p5.json', encoding='utf-8'))

def isef(f): return bool(f) and not str(f).startswith('gen_rows_gt_gold')

R = {}
for lab, (rdn, anf, cf) in RUNS.items():
    rd = PROTO / 'runs_p5' / rdn
    preds = [json.loads(l) for l in open(rd / 'predictions.jsonl', encoding='utf-8') if l.strip()]
    logs = [json.loads(l) for l in open(rd / 'run_log.jsonl', encoding='utf-8') if l.strip()]
    an = json.load(open(HERE / anf, encoding='utf-8'))
    cells = json.load(open(HERE / cf, encoding='utf-8'))
    R[lab] = {'rd': rd, 'preds': preds, 'logs': logs, 'an': an,
              'pm': {(p['sample_id'], p['arm']): p for p in preds},
              'lm': {(l['sample_id'], l['arm']): l for l in logs},
              'cm': {(c['sid'], c['arm']): c for c in cells}}

out = {}

# ---------- 主表 ----------
print('=== 主表（从预测/日志/analysis 重算）===')
main = {}
for lab in RUNS:
    pms = R[lab]['pm']; lms = R[lab]['lm']; cm = R[lab]['cm']
    an = R[lab]['an']; anf = an.get('flags') or {}
    row = {}
    for a in ARMS:
        u = sum(pms[(s, a)]['usability'] for s in SIDS)
        ex = sum(cm[(s, a)]['s'] for s in SIDS)
        ef = sum(1 for s in SIDS if isef(anf.get(f'{s}|{a}')))
        over = sum(1 for s in SIDS if str(anf.get(f'{s}|{a}') or '').startswith('gen_rows_gt_gold'))
        to = sum(1 for s in SIDS if str(anf.get(f'{s}|{a}') or '') == '__TIMEOUT_20s__')
        row[a] = {'U': u, 'EX': ex, 'ef': ef, 'over': over, 'to': to}
    tasks = {}
    for s in SIDS:
        us = []
        for a in ARMS:
            up = pms[(s, a)]['usability'] == 1 and not isef(anf.get(f'{s}|{a}'))
            us.append(up)
        tasks[s] = all(us)  # True = all usable (all arms U'=1)
    anyU = sum(1 for s in SIDS if any(pms[(s, a)]['usability'] == 0 for a in ARMS))
    anyUp = sum(1 for s in SIDS if not all(pms[(s, a)]['usability'] == 1 and not isef(anf.get(f'{s}|{a}')) for a in ARMS))
    trunc = sum(1 for l in lms.values() if l.get('finish_reason') == 'length')
    retry = sum(1 for p in pms.values() if p.get('n_calls') == 2)
    row['flags'] = {'over': sum(x['over'] for x in row.values() if isinstance(x, dict)),
                    'ef': sum(x['ef'] for x in row.values() if isinstance(x, dict)),
                    'to': sum(x['to'] for x in row.values() if isinstance(x, dict))}
    row['anyU'] = anyU; row['anyUp'] = anyUp; row['trunc'] = trunc; row['retry'] = retry
    row['finish'] = dict(Counter(l.get('finish_reason') for l in lms.values()))
    main[lab] = row
    print(lab, 'U', [row[a]['U'] for a in ARMS], 'EX', [row[a]['EX'] for a in ARMS],
          'ef', [row[a]['ef'] for a in ARMS], 'flags', row['flags'], 'anyU', anyU, 'anyUp', anyUp,
          'trunc', trunc, 'retry', retry, 'finish', row['finish'])
out['main'] = main

# ---------- 阶梯 ----------
print('\n=== 阶梯 L1-L4 ===')
ladder = {}
for lab in RUNS:
    pms = R[lab]['pm']; cm = R[lab]['cm']; an = R[lab]['an']; anf = an.get('flags') or {}
    l1 = sum(1 for p in pms.values() if p.get('p2_category') != 'parse_failed')
    l2 = sum(pms[(s, a)]['usability'] for s in SIDS for a in ARMS)
    l3 = sum(1 for s in SIDS for a in ARMS if pms[(s, a)]['usability'] == 1 and not isef(anf.get(f'{s}|{a}')))
    l4 = sum(cm[(s, a)]['s'] for s in SIDS for a in ARMS)
    ladder[lab] = [l1, l2, l3, l4]
    print(lab, 'L1-L4', [l1, l2, l3, l4], 'pct', [round(100*x/540, 1) for x in [l1, l2, l3, l4]])
out['ladder'] = ladder

# ---------- L9 逐层稳定性 ----------
print('\n=== L9 逐层稳定性 ===')
def layer(runlab, s, a):
    par = json.loads((R[runlab]['rd'] / 'parsed' / f'{a}__{s}.json').read_text(encoding='utf-8'))
    if par.get('category') == 'parse_failed' or not par.get('data'):
        return None
    d = par['data']
    cand = {x['source_id'] for x in by_sid[s]['retrieved_sources']}
    ev = d.get('evidence_units') or []
    src = frozenset((e.get('source_id') for e in ev if isinstance(e, dict) and e.get('source_id') in cand))
    plan = d.get('composition_plan') or []
    # Planned sources are restricted to the retrieved candidate sources (Table 9B: plan_set / plan_seq).
    plan_seq = tuple(x.get('source_id') for x in plan
                     if isinstance(x, dict) and x.get('source_id') in cand)
    req = d.get('requirements') or []
    cov = d.get('coverage') or {}
    unc = frozenset(cov.get('uncovered') or []) if isinstance(cov, dict) else frozenset()
    sql = (d.get('generated_sql') or '').strip()
    return {'req_n': len(req), 'unc': unc, 'src': src, 'plan_seq': plan_seq,
            'plan_set': frozenset(plan_seq), 'sql': sql}

LAY = {}
n_ok = 0, 0
for lab in RUNS:
    L = {}
    for s in SIDS:
        for a in ARMS:
            v = layer(lab, s, a)
            if v is not None:
                n_ok = (n_ok[0] + 1, 0)
            L[(s, a)] = v
    LAY[lab] = L
PAIRS = [('S1_run1', 'S1_rep2'), ('S1_run1', 'S1_rep3'), ('S1_rep2', 'S1_rep3'),
         ('S1NT_1', 'S1NT_2'), ('S2_run1', 'S2_rep2'),
         ('S3_run1', 'S3_rep2'), ('S3_run1', 'S3_rep3'), ('S3_rep2', 'S3_rep3')]
layer_rows = {}
for r1, r2 in PAIRS:
    n = 0; eq = Counter(); n_sql = 0; eq_sql = 0
    cm1 = R[r1]['cm']; cm2 = R[r2]['cm']
    for s in SIDS:
        for a in ARMS:
            v1 = LAY[r1][(s, a)]; v2 = LAY[r2][(s, a)]
            if v1 is None or v2 is None: continue
            n += 1
            for f in ('req_n', 'unc', 'src', 'plan_set', 'plan_seq'):
                if v1[f] == v2[f]: eq[f] += 1
            # Table 9A/9B: identical SQL text is computed over cells with U = 1 in both runs
            if cm1[(s, a)]['u'] == 1 and cm2[(s, a)]['u'] == 1:
                n_sql += 1
                if v1['sql'] == v2['sql']: eq_sql += 1
    row = {'n': n, **{f: round(100 * eq[f] / n, 1) for f in ('req_n', 'unc', 'src', 'plan_set', 'plan_seq')},
           'sql': round(100 * eq_sql / n_sql, 1) if n_sql else None, 'sql_n': n_sql}
    layer_rows[f'{r1}<->{r2}'] = row
    print(r1, r2, 'n', n, 'sql_n', n_sql, row)
out['l9'] = layer_rows

# ---------- L10 帧序 5 等份 ----------
print('\n=== L10 帧序 Q1-Q5（按 p5_inputs 帧序）===')
l10 = {}
for lab in RUNS:
    cm = R[lab]['cm']
    qs = []
    for q in range(5):
        ids = SIDS[q*36:(q+1)*36]
        ex = sum(cm[(s, a)]['s'] for s in ids for a in ARMS)
        qs.append(round(100 * ex / (36*3), 1))
    l10[lab] = qs
    print(lab, qs)
out['l10'] = l10

# ---------- L11 三态转移 ----------
print('\n=== L11 三态转移（8 对重复，双 U=1 格）===')
mat = Counter(); n_comp = 0; denom_ok = 0; eq_tri = 0; ex_agree = 0
per_pair = {}
for r1, r2 in PAIRS:
    c1 = R[r1]['cm']; c2 = R[r2]['cm']
    m = Counter(); tot = 0
    for s in SIDS:
        for a in ARMS:
            x, y = c1[(s, a)], c2[(s, a)]
            if x['u'] == 1 and y['u'] == 1:
                tot += 1; n_comp += 1
                ax, ay = x.get('ag'), y.get('ag')
                m[(ax, ay)] += 1
                if ax in ('EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT') and ay in ('EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT') and ax == ay:
                    eq_tri += 1
                if (ax == 'EXACT') == (ay == 'EXACT'):
                    ex_agree += 1
    per_pair[f'{r1}<->{r2}'] = {'n': tot, 'diag_tri': sum(m[(k, k)] for k in ('EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT'))}
    mat += m
print('n_comp', n_comp, 'eq_tri', eq_tri, round(100*eq_tri/n_comp, 2), 'ex_agree', ex_agree, round(100*ex_agree/n_comp, 2))
cats = ['EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT', 'EXEC_ERROR', None]
for k, v in sorted(mat.items(), key=lambda x: (str(x[0][0]), str(x[0][1]))):
    print('  ', k, v)
out['l11'] = {'n': n_comp, 'eq_tri': eq_tri, 'eq_tri_pct': round(100*eq_tri/n_comp, 2),
              'ex_agree': ex_agree, 'ex_agree_pct': round(100*ex_agree/n_comp, 2),
              'per_pair': per_pair,
              'mat': {f'{k[0]}|{k[1]}': v for k, v in mat.items()}}

# ---------- L12 重试机制 ----------
print('\n=== L12 重试格 ===')
retry_cells = []
for lab in RUNS:
    for p in R[lab]['preds']:
        if p.get('n_calls') == 2:
            retry_cells.append((lab, p['sample_id'], p['arm']))
print('total retry cells', len(retry_cells))
first_cats = Counter()
repaired = 0
for lab, s, a in retry_cells:
    raw = json.loads((R[lab]['rd'] / 'raw' / f'{a}__{s}.json').read_text(encoding='utf-8'))
    ats = [x for x in raw['attempts'] if 'category' in x]
    first_cats[ats[0]['category'] if ats else None] += 1
    if R[lab]['pm'][(s, a)]['usability'] == 1 and ats and ats[0]['category'] != 'valid_sql':
        # repair definition: first no valid SQL/UNDECIDABLE/REJECT -> second ACCEPT + U=1
        repaired += 1
print('first categories', first_cats, 'repaired(U=1)', repaired)
# both attempts JSON-parseable and repaired
both = []
for lab, s, a in retry_cells:
    p = R[lab]['pm'][(s, a)]
    if p['usability'] != 1: continue
    raw = json.loads((R[lab]['rd'] / 'raw' / f'{a}__{s}.json').read_text(encoding='utf-8'))
    resp = raw['attempt_responses']
    if len(resp) != 2: continue
    r0 = PAR.parse(resp[0].get('raw_text'))
    r1 = PAR.parse(resp[1].get('raw_text'))
    if r0.data is None or r1.data is None: continue
    both.append((lab, s, a, r0, r1))
print('both parseable repaired', len(both))
def d1(x):
    d = x.data
    cand = {z['source_id'] for z in by_sid[x.data and '' or '']} if False else None
    return d
ch_src = ch_plan = ch_req = ch_sql = 0
for lab, s, a, r0, r1 in both:
    cand = {z['source_id'] for z in by_sid[s]['retrieved_sources']}
    def f(d):
        ev = d.get('evidence_units') or []
        src = frozenset((e.get('source_id') for e in ev if isinstance(e, dict) and e.get('source_id') in cand))
        plan = tuple((x.get('source_id') if isinstance(x, dict) else None) for x in (d.get('composition_plan') or []))
        return src, plan, len(d.get('requirements') or []), (d.get('generated_sql') or '').strip()
    s0, p0, q0, x0 = f(r0.data); s1, p1, q1, x1 = f(r1.data)
    ch_src += s0 != s1; ch_plan += p0 != p1; ch_req += q0 != q1; ch_sql += x0 != x1
print('changes src/plan/req/sql', ch_src, ch_plan, ch_req, ch_sql)
out['l12'] = {'total': len(retry_cells), 'first_cats': dict(first_cats), 'repaired': repaired,
              'both': len(both), 'chg': {'src': ch_src, 'plan': ch_plan, 'req': ch_req, 'sql': ch_sql}}

# ---------- L13 gold ROUND ----------
print('\n=== L13 gold ROUND ===')
rn = [r for r in recs if re.search(r'\bROUND\s*\(', r['gold_sql'], re.I)]
print('ROUND tasks', len(rn), '/', len(recs), round(100*len(rn)/len(recs), 1))
# question clue
clue_re = re.compile(r'round|decimal|percent|%|ratio|average|mean|two places|2 decimal|nearest', re.I)
noc = [r for r in rn if not clue_re.search(r['question'] or '')]
print('no clue in question', len(noc), '/', len(rn), round(100*len(noc)/len(rn), 1))
# main digits: first ROUND? top-level last ROUND in SQL? try several
def digits_variants(sql):
    ms = re.findall(r'ROUND\s*\(\s*(.*?)\s*,\s*(\d+)\s*\)', sql, re.I | re.S)
    return [int(m[1]) for m in ms]
first = Counter(); last = Counter(); mx = Counter()
for r in rn:
    ds = digits_variants(r['gold_sql'])
    if ds:
        first[ds[0]] += 1; last[ds[-1]] += 1; mx[max(ds)] += 1
print('first', dict(sorted(first.items())), 'last', dict(sorted(last.items())), 'max', dict(sorted(mx.items())))
# L13 group EX/ROW by B arm across 10 runs
rows = []
for lab in RUNS:
    cm = R[lab]['cm']
    for group, arr in [('ROUND', rn), ('noROUND', [r for r in recs if r not in rn])]:
        c = Counter()
        for r in arr:
            cell = cm[(r['sample_id'], 'B_no_constraint_aligned')]
            if cell['u'] == 1:
                c[cell.get('ag')] += 1
            else:
                c['UNUSABLE'] += 1
        rows.append((lab, group, len(arr) * 1, dict(c)))
# aggregate across 10 runs (B arm)
for group, arr in [('ROUND', rn), ('noROUND', [r for r in recs if r not in rn])]:
    c = Counter()
    for lab in RUNS:
        for r in arr:
            cell = R[lab]['cm'][(r['sample_id'], 'B_no_constraint_aligned')]
            if cell['u'] == 1:
                c[cell.get('ag')] += 1
            else:
                c['UNUSABLE'] += 1
    tot = sum(c.values())
    print(group, 'tot', tot, dict(c), {k: round(100*v/tot, 1) for k, v in c.items()})
    u = tot - c['UNUSABLE']
    print('   pct of U', {k: round(100*v/u, 1) for k, v in c.items() if k != 'UNUSABLE'})
# per run gap (use U denominator? doc says U 格内)
for lab in RUNS:
    vals = {}
    for group, arr in [('R', rn), ('N', [r for r in recs if r not in rn])]:
        c = Counter()
        for r in arr:
            cell = R[lab]['cm'][(r['sample_id'], 'B_no_constraint_aligned')]
            if cell['u'] == 1: c[cell.get('ag')] += 1
        u = sum(c.values())
        vals[group] = (round(100*c['EXACT']/u, 1), round(100*c['ROWCOUNT_ONLY']/u, 1), u)
    print('  ', lab, 'R', vals['R'], 'N', vals['N'], 'gap', round(vals['R'][0]-vals['N'][0], 1))
out['l13'] = {'n_round': len(rn), 'no_clue': len(noc)}

(HERE / '_audit_layers.json').write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
print('written _audit_layers.json')
