# -*- coding: utf-8 -*-
"""协议选择 × 判决复现性：比较器口径与重试预算是否改变'跨 run 一致/不一致'的结论。"""
import json, os, collections, itertools

RUNS=[('S1-r1','p5_census_flash_01'),('S1-r2','p5_census_flash_rep2'),('S1-r3','p5_census_flash_rep3'),
('NT-r1','p5_census_flash_nothink_01'),('NT-r2','p5_census_flash_nothink_rep2'),
('S2-r1','p5_census_qwen37plus_01'),('S2-r2','p5_census_qwen37plus_rep2'),
('S3-r1','p5_census_glm53flash_02'),('S3-r2','p5_census_glm53flash_rep2'),('S3-r3','p5_census_glm53flash_rep3')]
CELLS={'S1-r1':'_cells_s1_run1.json','S1-r2':'_cells_rep2.json','S1-r3':'_cells_rep3.json',
'NT-r1':'_cells_nothink1_v2.json','NT-r2':'_cells_nothink2_v2.json',
'S2-r1':'_cells_qwen_run1.json','S2-r2':'_cells_qwen_run2.json',
'S3-r1':'_cells_glm_run1.json','S3-r2':'_cells_glm_run2.json','S3-r3':'_cells_glm_run3.json'}
GOLD=json.load(open('p5/gold_cache_p5.json',encoding='utf-8'))
def norm(v,d=4):
    if v is None: return ('NULL',)
    if isinstance(v,float): return ('F',round(v,d))
    if isinstance(v,int): return ('F',round(float(v),d))
    return ('S',str(v))
def canon(rows,d=4): return sorted([tuple(norm(c,d) for c in r) for r in rows],key=repr)
def ymode(rows,gold,mode):
    if rows is None or gold is None: return 0
    if mode=='exact': return 1 if rows==gold else 0
    d=2 if mode=='2dp' else 4
    a,b=canon(rows,d),canon(gold,d)
    if a==b: return 1
    if mode=='unordered': return 0
    w=len(rows[0]) if rows else 0
    if 0<w<=6:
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

# load per-run per-cell: u0 (from raw attempt0), u/yf (frozen dump), rows (exec)
DATA={}
for name,run in RUNS:
    ex={}
    for f in os.listdir(f'runs_p5/{run}/exec'):
        d=json.load(open(f'runs_p5/{run}/exec/'+f,encoding='utf-8'))
        arm,sid=f[:-5].split('__',1); ex[(sid,arm)]=d
    cells=json.load(open('p5/'+CELLS[name],encoding='utf-8'))
    C={(c['sid'],c['arm']):c for c in cells}
    u0={}
    for f in os.listdir(f'runs_p5/{run}/raw'):
        d=json.load(open(f'runs_p5/{run}/raw/'+f,encoding='utf-8'))
        arm,sid=f[:-5].split('__',1)
        a=d.get('attempts') or []
        u0[(sid,arm)]=int(bool(a) and a[0].get('category')=='valid_sql')
    DATA[name]=(ex,C,u0)

ARMS=['A_full_constraint','B_no_constraint_aligned','C_no_constraint_no_retry']
def claim(name, mode, retry):
    ex,C,u0=DATA[name]
    out={}
    for ia,ib,tag in [(0,1,'A-B'),(1,2,'B-C'),(0,2,'A-C')]:
        aa,bb=ARMS[ia],ARMS[ib]
        st=[]
        for (sid,arm_dummy),c in C.items():
            pass
        sids=sorted({sid for sid,_ in C})
        for sid in sids:
            us=[]
            for arm in (aa,bb):
                if retry=='off':
                    u=u0[(sid,arm)]
                else:
                    u=int(C[(sid,arm)]['u'])
                rows=ex[(sid,arm)].get('rows') if u else None
                err=ex[(sid,arm)].get('error')
                if not u or rows is None or err:
                    y=0
                else:
                    y=ymode(rows,GOLD[sid],mode)
                us.append((u,y))
            st.append((us[0][0],us[0][1],us[1][0],us[1][1]))
        out[tag]=verdict(*bounds(st))
    return out

print('='*100)
print('P1 | S1 三次 A-B 主张：比较器 × 重试预算（2×2 = 4 种协议）')
print('='*100)
print(f"{'protocol':32s} {'r1':>6s} {'r2':>6s} {'r3':>6s}   一致?")
for mode in ['perm6','2dp','exact']:
    for retry in ['on','off']:
        vs=[claim(n,mode,retry)['A-B'] for n in ['S1-r1','S1-r2','S1-r3']]
        lab=f'compare={mode}, retry={retry}'
        print(f'{lab:32s} {vs[0]:>6s} {vs[1]:>6s} {vs[2]:>6s}   {"YES" if len(set(vs))==1 else "NO"}')

print()
print('='*100)
print('P2 | 全部 10 run 在 4 种协议下的 30 个主张，标签频次')
print('='*100)
for mode in ['perm6','2dp','exact']:
    for retry in ['on','off']:
        cnt=collections.Counter()
        for name,_ in RUNS:
            for k,v in claim(name,mode,retry).items(): cnt[(k,v)]+=1
        print(f'{mode:8s} retry={retry}:',dict(sorted(cnt.items())))

print()
print('='*100)
print('P3 | 比较器单独效应：perm6 → 2dp，哪些对标签改变（retry=on）')
print('='*100)
ch=0
for name,_ in RUNS:
    a=claim(name,'perm6','on'); b=claim(name,'2dp','on')
    for k in a:
        if a[k]!=b[k]:
            ch+=1; print(f'  {name} {k}: {a[k]} -> {b[k]}')
print('总改变对数:',ch,'/30')
