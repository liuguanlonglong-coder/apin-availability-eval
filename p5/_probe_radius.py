"""只读探查：Availability-Verdict Fragility Radius（判决脆弱半径）。
问题：要让一个已有判决翻转，最少需要把多少个「当前可用」格重新判为不可用？
只做加法分解，不修改任何冻结数据。"""
import json, os, collections

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS={
 'S1_r1':('p5_census_flash_01','p5_analysis_flash_01.json','_cells_s1_run1.json'),
 'S1_r2':('p5_census_flash_rep2','p5_analysis_flash_rep2.json','_cells_rep2.json'),
 'S1_r3':('p5_census_flash_rep3','p5_analysis_flash_rep3.json','_cells_rep3.json'),
 'NT_r1':('p5_census_flash_nothink_01','p5_analysis_flash_nothink_01.json','_cells_nothink1_v2.json'),
 'NT_r2':('p5_census_flash_nothink_rep2','p5_analysis_flash_nothink_rep2.json','_cells_nothink2_v2.json'),
 'S2_r1':('p5_census_qwen37plus_01','p5_analysis_qwen37plus_01.json','_cells_qwen_run1.json'),
 'S2_r2':('p5_census_qwen37plus_rep2','p5_analysis_qwen37plus_rep2.json','_cells_qwen_run2.json'),
 'S3_r1':('p5_census_glm53flash_02','p5_analysis_glm53flash_02.json','_cells_glm_run1.json'),
 'S3_r2':('p5_census_glm53flash_rep2','p5_analysis_glm53flash_rep2.json','_cells_glm_run2.json'),
 'S3_r3':('p5_census_glm53flash_rep3','p5_analysis_glm53flash_rep3.json','_cells_glm_run3.json'),
}
ARMS=['A_full_constraint','B_no_constraint_aligned','C_no_constraint_no_retry']

def verdict(lo,hi):
    if lo==hi: return 'POINT+' if lo>0 else ('POINT-' if lo<0 else 'POINT0')
    if lo>0: return 'DIR+'
    if hi<0: return 'DIR-'
    return 'UNDET'

def effects(cell, first, second):
    """把该格在第一臂(或第二臂)的可用性从1改成0，对(lo,hi)的增量。

    由定义 lo = Δ − (d+z), hi = Δ + (e+z) 直接推出（C→E、D→Z 同值；C→D、E→Z 同值）：
      第一臂(X) 格：dlo = -y_X,      dhi = 1 - y_X
      第二臂(Y) 格：dlo = y_Y - 1,   dhi = y_Y
    因此改判恒不缩小 [lo,hi]：dlo ≤ 0 且 dhi ≥ 0。
    """
    ua,ya = cell['ua'],cell['ya']; ub,yb=cell['ub'],cell['yb']
    out=[]
    if ua:  # 第一臂格：C→E 或 D→Z
        out.append(('first', -ya, 1-ya, ya))
    if ub:  # 第二臂格：C→D 或 E→Z
        out.append(('second', yb-1, yb, yb))
    return out

def min_cells(vals, target, descending):
    """vals 按有利方向排序，累积到跨过 target 的最少格数。"""
    vals=sorted(vals, reverse=descending)
    s=0
    for k,x in enumerate(vals,1):
        if descending and x<=0: return None
        if not descending and x>=0: return None
        s+=x
        if (s>=target) if descending else (s<=target): return k
    return None

def min_k_to_flip(v,lo,hi,cands):
    dls=[c[0] for c in cands]; dus=[c[1] for c in cands]
    opts=[]
    if v=='POINT+':
        for k in [min_cells(dls,-lo,False), min_cells(dus,-hi,False)]:
            if k: opts.append((k,'lower/upper→0'))
    elif v=='POINT-':
        for k in [min_cells(dls,-lo,True), min_cells(dus,-hi,True)]:
            if k: opts.append((k,'lower/upper→0'))
    elif v=='DIR+':
        k=min_cells(dls,-lo,False)   # lower<=0 即 UNDET
        if k: opts.append((k,'lower→<=0'))
    elif v=='DIR-':
        k=min_cells(dus,-hi,True)    # upper>=0 即 UNDET
        if k: opts.append((k,'upper→>=0'))
    return min(opts) if opts else None

