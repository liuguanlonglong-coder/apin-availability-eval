# -*- coding: utf-8 -*-
"""复核 L14-L17（跨系统流失、数据库聚类 DEFF、缺失信息性、阈值规则）与 §3.6 跨重复稳定性。"""
import json, sys, math, random
from collections import Counter
from itertools import combinations
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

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

def isef(f): return bool(f) and not str(f).startswith('gen_rows_gt_gold')

DATA = {}
for lab, (rdn, anf, cf) in RUNS.items():
    an = json.load(open(HERE / anf, encoding='utf-8'))
    fl = an.get('flags') or {}
    cells = {(c['sid'], c['arm']): c for c in json.load(open(HERE / cf, encoding='utf-8'))}
    pm = {(p['sample_id'], p['arm']): p for p in
          (json.loads(l) for l in open(PROTO / 'runs_p5' / rdn / 'predictions.jsonl', encoding='utf-8'))}
    upp = {}
    for s in SIDS:
        for a in ARMS:
            upp[(s, a)] = (pm[(s, a)]['usability'] == 1) and not isef(fl.get(f'{s}|{a}'))
    lost = {s for s in SIDS if not all(upp[(s, a)] for a in ARMS)}
    DATA[lab] = {'an': an, 'fl': fl, 'cells': cells, 'pm': pm, 'upp': upp, 'lost': lost}

out = {}
print('=== L14 ===')
for lab in ['S1_run1', 'S2_run1', 'S3_run1']:
    print(lab, 'lost', len(DATA[lab]['lost']), round(100*len(DATA[lab]['lost'])/180, 1))
sets = {k: DATA[k]['lost'] for k in ['S1_run1', 'S2_run1', 'S3_run1']}
for a, b in combinations(sets, 2):
    print(a, b, 'inter', len(sets[a] & sets[b]), 'jaccard', round(len(sets[a] & sets[b]) / len(sets[a] | sets[b]), 3))
print('triple', len(set.intersection(*sets.values())), 'union', len(set.union(*sets.values())))
for fam in [['S1_run1', 'S1_rep2', 'S1_rep3'], ['S2_run1', 'S2_rep2'], ['S3_run1', 'S3_rep2', 'S3_rep3']]:
    for a, b in combinations(fam, 2):
        print('same-sys', a, b, round(len(DATA[a]['lost'] & DATA[b]['lost']) / len(DATA[a]['lost'] | DATA[b]['lost']), 3))
# always wrong across 30 cells
always = sum(1 for s in SIDS if all(DATA[l]['cells'][(s, a)]['s'] == 0 for l in RUNS for a in ARMS))
print('always-wrong tasks (30 cells all s=0):', always)
# cross-system oracle: tasks lost in all 3? union=59; tasks with at least one system lost=59; "剩余流失 2" = tasks lost in all 3 systems? yes triple=2
out['l14'] = {'sizes': {k: len(sets[k]) for k in sets},
              'jaccard': {f'{a}-{b}': round(len(sets[a] & sets[b]) / len(sets[a] | sets[b]), 3) for a, b in combinations(sets, 2)},
              'triple': len(set.intersection(*sets.values())), 'union': len(set.union(*sets.values())), 'always_wrong': always}

print('\n=== L15 DEFF ===')
dbs = sorted({by_sid[s]['database_id'] for s in SIDS})
print('n_db', len(dbs), Counter(by_sid[s]['database_id'] for s in SIDS).most_common(4))
by_db = {d: [s for s in SIDS if by_sid[s]['database_id'] == d] for d in dbs}
rng = np.random.default_rng(20261216)
B = 3000
def boot_stats(lost):
    x = np.array([1 if s in lost else 0 for s in SIDS], dtype=float)
    n = len(x); p = x.mean()
    # iid
    idx = rng.integers(0, n, size=(B, n))
    iid = x[idx].mean(axis=1)
    # cluster
    cl = [[1 if s in lost else 0 for s in by_db[d]] for d in dbs]
    clsum = [sum(c) for c in cl]; cllen = [len(c) for c in cl]
    cidx = rng.integers(0, len(dbs), size=(B, len(dbs)))
    cstat = np.array([sum(clsum[j] for j in cidx[b]) / sum(cllen[j] for j in cidx[b]) for b in range(B)])
    se_i = iid.std(ddof=1); se_c = cstat.std(ddof=1)
    return round(p*100, 1), round(se_i*100, 2), [round(a*100, 1) for a in np.percentile(iid, [2.5, 97.5])], round(se_c*100, 2), [round(a*100, 1) for a in np.percentile(cstat, [2.5, 97.5])], round((se_c/se_i)**2, 2)
for lab in RUNS:
    try:
        st = boot_stats(DATA[lab]['lost'])
        print(lab, st)
    except Exception as e:
        print(lab, 'ERR', e)

print('\n=== L16 缺失信息性（U′ 口径，其他 9 run × 3 臂的 U′ 可用格）===')
from collections import defaultdict
for lab in RUNS:
    lost = DATA[lab]['lost']
    num = defaultdict(int); den = defaultdict(int)
    for other in RUNS:
        if other == lab: continue
        for a in ARMS:
            for s in SIDS:
                if DATA[other]['upp'][(s, a)]:
                    num[s] += DATA[other]['cells'][(s, a)]['s']; den[s] += 1
    vals = {s: num[s] / den[s] for s in SIDS if den[s] > 0}
    inL = [vals[s] for s in lost if s in vals]; outL = [vals[s] for s in SIDS if s not in lost and s in vals]
    diffpp = 100 * (sum(inL) / len(inL) - sum(outL) / len(outL))
    xs = np.array([vals[s] for s in SIDS if s in vals], dtype=float); nL = len(inL); N = len(xs)
    rnd = random.Random(20261216); cnt = 0; obs = abs(diffpp)
    for _ in range(10000):
        idx = rnd.sample(range(N), nL); mask = np.ones(N, dtype=bool); mask[idx] = False
        d = 100 * (xs[idx].mean() - xs[mask].mean())
        if abs(d) >= obs - 1e-12: cnt += 1
    print('Up', lab, len(lost), len(inL), round(100*sum(inL)/len(inL), 1), round(100*sum(outL)/len(outL), 1), round(diffpp, 1), round((cnt + 1) / 10001, 3))

(HERE / '_audit_l14_16.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print('written _audit_l14_16.json')
