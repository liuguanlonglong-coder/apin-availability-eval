# -*- coding: utf-8 -*-
"""其余声明核对：L10 细节、A4/A5/U″、L13 复杂度、E5 对照逐 run 等。"""
import json, re, sys
from collections import Counter, defaultdict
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
by_sid = {r['sample_id']: r for r in recs}
SIDS = sorted(by_sid)
frame = [r['sample_id'] for r in recs]
def isef(f): return bool(f) and not str(f).startswith('gen_rows_gt_gold')

print('=== L10 重算（predictions 顺序 chunks，即文档口径）===')
for lab, (rdn, anf, cf) in RUNS.items():
    d = PROTO / 'runs_p5' / rdn
    preds = [json.loads(l) for l in open(d / 'predictions.jsonl', encoding='utf-8')]
    cells = {(c['sid'], c['arm']): c for c in json.load(open(HERE / cf, encoding='utf-8'))}
    qs = [round(100 * sum(cells[(p['sample_id'], p['arm'])]['s'] for p in preds[q*108:(q+1)*108]) / 108, 1) for q in range(5)]
    qsf = [round(100 * sum(cells[(s, a)]['s'] for s in frame[q*36:(q+1)*36] for a in ARMS) / 108, 1) for q in range(5)]
    print(lab, 'predchunks', qs, 'frameQ', qsf, 'diffQ1-Q5 pred', round(qs[0]-qs[4], 1), 'frame', round(qsf[0]-qsf[4], 1))

print('\n=== L10 尾档构成（帧序最后36任务）===')
tail = frame[-36:]
print('bench', Counter(by_sid[s]['benchmark'] for s in tail))
print('sources mean', round(sum(len(by_sid[s]['retrieved_sources']) for s in tail) / 36, 2),
      'all', round(sum(len(r['retrieved_sources']) for r in recs) / 180, 2))
print('gold len', round(sum(len(by_sid[s]['gold_sql']) for s in tail) / 36),
      'all', round(sum(len(r['gold_sql']) for r in recs) / 180))
# always wrong per quintile & sometimes-right hit rate (frame order)
cells_all = {lab: {(c['sid'], c['arm']): c for c in json.load(open(HERE / cf, encoding='utf-8'))} for lab, (_, _, cf) in RUNS.items()}
for q in range(5):
    ids = frame[q*36:(q+1)*36]
    always = sometimes = 0; hit = []
    for s in ids:
        ys = [cells_all[lab][(s, a)]['s'] for lab in RUNS for a in ARMS]
        if sum(ys) == 0: always += 1
        elif 0 < sum(ys) < 30: sometimes += 1; hit.append(sum(ys)/30)
    print('Q', q+1, 'always_wrong', always, 'sometimes', sometimes, 'hit_mean', round(sum(hit)/len(hit), 3) if hit else None)

print('\n=== A4 S1-NT empty_sql / decision ===')
for lab in ['S1NT_1', 'S1NT_2']:
    d = PROTO / 'runs_p5' / RUNS[lab][0]
    preds = [json.loads(l) for l in open(d / 'predictions.jsonl', encoding='utf-8')]
    arm = Counter(); dec = Counter()
    for p in preds:
        if p['p2_category'] == 'empty_sql':
            arm[p['arm']] += 1
            dec[(p.get('output') or {}).get('decision')] += 1
    print(lab, 'empty by arm', dict(arm), 'dec', dict(dec))

print('\n=== A5 S1_run1 reasoning tokens ===')
d = PROTO / 'runs_p5' / RUNS['S1_run1'][0]
logs = [json.loads(l) for l in open(d / 'run_log.jsonl', encoding='utf-8')]
raws = [json.loads(x) for x in open(d / 'raw' / 'x')] if False else None
has = sum(1 for l in logs if 'reasoning_tokens' in l)
rea = sum(l.get('reasoning_tokens') or 0 for l in logs if 'reasoning_tokens' in l)
out = sum(l.get('output_tokens') or 0 for l in logs)
print('logs with key', has, '/', len(logs), 'reasoning sum', rea, 'output sum', out, 'ratio', round(100*rea/out, 1))

print('\n=== U″ 敏感性（超时不算不可用）===')
for lab, (rdn, anf, cf) in RUNS.items():
    an = json.load(open(HERE / anf, encoding='utf-8'))
    fl = an.get('flags') or {}
    cells = {(c['sid'], c['arm']): c for c in json.load(open(HERE / cf, encoding='utf-8'))}
    ups = {}
    for a in ARMS:
        ups[a] = sum(1 for s in SIDS if cells[(s, a)]['u'] == 1 and not (isef(fl.get(f'{s}|{a}')) and str(fl.get(f'{s}|{a}')) != '__TIMEOUT_20s__'))
    anylost = sum(1 for s in SIDS if any(not (cells[(s, a)]['u'] == 1 and not (isef(fl.get(f'{s}|{a}')) and str(fl.get(f'{s}|{a}')) != '__TIMEOUT_20s__')) for a in ARMS))
    print(lab, 'anylost', anylost, round(100*anylost/180, 2), 'armUpp', ups)

print('\n=== L13 复杂度（ROUND vs noROUND，gold SQL）===')
agg_re = re.compile(r'\b(COUNT|SUM|AVG|MIN|MAX|TOTAL)\s*\(', re.I)
rn = [r for r in recs if re.search(r'\bROUND\s*\(', r['gold_sql'], re.I)]
nr = [r for r in recs if r not in rn]
for name, arr in [('ROUND', rn), ('noROUND', nr)]:
    print(name, len(arr), 'avg_aggs', round(sum(len(agg_re.findall(r['gold_sql'])) for r in arr) / len(arr), 2),
          'avg_len', round(sum(len(r['gold_sql']) for r in arr) / len(arr)))

print('\n=== E5 control baseline per-run EX (31 tasks, B arm) ===')
ctrl_ids = [json.loads(l)['sample_id'] for l in open(HERE / 'e5_inputs_control31.jsonl', encoding='utf-8')]
for lab, (rdn, anf, cf) in RUNS.items():
    cells = {(c['sid'], c['arm']): c for c in json.load(open(HERE / cf, encoding='utf-8'))}
    ex = sum(cells[(s, 'B_no_constraint_aligned')]['s'] for s in ctrl_ids)
    u = sum(cells[(s, 'B_no_constraint_aligned')]['u'] for s in ctrl_ids)
    print(lab, 'U', u, 'EX', ex, round(100*ex/31, 1))
