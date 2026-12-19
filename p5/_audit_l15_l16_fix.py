# -*- coding: utf-8 -*-
import json, random, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P5 = ROOT / 'p5'
RUNS = {
    'S1_run1': ('p5_census_flash_01', '_cells_s1_run1.json', 'p5_analysis_flash_01.json'),
    'S1_rep2': ('p5_census_flash_rep2', '_cells_rep2.json', 'p5_analysis_flash_rep2.json'),
    'S1_rep3': ('p5_census_flash_rep3', '_cells_rep3.json', 'p5_analysis_flash_rep3.json'),
    'S1NT_1': ('p5_census_flash_nothink_01', '_cells_nothink1_v2.json', 'p5_analysis_flash_nothink_01.json'),
    'S1NT_2': ('p5_census_flash_nothink_rep2', '_cells_nothink2_v2.json', 'p5_analysis_flash_nothink_rep2.json'),
    'S2_run1': ('p5_census_qwen37plus_01', '_cells_qwen_run1.json', 'p5_analysis_qwen37plus_01.json'),
    'S2_rep2': ('p5_census_qwen37plus_rep2', '_cells_qwen_run2.json', 'p5_analysis_qwen37plus_rep2.json'),
    'S3_run1': ('p5_census_glm53flash_02', '_cells_glm_run1.json', 'p5_analysis_glm53flash_02.json'),
    'S3_rep2': ('p5_census_glm53flash_rep2', '_cells_glm_run2.json', 'p5_analysis_glm53flash_rep2.json'),
    'S3_rep3': ('p5_census_glm53flash_rep3', '_cells_glm_run3.json', 'p5_analysis_glm53flash_rep3.json'),
}
ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']


def isef(f):
    return bool(f) and not str(f).startswith('gen_rows_gt_gold')


AUTH = {}
for r, (rd, cf, anf) in RUNS.items():
    an = json.load(open(P5 / anf, encoding='utf-8'))
    fl = an.get('flags') or {}
    preds = [json.loads(l) for l in open(ROOT / 'runs_p5' / rd / 'predictions.jsonl', encoding='utf-8')]
    cells = {(c['sid'], c['arm']): c for c in json.load(open(P5 / cf, encoding='utf-8'))}
    d = {}
    for p in preds:
        k = (p['sample_id'], p['arm'])
        d[k] = {'u': p['usability'], 'y': cells[k]['y'], 'flag': fl.get(p['sample_id'] + '|' + p['arm'])}
    AUTH[r] = d

meta = {rec['sample_id']: rec for rec in (json.loads(l) for l in open(P5 / 'p5_inputs.jsonl', encoding='utf-8'))}
sids = sorted(meta)
db = {s: meta[s]['database_id'] for s in sids}
dbs = sorted(set(db.values()))


def up(c):
    return c['u'] == 1 and not isef(c['flag'])


loss = {r: {s for s in sids if any(not up(AUTH[r][(s, a)]) for a in ARMS)} for r in RUNS}
print("U' loss counts (analysis flags):", {r: len(loss[r]) for r in RUNS})


def diff_rate(sample, run):
    return 100 * sum(1 for s in sample if s in loss[run]) / len(sample)


random.seed(20261216)
B = 3000
print('\nL15 replicated with analysis flags:')
for run in RUNS:
    iid = []
    cl = []
    for _ in range(B):
        s1 = [random.choice(sids) for _ in range(180)]
        iid.append(diff_rate(s1, run))
        pick = [random.choice(dbs) for _ in range(len(dbs))]
        s2 = []
        for d in pick:
            s2.extend([s for s in sids if db[s] == d])
        cl.append(diff_rate(s2, run))
    se = lambda x: statistics.pstdev(x)
    q = lambda x: (sorted(x)[int(.025 * len(x))], sorted(x)[int(.975 * len(x))])
    print(f'{run:8s} {100*len(loss[run])/180:5.1f}% | iid {se(iid):4.2f} CI {q(iid)[0]:4.1f}-{q(iid)[1]:4.1f}'
          f' | cl {se(cl):4.2f} CI {q(cl)[0]:4.1f}-{q(cl)[1]:4.1f} | DEFF {(se(cl)/se(iid))**2:4.2f}')

print('\nL16 cell-pooled (table def) corrected:')
for r in RUNS:
    others = [x for x in RUNS if x != r]

    def diff(ss):
        num = den = 0
        for s in ss:
            for o in others:
                for a in ARMS:
                    c = AUTH[o][(s, a)]
                    if up(c):
                        den += 1
                        num += (1 if c['y'] == 1 else 0)
        return 100 * num / den if den else 0

    l = [s for s in sids if s in loss[r]]
    k = [s for s in sids if s not in loss[r]]
    print(f'{r:8s} n={len(l):3d} lost {diff(l):5.1f} kept {diff(k):5.1f} gap {diff(l)-diff(k):+5.1f}')


print('\nL16 task-mean permutation (seed1 B=10000) corrected:')
def condEX(s, runs):
    num = den = 0
    for rr in runs:
        for a in ARMS:
            c = AUTH[rr][(s, a)]
            if up(c):
                den += 1
                num += 1 if c['y'] == 1 else 0
    return num / den if den else None


for r in RUNS:
    others = [x for x in RUNS if x != r]
    vals = {s: condEX(s, others) for s in sids}
    l = [vals[s] for s in loss[r] if vals[s] is not None]
    k = [vals[s] for s in sids if s not in loss[r] and vals[s] is not None]
    obs = 100 * (statistics.mean(l) - statistics.mean(k))
    comb = l + k
    random.seed(1)
    Bn = 10000
    cnt = 0
    for _ in range(Bn):
        random.shuffle(comb)
        a = statistics.mean(comb[:len(l)])
        b = statistics.mean(comb[len(l):])
        if abs(100 * (a - b)) >= abs(obs):
            cnt += 1
    print(f'{r:8s} n_lost={len(l):3d} gap={obs:+6.1f}pp p={cnt/Bn:.4f}')
