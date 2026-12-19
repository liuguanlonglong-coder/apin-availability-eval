"""暴力枚举交叉验证解析半径（k<=2）：逐格重算四格与区间，不信任增量公式。"""
import json, os, itertools, collections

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

def label(lo,hi):
    if lo==hi: return 'POINT'+('+' if lo>0 else ('-' if lo<0 else '0'))
    return 'DIR+' if lo>0 else ('DIR-' if hi<0 else 'UNDET')
def calc(states):
    C=D=E=Z=sa=sb=0
    for ua,ya,ub,yb in states:
        if ua and ub: C+=1
        elif ua: D+=1
        elif ub: E+=1
        else: Z+=1
        if ua: sa+=ya
        if ub: sb+=yb
    d=sa-sb
    return d-(D+Z), d+(E+Z)

print('run   pair v       解析k  枚举k(<=2)  一致?')
for name,(af,cf) in RUNS.items():
    A=json.load(open(os.path.join(ROOT,'p5',af),encoding='utf-8'))
    C=json.load(open(os.path.join(ROOT,'p5',cf),encoding='utf-8'))
    by=collections.defaultdict(dict)
    for c in C: by[c['sid']][c['arm']]=c
    for pname,p in A['pairs'].items():
        a,b=pname.split('__vs__')
        states=[(int(v[a]['u']),int(v[a]['y']),int(v[b]['u']),int(v[b]['y'])) for v in by.values()]
        lo,hi=p['bounds_tasks']; v=verdict(lo,hi); lab=label(lo,hi)
        assert calc(states)==(lo,hi)
        avail=[i for i,s in enumerate(states) if s[0] or s[2]]
        found=None
        for k in (1,2):
            hit=False
            for combo in itertools.combinations(avail,k):
                ss=states[:]
                for i in combo:
                    ua,ya,ub,yb=ss[i]
                    ss[i]=(0,ya,ub,yb) if ua else (ua,ya,0,yb)
                if verdict(*calc(ss))!=v: hit=True; break
            if hit: found=k; break
        # 解析值（复用脚本内逻辑的独立重述）
        dl=[];du=[]
        for ua,ya,ub,yb in states:
            if ua: dl += [(-1 if ya else 0)]; du += [(-1 if ya else 0) if not ub else 0]
            if ub: dl += [(0 if yb else -1) if ua else 0]; du += [(1 if yb else 0)]
        def mc(vals,target,desc):
            vals=sorted(vals,reverse=desc); s=0
            for k,x in enumerate(vals,1):
                if desc and x<=0: return None
                if not desc and x>=0: return None
                s+=x
                if (s>=target) if desc else (s<=target): return k
            return None
        o=[]
        if v=='+': o=[x for x in [mc(dl,-lo,False)] if x]
        elif v=='-': o=[x for x in [mc(du,-hi,True)] if x]
        else: o=[x for x in [mc(dl,-lo+1,True),mc(du,-hi-1,False)] if x]
        anal=min(o) if o else None
        # 枚举只到2：若解析>2而枚举None，视为一致
        ok = (found==anal) if (anal is not None and anal<=2) else (found is None)
        print(f'{name:6s} {pname.split("__vs__")[1][0]} {lab:8s} [{lo:3d},{hi:3d}] claim={v} 解析k={str(anal):>4s} 枚举k={str(found):>5s} {ok}')
