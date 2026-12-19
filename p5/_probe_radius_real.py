"""只读：用真实 U→U′ 翻转格（评估时执行失败的 U=1 格）计算判决脆弱半径。"""
import json, os, collections

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS={
 'S1_r1':('p5_analysis_flash_01.json','_cells_s1_run1.json'),
 'S1_r2':('p5_analysis_flash_rep2.json','_cells_rep2.json'),
 'S1_r3':('p5_analysis_flash_rep3.json','_cells_rep3.json'),
 'NT_r1':('p5_analysis_flash_nothink_01.json','_cells_nothink1_v2.json'),
 'NT_r2':('p5_analysis_flash_nothink_rep2.json','_cells_nothink2_v2.json'),
 'S2_r1':('p5_analysis_qwen37plus_01.json','_cells_qwen_run1.json'),
 'S2_r2':('p5_analysis_qwen37plus_rep2.json','_cells_qwen_run2.json'),
 'S3_r1':('p5_analysis_glm53flash_02.json','_cells_glm_run1.json'),
 'S3_r2':('p5_analysis_glm53flash_rep2.json','_cells_glm_run2.json'),
 'S3_r3':('p5_analysis_glm53flash_rep3.json','_cells_glm_run3.json'),
}
def verdict(lo,hi):
    return '+' if lo>0 else ('-' if hi<0 else '0')
def is_uprime_fail(flag):
    s=str(flag or '')
    return bool(s) and not s.startswith('gen_rows_gt_gold')
def effs(c):
    ua,ya,ub,yb=c['ua'],c['ya'],c['ub'],c['yb']
    out=[]
    if ua: out.append(('first',(-1 if ya else 0),(-1 if ya else 0) if not ub else 0))
    if ub: out.append(('second',(1 if yb else 0) if ua else 0,(1 if yb else 0)))
    return out
def minc(vals,target,desc):
    vals=sorted(vals,reverse=desc); s=0
    for k,x in enumerate(vals,1):
        if desc and x<=0: return None
        if not desc and x>=0: return None
        s+=x
        if (s>=target) if desc else (s<=target): return k
    return None
def radius(v,lo,hi,cands):
    dl=[x[0] for x in cands]; du=[x[1] for x in cands]; o=[]
    if v=='+': o=[k for k in [minc(dl,-lo,False)] if k]
    elif v=='-': o=[k for k in [minc(du,-hi,True)] if k]
    else: o=[k for k in [minc(dl,-lo+1,True),minc(du,-hi-1,False)] if k]
    return min(o) if o else None

print('run   pair claim bounds       真实U→U′翻转格数  用真实翻转格的主张稳健半径')
for name,(af,cf) in RUNS.items():
    A=json.load(open(os.path.join(ROOT,'p5',af),encoding='utf-8'))
    C=json.load(open(os.path.join(ROOT,'p5',cf),encoding='utf-8'))
    by=collections.defaultdict(dict)
    for c in C: by[c['sid']][c['arm']]=c
    for pname,p in A['pairs'].items():
        a,b=pname.split('__vs__'); lo,hi=p['bounds_tasks']; v=verdict(lo,hi)
        rows=[]
        for sid,arms in by.items():
            ca,cb=arms[a],arms[b]
            c=dict(ua=int(ca['u']),ya=int(ca['y']),ub=int(cb['u']),yb=int(cb['y']),
                   fa=is_uprime_fail(ca.get('flag')),fb=is_uprime_fail(cb.get('flag')))
            rows.append(c)
        flips=[c for c in rows if (c['ua'] and c['fa']) or (c['ub'] and c['fb'])]
        cands=[]
        for c in flips:
            # 修正公式（与 _probe_radius.py 一致）：P 臂格 dlo=-y_P, dhi=1-y_P；Q 臂格 dlo=y_Q-1, dhi=y_Q
            if c['ua'] and c['fa']:
                cands.append((-c['ya'], 1-c['ya']))
            if c['ub'] and c['fb']:
                cands.append((c['yb']-1, c['yb']))
        r=radius(v,lo,hi,cands)
        print(f'{name:6s} {pname.split("__vs__")[1][0]} {v:8s} [{lo:3d},{hi:3d}]  flips={len(flips):2d}  claim_radius_real={r}')
