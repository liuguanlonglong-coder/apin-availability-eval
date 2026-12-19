"""把 _probe_repair2 找到的可修复格注入冻结 cells，重算30对判决。
只读：不写回任何冻结文件。
"""
import json, re, sys, sqlite3, time, difflib, collections
sys.path.insert(0,'.'); sys.path.insert(0,'p5')
from build_inputs import db_path
import metrics_v2 as M
import importlib.util
spec=importlib.util.spec_from_file_location('rep','p5/_probe_repair2.py')
# 不 import 执行主体：直接复制必要函数（避免副作用）
INP={json.loads(l)['sample_id']:json.loads(l) for l in open('p5/p5_inputs.jsonl',encoding='utf-8')}
GOLD=json.load(open('p5/gold_cache_p5.json',encoding='utf-8'))
RUNS={
 'S1-r1':('p5_census_flash_01','p5_analysis_flash_01.json','_cells_s1_run1.json'),
 'S1-r2':('p5_census_flash_rep2','p5_analysis_flash_rep2.json','_cells_rep2.json'),
 'S1-r3':('p5_census_flash_rep3','p5_analysis_flash_rep3.json','_cells_rep3.json'),
 'NT-r1':('p5_census_flash_nothink_01','p5_analysis_flash_nothink_01.json','_cells_nothink1_v2.json'),
 'NT-r2':('p5_census_flash_nothink_rep2','p5_analysis_flash_nothink_rep2.json','_cells_nothink2_v2.json'),
 'S2-r1':('p5_census_qwen37plus_01','p5_analysis_qwen37plus_01.json','_cells_qwen_run1.json'),
 'S2-r2':('p5_census_qwen37plus_rep2','p5_analysis_qwen37plus_rep2.json','_cells_qwen_run2.json'),
 'S3-r1':('p5_census_glm53flash_02','p5_analysis_glm53flash_02.json','_cells_glm_run1.json'),
 'S3-r2':('p5_census_glm53flash_rep2','p5_analysis_glm53flash_rep2.json','_cells_glm_run2.json'),
 'S3-r3':('p5_census_glm53flash_rep3','p5_analysis_glm53flash_rep3.json','_cells_glm_run3.json'),
}
def classify(flag):
    s=str(flag)
    if 'no such column' in s.lower(): return 'no_such_column'
    if 'ORDER BY term' in s: return 'order_by'
    if 'only execute one statement' in s: return 'multi_stmt'
    if 'ambiguous column name' in s: return 'ambiguous'
    if 'no such table' in s.lower(): return 'no_such_table'
    if 'syntax error' in s: return 'syntax'
    if 'window function' in s or 'aggregate function' in s or 'DISTINCT is not supported' in s: return 'window'
    if 'SELECTs to the left and right' in s: return 'setop'
    return 'other'
def alias_map(sql):
    mp={}
    for m in re.finditer(r'\b(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?',sql,re.I):
        t=m.group(1); a=(m.group(2) or t).strip('"`[]')
        if a.upper() in {'ON','WHERE','GROUP','ORDER','LEFT','RIGHT','INNER','CROSS','FULL','OUTER','UNION','JOIN','LIMIT','HAVING','SET','NATURAL'}: a=t
        mp[a.lower()]=t
    return mp
def schema_cols(inp): return {t.lower():[c['name'] for c in v['columns']] for t,v in inp['schema']['tables'].items()}
def best_col(name,cols,cutoff=0.62):
    n=re.sub(r'[^a-z0-9_]','',str(name).lower()); scored=[]
    for c in cols:
        cn=re.sub(r'[^a-z0-9_]','',str(c).lower()); r=difflib.SequenceMatcher(None,n,cn).ratio()
        if n==cn: r=1.0
        scored.append((r,c))
    scored.sort(reverse=True)
    return scored[0] if scored and scored[0][0]>=cutoff else None
def strip_order(sql):
    return re.compile(r'\bORDER\s+BY\b.*?(?=\bLIMIT\b|\)|;|$)',re.I|re.S).subn(' ',sql)[0]
def first_stmt(sql):
    p=sql.split(';'); return ';'.join(p[:1]).strip()+';' if len(p)>1 else sql
