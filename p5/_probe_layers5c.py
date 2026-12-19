"""只读探查 5c：复杂度预测力（AUC）、任务难度中介、错误机制占比、时序漂移。"""
import json, os, re, statistics, collections

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS={
 'S1_r1':('p5_census_flash_01','p5_analysis_flash_01.json'),
 'S1_r2':('p5_census_flash_rep2','p5_analysis_flash_rep2.json'),
 'S1_r3':('p5_census_flash_rep3','p5_analysis_flash_rep3.json'),
 'NT_r1':('p5_census_flash_nothink_01','p5_analysis_flash_nothink_01.json'),
 'NT_r2':('p5_census_flash_nothink_rep2','p5_analysis_flash_nothink_rep2.json'),
 'S2_r1':('p5_census_qwen37plus_01','p5_analysis_qwen37plus_01.json'),
 'S2_r2':('p5_census_qwen37plus_rep2','p5_analysis_qwen37plus_rep2.json'),
 'S3_r1':('p5_census_glm53flash_02','p5_analysis_glm53flash_02.json'),
 'S3_r2':('p5_census_glm53flash_rep2','p5_analysis_glm53flash_rep2.json'),
 'S3_r3':('p5_census_glm53flash_rep3','p5_analysis_glm53flash_rep3.json'),
}
def L(p): return [json.loads(l) for l in open(p,encoding='utf-8') if l.strip()]
def pred(n): return L(os.path.join(ROOT,'runs_p5',RUNS[n][0],'predictions.jsonl'))
def ana(n): return json.load(open(os.path.join(ROOT,'p5',RUNS[n][1]),encoding='utf-8'))
def cx(s):
    lo=s.lower()
    return (len(s),len(re.findall(r'\bselect\b',lo)),len(re.findall(r'\bjoin\b',lo)))
def auc(pos,neg):
    if not pos or not neg: return float('nan')
    tot=0
    for a in pos:
        for b in neg:
            tot += 1 if a>b else (0.5 if a==b else 0)
    return tot/(len(pos)*len(neg))

print('='*80)
print('P1 | 在 U=1 格内：SQL 结构复杂度预测「评估时执行失败 U′=0」的 AUC')
print('='*80)
for n in RUNS:
    a=ana(n); flags=a.get('flags',{}); P=pred(n)
    m={0:[],1:[],2:[]}
    for x in P:
        if not x.get('usability'): continue
        c=cx((x.get('output') or {}).get('generated_sql') or '')
        fl=str(flags.get(f"{x['sample_id']}|{x['arm']}",''))
        fail=bool(fl) and not fl.startswith('gen_rows_gt_gold')
        m[int(fail)].extend(c) if False else None
    pos=[]; neg=[]
    for x in P:
        if not x.get('usability'): continue
        c=cx((x.get('output') or {}).get('generated_sql') or '')
        fl=str(flags.get(f"{x['sample_id']}|{x['arm']}",''))
        fail=bool(fl) and not fl.startswith('gen_rows_gt_gold')
        (pos if fail else neg).append(c)
    print(f'{n:6s} U1成功={len(neg):3d} U1执行失败={len(pos):2d} | AUC(len)={auc([c[0] for c in pos],[c[0] for c in neg]):.3f} '
          f'AUC(#SELECT)={auc([c[1] for c in pos],[c[1] for c in neg]):.3f} '
          f'AUC(#JOIN)={auc([c[2] for c in pos],[c[2] for c in neg]):.3f}')

print()
print('='*80)
print('P2 | 任务难度中介：Gold SQL 复杂度 vs 模型生成 requirement 数 vs EX')
print('='*80)
IN={r['sample_id']:r for r in L(os.path.join(ROOT,'p5','p5_inputs.jsonl'))}
G={k:cx(v.get('gold_sql') or '') for k,v in IN.items()}
for n in ['S1_r1','NT_r1','S2_r1','S3_r1']:
    cells_path=os.path.join(ROOT,'p5',{'S1_r1':'_cells_s1_run1.json','NT_r1':'_cells_nothink1_v2.json','S2_r1':'_cells_qwen_run1.json','S3_r1':'_cells_glm_run1.json'}[n])
    C=json.load(open(cells_path,encoding='utf-8'))
    P={(x['sample_id'],x['arm']):x for x in pred(n)}
    g1=[];g0=[];r1=[];r0=[]
    for c in C:
        if c.get('u')!=1: continue
        o=(P.get((c['sid'],c['arm'])) or {}).get('output') or {}
        nr=len(o.get('requirements') or [])
        if c.get('y')==1: g1.append(G[c['sid']]); r1.append(nr)
        else: g0.append(G[c['sid']]); r0.append(nr)
    def m(v,i): return round(statistics.mean([x[i] for x in v]),2)
    print(f'{n:6s} EX1 n={len(g1):3d} gold_len={m(g1,0):6.1f} gold_sel={m(g1,1)} || EX0 n={len(g0):3d} gold_len={m(g0,0):6.1f} gold_sel={m(g0,1)} '
          f'|| n_req EX1={statistics.mean(r1):.2f} EX0={statistics.mean(r0):.2f}')

print()
print('='*80)
print('P3 | 错误机制占比（10 run 合计，评估时 flags，不含 row overflow）')
print('='*80)
def eclass(s):
    s=str(s); lo=s.lower()
    if 'timeout' in lo: return 'EVAL_TIMEOUT_20s'
    if 'no such column' in lo: return 'no_such_column'
    if 'order by term' in lo: return 'order_by_mismatch'
    if 'ambiguous' in lo: return 'ambiguous_column'
    if 'syntax' in lo or ' near ' in lo: return 'syntax'
    if 'union' in lo: return 'union_arity'
    if 'aggregate' in lo or 'misuse' in lo: return 'aggregate_misuse'
    if 'one statement' in lo: return 'multi_statement'
    if 'wrong number of arguments' in lo: return 'function_arity'
    if 'distinct' in lo and 'window' in lo: return 'distinct_window'
    return 'other'
C=collections.Counter()
for n in RUNS:
    for v in ana(n).get('flags',{}).values():
        if str(v).startswith('gen_rows_gt_gold'): continue
        C[eclass(v)]+=1
tot=sum(C.values())
for k,v in C.most_common(): print(f'  {k:22s} {v:3d}  {100*v/tot:5.1f}%')
print('  TOTAL',tot)

print()
print('='*80)
print('P4 | 任务顺序是否跨 run 一致 + 超时/失败是否聚在尾部')
print('='*80)
orders={n:[r['sample_id'] for r in pred(n)] for n in RUNS}
base=orders['S1_r1']
for n in RUNS: print(f'{n:6s} 与S1_r1顺序相同={orders[n]==base}')
for n in RUNS:
    a=ana(n); fl=a.get('flags',{})
    seq=orders[n]; n3=len(seq)//3
    cnt=[0,0,0]
    for i,sid in enumerate(seq):
        k=f'{sid}|'
        if any(str(v).startswith('__TIMEOUT') and kk.startswith(k) for kk,v in fl.items()):
            cnt[min(i//n3,2)]+=1
    print(f'{n:6s} eval-time timeout 三段分布={cnt}')