def _selftest_effects():
    """用逐格重算核对 8 种单格改判的 (dlo,dhi) 增量，防止公式退化。"""
    def bounds(st):
        D=E=Z=0; sa=sb=0
        for ua,ya,ub,yb in st:
            if ua and ub: pass
            elif ua: D+=1
            elif ub: E+=1
            else: Z+=1
            sa+=ua*ya; sb+=ub*yb
        d=sa-sb
        return d-(D+Z), d+(E+Z)
    base=[(1,0,1,0),(1,0,0,0),(0,0,1,0),(0,0,0,0)]
    cases=[]
    for y in (1,0): cases.append(({'ua':1,'ya':y,'ub':1,'yb':0},'first',(0,y,1,0)))
    for y in (1,0): cases.append(({'ua':1,'ya':y,'ub':0,'yb':0},'first',(0,y,0,0)))
    for y in (1,0): cases.append(({'ua':1,'ya':0,'ub':1,'yb':y},'second',(1,0,0,y)))
    for y in (1,0): cases.append(({'ua':0,'ya':0,'ub':1,'yb':y},'second',(0,0,0,y)))
    for cell,which,flipped in cases:
        orig=(cell['ua'],cell['ya'],cell['ub'],cell['yb'])
        l0,h0=bounds(base+[orig])
        fv=cell['ya'] if which=='first' else cell['yb']
        st2=base+[((0,fv,cell['ub'],cell['yb']) if which=='first' else (cell['ua'],cell['ya'],0,fv))]
        l1,h1=bounds(st2)
        dl,du,_=[(a,b,c) for w,a,b,c in effects(cell,None,None) if w==which][0]
        assert (dl,du)==(l1-l0,h1-h0),(cell,which,(dl,du),(l1-l0,h1-h0))


_selftest_effects()
rows=[]
print('='*88)
print('判决脆弱半径：把「当前可用」格改判为不可用，使判决翻转所需最少格数')
print('='*88)
for name,(rd,af,cf) in RUNS.items():
    A=json.load(open(os.path.join(ROOT,'p5',af),encoding='utf-8'))
    cells=json.load(open(os.path.join(ROOT,'p5',cf),encoding='utf-8'))
    by=collections.defaultdict(dict)
    for c in cells: by[c['sid']][c['arm']]=c
    for pname,p in A['pairs'].items():
        a,b=pname.split('__vs__')
        lo,hi=p['bounds_tasks']
        v=verdict(lo,hi)
        # 重算四格校验
        C=D=E=Z=0; ca=[]
        for sid,arms in by.items():
            ca_=arms[a]; cb_=arms[b]
            ua,ya=int(ca_['u']),int(ca_['y']); ub,yb=int(cb_['u']),int(cb_['y'])
            if ua and ub: C+=1
            elif ua: D+=1
            elif ub: E+=1
            else: Z+=1
            ca.append(dict(ua=ua,ya=ya,ub=ub,yb=yb))
        delta=sum(c['ya'] for c in ca)-sum(c['yb'] for c in ca)
        lo2=delta-(D+Z); hi2=delta+(E+Z)
        assert (lo2,hi2)==(lo,hi), (name,pname,(lo2,hi2),(lo,hi))
        cands=[]
        for c in ca:
            for who,dl,du,_ in effects(c,a,b): cands.append((dl,du))
        res=min_k_to_flip(v,lo,hi,cands)
        if v=='UNDET':
            # UNDET 没有方向主张，不定义 ρ（不报告“翻成 DIR”的格数，避免与 ρ 混淆）
            k=None; tag='UNDET'
        else:
            k=res[0] if res else None; tag=v
        rows.append((name,pname.split('__vs__')[1][0],v,lo,hi,k,tag))
        print(f'{name:6s} {pname.split("__vs__")[1][0]}  {v:8s} [{lo:3d},{hi:3d}]  radius={k}')

print()
print('='*88)
print('汇总')
print('='*88)
cnt=collections.Counter()
for name,pair,v,lo,hi,k,tag in rows:
    if v!='UNDET': cnt[(v,k)]+=1
for key,n in sorted(cnt.items()): print(key,n)
print('可判判决数', sum(1 for r in rows if r[2]!='UNDET'))
print('其中 radius<=1 :',sum(1 for r in rows if r[2]!='UNDET' and r[5] is not None and r[5]<=1))
print('radius=2 :',sum(1 for r in rows if r[2]!='UNDET' and r[5]==2))
