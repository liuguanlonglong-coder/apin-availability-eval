"""只读探查：从 6 个此前未分析的维度扫描 P5 冻结数据。不修改任何数据。"""
import json, os, re, statistics, collections, math

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RUNS = {
 'S1_r1':'p5_census_flash_01','S1_r2':'p5_census_flash_rep2','S1_r3':'p5_census_flash_rep3',
 'NT_r1':'p5_census_flash_nothink_01','NT_r2':'p5_census_flash_nothink_rep2',
 'S2_r1':'p5_census_qwen37plus_01','S2_r2':'p5_census_qwen37plus_rep2',
 'S3_r1':'p5_census_glm53flash_02','S3_r2':'p5_census_glm53flash_rep2','S3_r3':'p5_census_glm53flash_rep3',
}

def load_lines(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(l) for l in f if l.strip()]

def preds(name): return load_lines(os.path.join(ROOT,'runs_p5',RUNS[name],'predictions.jsonl'))
def logs(name):  return load_lines(os.path.join(ROOT,'runs_p5',RUNS[name],'run_log.jsonl'))

def dec(x):
    o = x.get('output')
    return o.get('decision') if o else 'NO_OUTPUT'
def sql(x):
    o = x.get('output')
    return (o.get('generated_sql') or '').strip() if o else None

