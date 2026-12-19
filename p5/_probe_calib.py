"""正式计算两个候选创新点的数字：
(A) 自报告 coverage 信号对弃答的校准，跨配置漂移（混淆矩阵 + P(abstain|unc))
(B) 可复现性分层梯度：比例层 / 决策归属层 / SQL文本层，跨 S1 三次 run
只读，不改冻结数据。"""
import json, collections, itertools

def load(run):
    return [json.loads(l) for l in open(f"runs_p5/{run}/predictions.jsonl", encoding="utf-8")]

RUNS = {
 'S1-r1':'p5_census_flash_01','S1-r2':'p5_census_flash_rep2','S1-r3':'p5_census_flash_rep3',
 'NT-r1':'p5_census_flash_nothink_01','NT-r2':'p5_census_flash_nothink_rep2',
 'S2-r1':'p5_census_qwen37plus_01','S2-r2':'p5_census_qwen37plus_rep2',
 'S3-r1':'p5_census_glm53flash_02','S3-r2':'p5_census_glm53flash_rep2','S3-r3':'p5_census_glm53flash_rep3',
}
def unc_n(x):
    o=x.get('output')
    if not o: return None
    return len((o.get('coverage') or {}).get('uncovered') or [])
def dec(x):
    o=x.get('output')
    return o.get('decision') if o else 'NO_OUTPUT'
def conf_n(x):
    o=x.get('output')
    return len(o.get('conflicts') or []) if o else None

print("=== (A) 弃答校准：P(abstain | uncovered>0) 与 P(abstain | uncovered=0)，跨配置 ===")
print(f"{'run':8} {'unc>0&abst':>10} {'unc>0':>6} {'P(ab|unc+)':>10} {'unc0&abst':>9} {'unc0':>5} {'P(ab|unc0)':>10} {'conf>0':>7}")
for tag,run in RUNS.items():
    lines=load(run)
    a=b=c=d=0; confpos=0
    for x in lines:
        u=unc_n(x); abst = dec(x) in ('UNDECIDABLE','REJECT') or u is None and dec(x)=='NO_OUTPUT'
        isabst = dec(x)=='UNDECIDABLE' or dec(x)=='REJECT'
        if u is None: continue
        if (conf_n(x) or 0)>0: confpos+=1
        if u>0:
            b+=1
            if isabst: a+=1
        else:
            d+=1
            if isabst: c+=1
    p1=f"{100*a/b:.1f}%" if b else '-'
    p0=f"{100*c/d:.1f}%" if d else '-'
    print(f"{tag:8} {a:>10} {b:>6} {p1:>10} {c:>9} {d:>5} {p0:>10} {confpos:>7}")

print("\n=== (B) 可复现性分层梯度（S1 三次 run，540 格对齐）===")
A=load(RUNS['S1-r1']); B=load(RUNS['S1-r2']); C=load(RUNS['S1-r3'])
def key(x): return (x['sample_id'],x['arm'])
IA={key(x):x for x in A}; IB={key(x):x for x in B}; IC={key(x):x for x in C}
keys=sorted(set(IA)&set(IB)&set(IC))
# 层1: 最终 SQL 文本
def sql(x):
    o=x.get('output'); return (o.get('generated_sql') or '').strip() if o else ''
sql_all=sum(1 for k in keys if sql(IA[k])==sql(IB[k])==sql(IC[k]) and sql(IA[k])!='')
sql_pair=[sum(1 for k in keys if sql(P[k])==sql(Q[k]) and sql(P[k])!='') for P,Q in [(IA,IB),(IA,IC),(IB,IC)]]
# 层2: 决策层 ACCEPT/UNDECIDABLE
def d3(x): return 'A' if dec(x)=='ACCEPT' else ('U' if dec(x)=='UNDECIDABLE' else 'N')
dec_all=sum(1 for k in keys if len({d3(IA[k]),d3(IB[k]),d3(IC[k])})==1)
dec_pair=[sum(1 for k in keys if d3(P[k])==d3(Q[k])) for P,Q in [(IA,IB),(IA,IC),(IB,IC)]]
# 层2b: 曾弃答格中三次都弃答
ever=[k for k in keys if 'U' in (d3(IA[k]),d3(IB[k]),d3(IC[k]))]
allU=[k for k in ever if d3(IA[k])==d3(IB[k])==d3(IC[k])=='U']
# 层3: 比例层（any-arm 不可用任务集）
def unusable_tasks(X):
    s=set()
    for x in X:
        if x.get('usability') if False else False: pass
    s=set(k[0] for k,v in X.items() if v.get('usability')==0)
    return s
uA,uB,uC=unusable_tasks(IA),unusable_tasks(IB),unusable_tasks(IC)
print(f"层1 SQL文本三run全同: {sql_all}/540={100*sql_all/540:.2f}%  (两两同 {sql_pair})")
print(f"层2 decision三run全同: {dec_all}/540={100*dec_all/540:.2f}%  (两两同 {dec_pair})")
print(f"   其中多数类ACCEPT三同: {sum(1 for k in keys if d3(IA[k])==d3(IB[k])==d3(IC[k])=='A')}/540")
print(f"层2b 曾弃答格{len(ever)}中三次全弃: {len(allU)}={100*len(allU)/len(ever):.1f}%")
print(f"层3 任务级不可用集: |A|={len(uA)} |B|={len(uB)} |C|={len(uC)} 交集={len(uA&uB&uC)} 并集={len(uA|uB|uC)}  Jaccard(A,B)={len(uA&uB)/len(uA|uB):.3f}")
