# -*- coding: utf-8 -*-
"""重试反事实实验（只读）：用 raw/attempts[0].category 构造"首轮即止"的 U0/Y0，
与正式口径（最多重试 1 次）对比，量化重试对可用性/EX/判决的贡献。
"""
import json, os, collections

RUNS = [
 ('S1-r1','p5_census_flash_01'),('S1-r2','p5_census_flash_rep2'),('S1-r3','p5_census_flash_rep3'),
 ('NT-r1','p5_census_flash_nothink_01'),('NT-r2','p5_census_flash_nothink_rep2'),
 ('S2-r1','p5_census_qwen37plus_01'),('S2-r2','p5_census_qwen37plus_rep2'),
 ('S3-r1','p5_census_glm53flash_02'),('S3-r2','p5_census_glm53flash_rep2'),('S3-r3','p5_census_glm53flash_rep3'),
]
ARMS=['A_full_constraint','B_no_constraint_aligned','C_no_constraint_no_retry']
CELLS={
 'S1-r1':'_cells_s1_run1.json','S1-r2':'_cells_rep2.json','S1-r3':'_cells_rep3.json',
 'NT-r1':'_cells_nothink1_v2.json','NT-r2':'_cells_nothink2_v2.json',
 'S2-r1':'_cells_qwen_run1.json','S2-r2':'_cells_qwen_run2.json',
 'S3-r1':'_cells_glm_run1.json','S3-r2':'_cells_glm_run2.json','S3-r3':'_cells_glm_run3.json',
}
def load_yu(name):
    d=json.load(open('p5/'+CELLS[name],encoding='utf-8'))
    return ({f"{c['sid']}|{c['arm']}":c['y'] for c in d},
            {f"{c['sid']}|{c['arm']}":c['u'] for c in d})

def verdict(lo,hi): return 'DIR+' if lo>0 else ('DIR-' if hi<0 else 'UNDET')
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
    return d-(D+Z), d+(E+Z), (C,D,E,Z)

print('='*100)
print('R1 | 首轮即止反事实：U0（attempt0 即 valid_sql） vs 正式 U（含重试）')
print('='*100)
print(f"{'run':8s} " + ' '.join(f'{a[0]:>18s}' for a in [('A','B','C')]) + '   合计 U0→U')
RES={}
for name,run in RUNS:
    by=collections.defaultdict(dict)
    p=os.path.join('runs_p5',run,'raw')
    for f in os.listdir(p):
        d=json.load(open(os.path.join(p,f),encoding='utf-8'))
        arm,sid=f[:-5].split('__',1)
        a0=d.get('attempts') or []
        u0=int(bool(a0) and a0[0].get('category')=='valid_sql')
        by[sid][arm]=dict(u0=u0, natt=len(a0), cats=[x.get('category') for x in a0])
    # Y from frozen analysis (Y_final); if u0==1 then no retry occurred -> Y0=Yf
    yfa, ufa = load_yu(name)
    yf={(k.split('|')[0],k.split('|')[1]):v for k,v in yfa.items()}
    uf={(k.split('|')[0],k.split('|')[1]):v for k,v in ufa.items()}
    res={}
    for arm in ARMS:
        u0=sum(by[s][arm]['u0'] for s in by)
        n2=sum(1 for s in by if by[s][arm]['natt']>1)
        res[arm]=dict(u0=u0,nretr=n2,y0=sum(yf[(s,arm)] for s in by if by[s][arm]['u0']))
    RES[name]=res
    print(f"{name:8s} " + ' '.join(f"{res[a]['u0']:3d}(+{res[a]['nretr']:3d})".rjust(18) for a in ARMS)
          + f"   {sum(res[a]['u0'] for a in ARMS):3d}→{sum(uf.values()):3d}")

print()
print('='*100)
print('R2 | 反事实判决：完全不重试 vs 正式（最多 1 次重试），三对')
print('='*100)
print(f"{'run':8s} {'pair':5s} {'no-retry [lo,hi] verdict':>28s} {'official [lo,hi] verdict':>28s} {'flip'}")
flip=collections.Counter()
for name,run in RUNS:
    by=collections.defaultdict(dict)
    p=os.path.join('runs_p5',run,'raw')
    for f in os.listdir(p):
        d=json.load(open(os.path.join(p,f),encoding='utf-8'))
        arm,sid=f[:-5].split('__',1)
        a0=d.get('attempts') or []
        by[sid][arm]=dict(u0=int(bool(a0) and a0[0].get('category')=='valid_sql'),natt=len(a0))
    yfa, ufa = load_yu(name)
    yf={(k.split('|')[0],k.split('|')[1]):v for k,v in yfa.items()}
    uf={(k.split('|')[0],k.split('|')[1]):v for k,v in ufa.items()}
    for ia,ib,tag in [(0,1,'A-B'),(1,2,'B-C'),(0,2,'A-C')]:
        aa,bb=ARMS[ia],ARMS[ib]
        s0=[(by[s][aa]['u0'], yf[(s,aa)] if by[s][aa]['u0'] else 0,
             by[s][bb]['u0'], yf[(s,bb)] if by[s][bb]['u0'] else 0) for s in by]
        s1=[(uf[(s,aa)],yf[(s,aa)],uf[(s,bb)],yf[(s,bb)]) for s in by]
        l0,h0,c0=bounds(s0); l1,h1,c1=bounds(s1)
        v0,v1=verdict(l0,h0),verdict(l1,h1)
        ch = v0!=v1
        flip[(tag,v1,ch)]+=1
        print(f'{name:8s} {tag:5s} [{l0:3d},{h0:3d}] {v0:6s} [{l1:3d},{h1:3d}] {v1:6s} {"<<<" if ch else ""}')
print()
print('按 pair 汇总翻转数:', {k:v for k,v in flip.items() if k[2]})