def repair_variants(sql,flag,inp):
    cls=classify(flag); amap=alias_map(sql); sc=schema_cols(inp)
    if cls=='multi_stmt': return [(first_stmt(sql),'first_stmt')]
    if cls=='order_by': return [(strip_order(sql),'strip_order')]
    if cls=='no_such_column':
        m=re.search(r'no such column:\s*([^\n]+)',flag,re.I)
        if not m: return []
        miss=m.group(1).strip().strip('"`[]')
        if '.' in miss:
            alias,col=miss.split('.',1); alias=alias.lower(); table=amap.get(alias)
            if table and table in sc:
                r=best_col(col,sc[table])
                if r: return [(re.sub(re.escape(miss),f'{alias}."{r[1]}"',sql,flags=re.I),f'col_rename:{miss}->{r[1]}')]
            return [(re.sub(re.escape(miss),col,sql,flags=re.I),f'alias_drop:{miss}->{col}')]
        allc=[c for cs in sc.values() for c in cs]; r=best_col(miss,allc)
        if r: return [(re.sub(r'(?<![`"\[\w])'+re.escape(miss)+r'(?![`"\]])',f'"{r[1]}"',sql,flags=re.I),f'col_rename:{miss}->{r[1]}')]
        return []
    if cls=='ambiguous':
        m=re.search(r'ambiguous column name:\s*([^\n]+)',flag,re.I)
        if not m: return []
        col=m.group(1).strip().strip('"`[]')
        cands=[a for a,t in amap.items() if col.lower() in [c.lower() for c in sc.get(t,[])]]
        return [(re.sub(r'(?<![`"\[\w.])'+re.escape(col)+r'(?![`"\]])',f'{a}.{col}',sql,flags=re.I),f'qualify:{col}->{a}') for a in cands[:4]]
    return []
def run_sql(path,sql,limit=8):
    con=sqlite3.connect(str(path),timeout=limit); t0=time.monotonic()
    con.set_progress_handler(lambda:1 if time.monotonic()-t0>limit else 0,200000)
    try:
        rows=con.execute(sql).fetchmany(5001)
        return (None if len(rows)>5000 else rows),None
    except Exception as e: return None,str(e)[:100]
    finally: con.close()
def bounds(cells,aa,bb):
    by={(c['sid'],c['arm']):c for c in cells}; sids={c['sid'] for c in cells}
    C=D=E=Z=0; sa=sb=0
    for sid in sids:
        ca,cb=by[(sid,aa)],by[(sid,bb)]; ua,ub=int(ca['u']),int(cb['u']); ya,yb=int(ca['y']),int(cb['y'])
        if ua and ub: C+=1
        elif ua: D+=1
        elif ub: E+=1
        else: Z+=1
        if ua: sa+=ya
        if ub: sb+=yb
    d=sa-sb; return d-(D+Z),d+(E+Z)
def verdict(lo,hi): return '+' if lo>0 else ('-' if hi<0 else '0')
def lab(lo,hi): return f'[{lo},{hi}]{verdict(lo,hi)}'
PAIRS=[('A','A_full_constraint','B_no_constraint_aligned'),('AC','A_full_constraint','C_no_constraint_no_retry'),('BC','B_no_constraint_aligned','C_no_constraint_no_retry')]

print('run     pair  frozen            repaired          changed')
chg=collections.Counter(); recovered=collections.Counter()
for name,(run,af,cf) in RUNS.items():
    an=json.load(open('p5/'+af,encoding='utf-8'))
    pred={}
    for line in open(f'runs_p5/{run}/predictions.jsonl',encoding='utf-8'):
        r=json.loads(line); pred[(r['sample_id'],r['arm'])]=(r.get('output') or {}).get('generated_sql') or ''
    cells=json.load(open('p5/'+cf,encoding='utf-8'))
    fixed=[]
    for k,v in an.get('flags',{}).items():
        s=str(v)
        if s.startswith('gen_rows_gt_gold') or 'TIMEOUT' in s: continue
        sid,arm=k.split('|',1); sql=pred.get((sid,arm),'')
        if not sql.strip(): continue
        inp=INP.get(sid); 
        if not inp: continue
        db=db_path(inp['database_id'],inp['benchmark'])
        if not db: continue
        for cand,rule in repair_variants(sql,s,inp):
            rows,err=run_sql(db,cand)
            if err is None and M.compare(rows,GOLD[sid])[0]=="EXACT":
                fixed.append((sid,arm,rule)); break
    recovered[name]=len(fixed)
    for c in cells:
        for sid,arm,_ in fixed:
            if c['sid']==sid and c['arm']==arm:
                c['y']=1; c['u']=1
    for pn,aa,bb in PAIRS:
        a0,b0=bounds(json.load(open('p5/'+cf,encoding='utf-8')),aa,bb)
        a1,b1=bounds(cells,aa,bb)
        c_=verdict(a0,b0)!=verdict(a1,b1)
        if c_: chg[name]+=1
        print(f'{name:7s} {pn:3s} {lab(a0,b0):14s} {lab(a1,b1):14s} {"YES" if c_ else ""}')
print()
print('每 run 修复格数:',dict(recovered))
print('判决改标签数:',dict(chg),'总计',sum(chg.values()))
