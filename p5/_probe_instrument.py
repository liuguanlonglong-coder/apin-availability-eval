# -*- coding: utf-8 -*-
"""测量仪器消融实验（只读，不改冻结数据）
对 10 次有效 run 的逐格 exec rows，在 4 种比较器下重算 EX，
检查 Y、判决四格与三态是否随比较器改变。
"""
import json, os, itertools, collections

RUNS = [
 ('S1-r1','p5_census_flash_01','p5_analysis_flash_01.json'),
 ('S1-r2','p5_census_flash_rep2','p5_analysis_flash_rep2.json'),
 ('S1-r3','p5_census_flash_rep3','p5_analysis_flash_rep3.json'),
 ('NT-r1','p5_census_flash_nothink_01','p5_analysis_flash_nothink_01.json'),
 ('NT-r2','p5_census_flash_nothink_rep2','p5_analysis_flash_nothink_rep2.json'),
 ('S2-r1','p5_census_qwen37plus_01','p5_analysis_qwen37plus_01.json'),
 ('S2-r2','p5_census_qwen37plus_rep2','p5_analysis_qwen37plus_rep2.json'),
 ('S3-r1','p5_census_glm53flash_02','p5_analysis_glm53flash_02.json'),
 ('S3-r2','p5_census_glm53flash_rep2','p5_analysis_glm53flash_rep2.json'),
 ('S3-r3','p5_census_glm53flash_rep3','p5_analysis_glm53flash_rep3.json'),
]
ARMS = ['A_full_constraint','B_no_constraint_aligned','C_no_constraint_no_retry']
GOLD = json.load(open('p5/gold_cache_p5.json', encoding='utf-8'))

def norm(v, digits):
    if v is None: return ('NULL',)
    if isinstance(v, float): return ('F', round(v, digits))
    if isinstance(v, int): return ('F', round(float(v), digits))
    return ('S', str(v))

def canon(rows, digits=4):
    return sorted([tuple(norm(c, digits) for c in r) for r in rows], key=repr)

def compare(gen, gold, mode):
    """mode: exact / unordered / perm6 / perm6_2dp"""
    if mode == 'exact':
        return 1 if gen == gold else 0
    g = canon(gen, 2 if mode=='perm6_2dp' else 4)
    t = canon(gold, 2 if mode=='perm6_2dp' else 4)
    if g == t: return 1
    if mode == 'unordered': return 0
    wg = len(gen[0]) if gen else 0
    wt = len(gold[0]) if gold else 0
    if wg == wt and 0 < wg <= 6:
        for p in itertools.permutations(range(wg)):
            if p == tuple(range(wg)): continue
            alt = sorted([tuple(norm(r[i], 2 if mode=='perm6_2dp' else 4) for i in p) for r in gen], key=repr)
            if alt == t: return 1
    return 0

def load_exec(run):
    p = os.path.join('runs_p5', run, 'exec')
    out = {}
    for f in os.listdir(p):
        if not f.endswith('.json'): continue
        d = json.load(open(os.path.join(p,f), encoding='utf-8'))
        arm, sid = f[:-5].split('__', 1)
        out[(sid, arm)] = d if False else d  # placeholder
    return out

def load_cells(run):
    p = os.path.join('runs_p5', run, 'exec')
    out = {}
    for f in os.listdir(p):
        if not f.endswith('.json'): continue
        d = json.load(open(os.path.join(p,f), encoding='utf-8'))
        arm, sid = f[:-5].split('__', 1)
        out[(sid, arm)] = d
    return out

MODES = ['exact','unordered','perm6','perm6_2dp']

print('='*100)
print('M1 | 比较器消融：10 run × 540 格，重算 Y（仅 U=1 格参与）')
print('='*100)
print(f"{'run':8s} {'exact':>7s} {'unord':>7s} {'perm6':>7s} {'2dp':>7s}  {'frozen Y':>9s}  {'perm6 vs frozen':>16s}")
ALL = {}
for name, run, af in RUNS:
    ex = load_cells(run)
    ana = json.load(open('p5/'+af, encoding='utf-8'))
    frozen = {(k.split('|')[0], k.split('|')[1]): (v['u'], v['y']) for k,v in ana['cells'].items()} if 'cells' in ana else None
    cnt = collections.Counter()
    mismatch = 0
    for (sid, arm), d in ex.items():
        gold = GOLD.get(sid)
        if gold is None: continue
        rows = d.get('rows')
        err = d.get('error')
        if rows is None or err: continue
        for m in MODES:
            cnt[m] += compare(rows, gold, m)
    # frozen Y sum from analysis
    fy = sum(v['y'] for v in ana.get('cells',{}).values()) if 'cells' in ana else None
    ALL[name] = (cnt, ana)
    if fy is None:
        print(f'{name:8s} ' + ' '.join(f'{cnt[m]:7d}' for m in MODES) + '   n/a')
    else:
        print(f'{name:8s} ' + ' '.join(f'{cnt[m]:7d}' for m in MODES) + f'  {fy:9d}  {cnt["perm6"]-fy:+16d}')

print()
print('='*100)
print('M2 | 比较器消融对判决的影响（A/B/C 三臂、30 对、U 口径固定）')
print('='*100)
def verdict(lo,hi):
    if lo>0: return 'DIR+'
    if hi<0: return 'DIR-'
    return 'UNDET'

def bounds(states):
    C=D=E=Z=0; sa=sb=0
    for ua,ya,ub,yb in states:
        if ua and ub: C+=1
        elif ua: D+=1
        elif ub: E+=1
        else: Z+=1
        if ua: sa+=ya
        if ub: sb+=yb
    d=sa-sb
    return d-(D+Z), d+(E+Z)

def pairs_for(run, mode):
    ex = load_cells(run)
    # load frozen u and p2 category from predictions
    preds = {}
    for line in open(f'runs_p5/{run}/predictions.jsonl', encoding='utf-8'):
        r = json.loads(line)
        preds[(r['sample_id'], r['arm'])] = r
    by = collections.defaultdict(dict)
    for (sid,arm), d in ex.items():
        gold = GOLD.get(sid)
        u = int(preds[(sid,arm)]['usability'])
        y = compare(d['rows'], gold, mode) if (d.get('rows') is not None and not d.get('error')) else 0
        by[sid][arm] = (u, y)
    out = {}
    for a,b in [('A','B'),('A','C'),('B','C')]:
        arm_a = ARMS[0] if a=='A' else ARMS[1] if a=='B' else ARMS[2]
        arm_b = ARMS[0] if b=='A' else ARMS[1] if b=='B' else ARMS[2]
        states = [(by[s][arm_a][0],by[s][arm_a][1],by[s][arm_b][0],by[s][arm_b][1]) for s in by]
        lo,hi = bounds(states)
        out[a+'-'+b] = (lo,hi,verdict(lo,hi))
    return out

print(f"{'run':8s} {'pair':5s} " + ' '.join(f'{m:>28s}' for m in MODES))
flips = collections.Counter()
for name, run, af in RUNS:
    ps = {m: pairs_for(run,m) for m in MODES}
    for pair in ['A-B','A-C','B-C']:
        vs = {m:ps[m][pair][2] for m in MODES}
        ch = len(set(vs.values()))>1
        flips[vs['perm6']] += 1 if ch else 0
        flag = ' <<< FLIP' if ch else ''
        print(f'{name:8s} {pair:5s} ' + ' '.join(f"{str(ps[m][pair][0])+','+str(ps[m][pair][1])+' '+ps[m][pair][2]:>28s}" for m in MODES) + flag)
print()
print('比较器引起判决标签变化的对数（以 perm6 为准）:', dict(flips))
