# -*- coding: utf-8 -*-
"""比较器消融（口径干净版）：用冻结 cells 的 u/flag 做 mask，
执行成功格才用 exec rows 重算不同比较器的 y；超时/SQL错误格一律 y=0。
"""
import json, os, collections, itertools

RUNS=[('S1-r1','p5_census_flash_01','_cells_s1_run1.json'),('S1-r2','p5_census_flash_rep2','_cells_rep2.json'),
('S1-r3','p5_census_flash_rep3','_cells_rep3.json'),('NT-r1','p5_census_flash_nothink_01','_cells_nothink1_v2.json'),
('NT-r2','p5_census_flash_nothink_rep2','_cells_nothink2_v2.json'),('S2-r1','p5_census_qwen37plus_01','_cells_qwen_run1.json'),
('S2-r2','p5_census_qwen37plus_rep2','_cells_qwen_run2.json'),('S3-r1','p5_census_glm53flash_02','_cells_glm_run1.json'),
('S3-r2','p5_census_glm53flash_rep2','_cells_glm_run2.json'),('S3-r3','p5_census_glm53flash_rep3','_cells_glm_run3.json')]
GOLD=json.load(open('p5/gold_cache_p5.json',encoding='utf-8'))
MODES=['perm6','unordered','exact','2dp']

def norm(v,d=4):
    if v is None: return ('NULL',)
    if isinstance(v,float): return ('F',round(v,d))
    if isinstance(v,int): return ('F',round(float(v),d))
    return ('S',str(v))
def canon(rows,d=4): return sorted([tuple(norm(c,d) for c in r) for r in rows],key=repr)
def ym(rows,mode,sid):
    if rows is None: return 0
    g=GOLD[sid]
    if mode=='exact': return 1 if rows==g else 0
    d=2 if mode=='2dp' else 4
    a,b=canon(rows,d),canon(g,d)
    if a==b: return 1
    if mode=='unordered': return 0
    w=len(rows[0]) if rows else 0
    if 0<w<=6 and len(rows)==len(g):
        for p in itertools.permutations(range(w)):
            if p==tuple(range(w)): continue
            if sorted([tuple(norm(r[i],d) for i in p) for r in rows],key=repr)==b: return 1
    return 0
def verdict(lo,hi): return '+' if lo>0 else ('-' if hi<0 else '0')
def bounds(states):
    C=D=E=Z=0; sa=sb=0
    for ua,ya,ub,yb in states:
        if ua and ub: C+=1
        elif ua: D+=1
        elif ub: E+=1
        else: Z+=1
        if ua: sa+=ya
        if ub: sb+=yb
    d=sa-sb; return d-(D+Z),d+(E+Z)

PAIRS=[('A_full_constraint','B_no_constraint_aligned','A-B'),
       ('A_full_constraint','C_no_constraint_no_retry','A-C'),
       ('B_no_constraint_aligned','C_no_constraint_no_retry','B-C')]

print('='*100)
print('C1 | 比较器消融（冻结 u/flag 做 mask）：10 run × 3 对 × 4 比较器')
print('='*100)
print(f"{'run':8s} {'pair':5s} {'perm6':>12s} {'unordered':>12s} {'exact':>12s} {'2dp':>12s}  改变?")
flip=collections.Counter()
for name,run,cf in RUNS:
    ex={}
    for f in os.listdir(f'runs_p5/{run}/exec'):
        d=json.load(open(f'runs_p5/{run}/exec/'+f,encoding='utf-8'))
        arm,sid=f[:-5].split('__',1); ex[(sid,arm)]=d
    cells=json.load(open('p5/'+cf,encoding='utf-8'))
    yc={}
    for c in cells:
        sid,arm=c['sid'],c['arm']; d=ex.get((sid,arm))
        ok=(int(c['u'])==1 and d and d.get('rows') is not None and not d.get('error')
            and 'TIMEOUT' not in str(c.get('flag')))
        for m in MODES:
            yc[(sid,arm,m)]=ym(d['rows'],m,sid) if ok else 0
    by=collections.defaultdict(dict)
    for c in cells: by[c['sid']][c['arm']]=int(c['u'])
    for aa,bb,tag in PAIRS:
        vs={}
        for m in MODES:
            st=[(by[s][aa],yc[(s,aa,m)],by[s][bb],yc[(s,bb,m)]) for s in by]
            lo,hi=bounds(st); vs[m]=(verdict(lo,hi),lo,hi)
        ch=len({v[0] for v in vs.values()})>1
        flip[vs['perm6'][0]]+=1 if ch else 0
        print(f"{name:8s} {tag:5s} " + ' '.join(f'{vs[m][1]:3d},{vs[m][2]:3d} {vs[m][0]:s}'.rjust(12) for m in MODES) + ('  <<<' if ch else ''))
print()
print('perm6 判定下发生比较器翻转的对数（按 perm6 标签分组）:',dict(flip))