print('='*78)
print('L1 | 时序漂移：请求顺序 × 延迟 / 失败')
print('='*78)
for name in RUNS:
    lg = logs(name)
    if not lg: continue
    n=len(lg)
    thirds=[lg[:n//3], lg[n//3:2*n//3], lg[2*n//3:]]
    meds=[round(statistics.median(r['latency_ms']) for r in [])] if False else []
    meds=[round(statistics.median([r.get('latency_ms',0) for r in t])) for t in thirds]
    fails=[sum(1 for r in t if r.get('finish_reason')!='stop') for t in thirds]
    toks=[round(statistics.median([r.get('output_tokens',0) for r in t])) for t in thirds]
    # 顺序与延迟的 Spearman（用秩相关近似：顺序本身已是秩）
    vals=[(i,r.get('latency_ms',0)) for i,r in enumerate(lg)]
    xs=[i for i,_ in vals]; ys=[v for _,v in vals]
    mx=sum(xs)/n; my=sum(ys)/n
    num=sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    den=math.sqrt(sum((x-mx)**2 for x in xs)*sum((y-my)**2 for y in ys))
    rho=num/den if den else 0
    print(f'{name:7s} n={n:3d} 延迟中位数 三段={meds} 非stop={fails} out_tok中位={toks} order-latency rho={rho:+.3f}')

print()
print('='*78)
print('L2 | token 经济：弃答/重试的代价')
print('='*78)
for name in RUNS:
    lg=logs(name); pr=preds(name)
    L={(r['sample_id'],r['arm']):r for r in lg}
    g=collections.defaultdict(list)
    for x in pr:
        k=(x['sample_id'],x['arm'])
        r=L.get(k)
        if not r: continue
        g[('decision',dec(x))].append(r.get('output_tokens',0))
        g[('retried',bool(x.get('retried')))].append(r.get('output_tokens',0))
        g[('usability',bool(x.get('usability')))].append(r.get('output_tokens',0))
    def med(key):
        v=g.get(key,[])
        return f'{len(v)}/{round(statistics.median(v)) if v else 0}'
    print(f'{name:7s} ACCEPT {med(("decision","ACCEPT")):>10s} UNDEC {med(("decision","UNDECIDABLE")):>10s} '
          f'| 首轮 {med(("retried",False)):>10s} 重试 {med(("retried",True)):>9s} '
          f'| U1 {med(("usability",True)):>10s} U0 {med(("usability",False)):>9s}  (格数/中位输出token)')

print()
print('='*78)
print('L3 | SQL 结构复杂度 × 可用性 / 执行失败')
print('='*78)
def complexity(s):
    if not s: return None
    low=s.lower()
    return {
      'len':len(s),
      'cte':len(re.findall(r'\bwith\b',low)),
      'join':len(re.findall(r'\bjoin\b',low)),
      'select':len(re.findall(r'\bselect\b',low)),
      'union':len(re.findall(r'\bunion\b',low)),
      'distinct':len(re.findall(r'\bdistinct\b',low)),
    }
for name in ['S1_r1','S1_r2','NT_r1','NT_r2','S2_r1','S3_r1']:
    pr=preds(name)
    ok=[]; bad=[]
    for x in pr:
        c=complexity(sql(x))
        if not c: continue
        (ok if x.get('usability') else bad).append(c)
    if not ok and not bad: continue
    def line(cs,k):
        v=[c[k] for c in cs]
        return round(statistics.median(v),1) if v else 0
    print(f'{name:7s} U=1 n={len(ok):3d} len={line(ok,"len"):5.1f} cte={line(ok,"cte")} join={line(ok,"join")} sel={line(ok,"select")} || '
          f'U=0 n={len(bad):3d} len={line(bad,"len"):5.1f} cte={line(bad,"cte")} join={line(bad,"join")} sel={line(bad,"select")}')

print()
print('='*78)
print('L4 | 执行错误类型学（runner exec_error）')
print('='*78)
def errclass(e):
    if not e: return 'NO_ERROR'
    s=str(e).lower()
    if 'timeout' in s or 'timed out' in s: return 'timeout'
    if 'no such table' in s: return 'no_such_table'
    if 'no such column' in s: return 'no_such_column'
    if 'ambiguous' in s: return 'ambiguous_column'
    if 'syntax' in s: return 'syntax'
    if 'near' in s: return 'near_syntax'
    if 'misuse' in s or 'aggregate' in s: return 'aggregate_misuse'
    if 'row' in s and 'cap' in s: return 'row_cap'
    return 'other:'+str(e)[:60]
for name in RUNS:
    c=collections.Counter(errclass(x.get('exec_error')) for x in preds(name))
    print(f'{name:7s}',dict(c.most_common(6)))

print()
print('='*78)
print('L5 | 任务难度集中度：同一任务在三臂上的可用性')
print('='*78)
for name in ['S1_r1','S1_r2','NT_r1','S2_r1','S3_r1']:
    pr=preds(name)
    by=collections.defaultdict(list)
    for x in pr: by[x['sample_id']].append(1 if x.get('usability') else 0)
    cnt=collections.Counter(sum(v) for v in by.values())
    tot=sum((3-v)*n for v,n in cnt.items())
    vals=sorted([sum(v) for v in by.values()])
    # Gini of per-task failure counts
    f=[3-v for v in vals]; m=len(f); sm=sum(f)
    gini=sum((2*i-m-1)*f[i] for i in range(m))/(m*sm) if sm else 0
    print(f'{name:7s} 三臂可用任务数分布 0/1/2/3 = {[cnt.get(i,0) for i in range(4)]} '
          f'失败格={tot} 失败集中度Gini={gini:.3f}')

print()
print('='*78)
print('L6 | 跨配置预测：S1-NT 弃答能否事前标记 S1 不可用格')
print('='*78)
def idx(name): return {(x['sample_id'],x['arm']):x for x in preds(name)}
tab=collections.Counter()
for nt in ['NT_r1','NT_r2']:
    N=idx(nt)
    for s1 in ['S1_r1','S1_r2','S1_r3']:
        A=idx(s1)
        for k in set(N)&set(A):
            tab[(dec(N[k])=='UNDECIDABLE', bool(A[k].get('usability')))]+=1
    print(f'{nt} vs S1三run:',dict(tab))
n00=tab[(False,False)]; n01=tab[(False,True)]; n10=tab[(True,False)]; n11=tab[(True,True)]
print(f'S1-NT弃答→S1不可用: P(U0|弃答)={n10/(n10+n11):.4f} ({n10}/{n10+n11})  '
      f'P(U0|作答)={n00/(n00+n01):.4f} ({n00}/{n00+n01})  提升={(n10/(n10+n11))/(n00/(n00+n01)) if n00+n01 else 0:.2f}x')
