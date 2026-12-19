"""只读探查：中间产物 coverage/conflicts 能否预测 Y(正确性)。
若 coverage 层数与 EX|U=1 单调相关，则可做协变量分层的部分识别界（比全局 Manski 界窄）。
这是潜在的新方法增量。不改任何冻结数据。"""
import json, collections

RUNS = {
 'S1-r1':'p5_census_flash_01','S1-r2':'p5_census_flash_rep2','S1-r3':'p5_census_flash_rep3',
 'NT-r1':'p5_census_flash_nothink_01','NT-r2':'p5_census_flash_nothink_rep2',
 'S2-r1':'p5_census_qwen37plus_01','S2-r2':'p5_census_qwen37plus_rep2',
 'S3-r1':'p5_census_glm53flash_02','S3-r2':'p5_census_glm53flash_rep2','S3-r3':'p5_census_glm53flash_rep3',
}

def load(run):
    return [json.loads(l) for l in open(f"runs_p5/{run}/predictions.jsonl", encoding="utf-8")]

def feats(x):
    o = x.get('output')
    cov = (o or {}).get('coverage') or {}
    req = cov.get('requirements') or []
    unc = cov.get('uncovered') or []
    conf = (o or {}).get('conflicts') or []
    eu = (o or {}).get('evidence_units') or []
    ratio = (len(req)-len(unc))/len(req) if req else None
    return {
      'u': x.get('usability'),
      'ex': 1 if x.get('exec_error') is None and x.get('output') and x['output'].get('generated_sql') else 0,
      'dec': (o.get('decision') if o else None),
      'cov_ratio': ratio,
      'n_unc': len(unc), 'n_req': len(req),
      'n_conf': len(conf), 'n_eu': len(eu),
    }

# correctness needs cells dump (y from analysis), map by (sid,arm)
def cellmap(path):
    d=json.load(open(path,encoding='utf-8'))
    return {(c['sid'],c['arm']):c for c in d}

CELLFILES={
 'S1-r1':'p5/_cells_s1_run1.json','S1-r2':'p5/_cells_rep2.json','S1-r3':'p5/_cells_rep3.json',
 'NT-r1':'p5/_cells_nothink1_v2.json','NT-r2':'p5/_cells_nothink2_v2.json',
 'S2-r1':'p5/_cells_qwen_run1.json','S2-r2':'p5/_cells_qwen_run2.json',
 'S3-r1':'p5/_cells_glm_run1.json','S3-r2':'p5/_cells_glm_run2.json','S3-r3':'p5/_cells_glm_run3.json',
}

for tag, run in RUNS.items():
    lines = load(run)
    cm = cellmap(CELLFILES[tag])
    rows=[]
    for x in lines:
        f=feats(x)
        c=cm.get((x['sample_id'],x['arm']))
        if c: f['y']=c['y']  # authoritative EX from frozen dump
        rows.append(f)
    # 分 coverage ratio 桶，看 U=1 的 EX 率
    buckets=collections.defaultdict(lambda:[0,0])  # ratio -> [n_correct, n_usable]
    for f in rows:
        if f.get('u')==1 and f['cov_ratio'] is not None:
            key=round(f['cov_ratio'],2)
            buckets[key][1]+=1
            buckets[key][0]+=f.get('y',0)
    print(f"\n=== {tag}  EX|U=1 by coverage ratio ===")
    for k in sorted(buckets):
        c,n=buckets[k]
        if n>=3:
            print(f"   cov={k:.2f}: {c}/{n}={100*c/n:.1f}%")
    # conflict 桶
    cb=collections.defaultdict(lambda:[0,0])
    for f in rows:
        if f.get('u')==1:
            key=min(f['n_conf'],3)
            cb[key][1]+=1; cb[key][0]+=f.get('y',0)
    print("   EX|U=1 by n_conf(0..3+):", {k:f"{c}/{n}={100*c/n:.0f}%" for k,(c,n) in sorted(cb.items())})
