"""只读探查 5b：评估时错误机制、token 效率、中间产物丰富度。"""
import json, os, re, statistics, collections, glob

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
def L(p): return [json.loads(l) for l in open(p,encoding='utf-8') if l.strip()]
def load(name,what):
    d,f,c=RUNS[name]
    if what=='pred': return L(os.path.join(ROOT,'runs_p5',d,'predictions.jsonl'))
    if what=='log':  return L(os.path.join(ROOT,'runs_p5',d,'run_log.jsonl'))
    if what=='ana':  return json.load(open(os.path.join(ROOT,'p5',f),encoding='utf-8'))
    if what=='cells':return json.load(open(os.path.join(ROOT,'p5',c),encoding='utf-8'))

def eclass(flag):
    s=str(flag)
    if s.startswith('gen_rows_gt_gold'): return 'ROW_OVERFLOW(eval guard)'
    if 'TIMEOUT' in s: return 'EVAL_TIMEOUT_20s'
    low=s.lower()
    if 'no such column' in low: return 'no_such_column'
    if 'order by term' in low: return 'order_by_mismatch'
    if 'ambiguous' in low: return 'ambiguous_column'
    if 'syntax' in low or ' near ' in low: return 'syntax'
    if 'distinct' in low and 'window' in low: return 'distinct_window'
    if 'union' in low: return 'union_arity'
    if 'aggregate' in low or 'misuse' in low: return 'aggregate_misuse'
    if 'one statement' in low: return 'multi_statement'
    if 'wrong number of arguments' in low: return 'function_arity'
    if 'no such table' in low: return 'no_such_table'
    return 'other:'+s[:45]

print('='*80)
print('L4b | 评估时（冻结口径）执行失败机制分解；row overflow 单列，不计 U′ 失败')
print('='*80)
for name in RUNS:
    a=load(name,'ana'); flags=a.get('flags',{})
    c=collections.Counter(eclass(v) for v in flags.values())
    execut=sum(v for k,v in c.items() if k!='ROW_OVERFLOW(eval guard)')
    arr=' '.join(f'{k}={v}' for k,v in c.most_common())
    print(f'{name:6s} flags={len(flags):3d} 执行失败={execut:3d} | {arr}')

print()
print('='*80)
print('L7 | token 效率：每正确格的 token 支出（同一 180 任务帧）')
print('='*80)
for name in RUNS:
    lg=load(name,'log'); a=load(name,'ana')
    out=sum(r.get('output_tokens',0) for r in lg); inp=sum(r.get('input_tokens',0) for r in lg)
    ex=sum(a['arms'][arm]['EX_tasks'] for arm in a['arms'])
    u =sum(a['arms'][arm]['usable'] for arm in a['arms'])
    print(f'{name:6s} out_tok={out/1e6:6.2f}M in_tok={inp/1e6:5.2f}M EX格={ex:3d} U格={u:3d} '
          f'out/EX={out/ex if ex else 0:7.0f} out/U={out/u if u else 0:6.0f}')
print('注：不同厂商 token 单价不同，此处只报 token 数，不折算金额。')

def cells_by_key(cells): return {(c['sid'],c['arm']):c for c in cells}
def dec(x):
    o=x.get('output'); return o.get('decision') if o else 'NO_OUTPUT'

print()
print('='*80)
print('L8 | 中间产物丰富度 × EX（在 decision=ACCEPT 且 U=1 的格内）')
print('='*80)
def al(v): return v if isinstance(v,list) else []
def feat(x):
    o=x.get('output') or {}
    cov=o.get('coverage') or {}
    req=al(o.get('requirements')); ev=al(o.get('evidence_units'))
    deps=al(o.get('constraint_dependencies'))
    return dict(
      n_req=len(req), n_ev=len(ev),
      n_block=sum(1 for r in req if isinstance(r,dict) and r.get('blocking')),
      cov_ratio=len(al(cov.get('covered')))/len(req) if req else 0,
      n_unc=len(al(cov.get('uncovered'))), n_sc=len(al(o.get('semantic_constraints'))),
      n_plan=len(al(o.get('composition_plan'))), n_cd=len(al(o.get('compatibility_decisions'))),
      n_conf=len(al(o.get('conflicts'))),
      n_dep=sum(len(al(c.get('depends_on'))) for c in deps if isinstance(c,dict)),
    )
for name in RUNS:
    cells=load(name,'cells')
    if isinstance(cells,dict): continue
    P={(x['sample_id'],x['arm']):x for x in load(name,'pred')}
    keys=[(c['sid'],c['arm']) for c in cells if c.get('u')==1 and (P.get((c['sid'],c['arm'])) and dec(P[(c['sid'],c['arm'])])=='ACCEPT')]
    if not keys: continue
    groups={1:[],0:[]}
    for k in keys:
        f=feat(P[k]); groups[cells_by_key(cells)[k]['y']].append(f)
    if min(len(groups[1]),len(groups[0]))<5:
        print(f'{name:6s} 正确/错误={len(groups[1])}/{len(groups[0])} 样本不足，跳过'); continue
    print(f'{name:6s} EX=1 n={len(groups[1]):3d} EX=0 n={len(groups[0]):3d}')
    for k in ['n_req','n_ev','n_block','cov_ratio','n_unc','n_sc','n_plan','n_cd','n_conf','n_dep']:
        m1=statistics.mean(f[k] for f in groups[1]); m0=statistics.mean(f[k] for f in groups[0])
        print(f'    {k:10s} EX1={m1:6.2f} EX0={m0:6.2f} diff={m1-m0:+6.2f}')

print()
print('='*80)
print('L9 | U=1 格的 SQL 结构复杂度 × 执行可用性 U′（评估时无执行失败）')
print('='*80)
def cx(s):
    if not s: return None
    lo=s.lower()
    return (len(s),len(re.findall(r'\bwith\b',lo)),len(re.findall(r'\bjoin\b',lo)),len(re.findall(r'\bselect\b',lo)))
for name in RUNS:
    a=load(name,'ana'); flags=a.get('flags',{})
    P=load(name,'pred')
    good=[];bad=[]
    for x in P:
        if not x.get('usability'): continue
        c=cx((x.get('output') or {}).get('generated_sql') or '')
        if not c: continue
        k=f"{x['sample_id']}|{x['arm']}"
        fl=flags.get(k,'')
        fail=(fl and not str(fl).startswith('gen_rows_gt_gold'))
        (bad if fail else good).append(c)
    if not bad:
        print(f'{name:6s} U1=执行全通过 n={len(good)}'); continue
    def med(v,i): return round(statistics.median([x[i] for x in v]),1)
    print(f'{name:6s} U′=1 n={len(good):3d} len={med(good,0):6.1f} cte={med(good,1)} join={med(good,2)} sel={med(good,3)} || '
          f'U′=0 n={len(bad):3d} len={med(bad,0):6.1f} cte={med(bad,1)} join={med(bad,2)} sel={med(bad,3)}')
