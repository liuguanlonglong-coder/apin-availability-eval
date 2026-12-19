"""跨全部四种配置验证"分层可复现性梯度"：SQL文本层 vs 决策层 vs 任务集层。只读。"""
import json, itertools

PAIRS = [
 ('S1','p5_census_flash_01','p5_census_flash_rep2'),
 ('NT','p5_census_flash_nothink_01','p5_census_flash_nothink_rep2'),
 ('S2','p5_census_qwen37plus_01','p5_census_qwen37plus_rep2'),
 ('S3','p5_census_glm53flash_02','p5_census_glm53flash_rep2'),
]
def load(r): return [json.loads(l) for l in open(f'runs_p5/{r}/predictions.jsonl',encoding='utf-8')]
def ix(L): return {(x['sample_id'],x['arm']):x for x in L}
def sql(x):
    o=x.get('output'); return (o.get('generated_sql') or '').strip() if o else None
def dec(x):
    o=x.get('output'); return o.get('decision') if o else 'NO_OUTPUT'

print(f"{'cfg':4} {'SQL同':>12} {'决策同':>12} {'决策同(仅ACCEPT对)':>18} {'任务集Jaccard':>14}")
for name,r1,r2 in PAIRS:
    A=ix(load(r1)); B=ix(load(r2)); keys=sorted(set(A)&set(B))
    sql_same=sum(1 for k in keys if sql(A[k])==sql(B[k]) and sql(A[k]))
    dec_same=sum(1 for k in keys if dec(A[k])==dec(B[k]))
    accept_pairs=[k for k in keys if dec(A[k])=='ACCEPT' and dec(B[k])=='ACCEPT']
    acc_sql_same=sum(1 for k in accept_pairs if sql(A[k])==sql(B[k]))
    uA=set(k[0] for k,v in A.items() if v.get('usability')==0)
    uB=set(k[0] for k,v in B.items() if v.get('usability')==0)
    jac=len(uA&uB)/len(uA|uB) if (uA|uB) else 1.0
    print(f"{name:4} {sql_same:>5}/{len(keys)} {dec_same:>5}/{len(keys)} {acc_sql_same:>5}/{len(accept_pairs)} {jac:>10.3f}")
