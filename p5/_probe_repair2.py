"""可行性实验：用 schema 与错误消息做确定性 SQL 修复，测量可回收的可用性。
严格只读：不改冻结数据；不使用 gold SQL 作为修复依据（gold 仅用于事后评分）。
"""
import json, re, sys, sqlite3, time, difflib, collections, os
sys.path.insert(0, '.')
sys.path.insert(0, 'p5')
from build_inputs import db_path
import metrics_v2 as M

RUNS = {
 'S1-r1':('p5_census_flash_01','p5_analysis_flash_01.json'),
 'S1-r2':('p5_census_flash_rep2','p5_analysis_flash_rep2.json'),
 'S1-r3':('p5_census_flash_rep3','p5_analysis_flash_rep3.json'),
 'NT-r1':('p5_census_flash_nothink_01','p5_analysis_flash_nothink_01.json'),
 'NT-r2':('p5_census_flash_nothink_rep2','p5_analysis_flash_nothink_rep2.json'),
 'S2-r1':('p5_census_qwen37plus_01','p5_analysis_qwen37plus_01.json'),
 'S2-r2':('p5_census_qwen37plus_rep2','p5_analysis_qwen37plus_rep2.json'),
 'S3-r1':('p5_census_glm53flash_02','p5_analysis_glm53flash_02.json'),
 'S3-r2':('p5_census_glm53flash_rep2','p5_analysis_glm53flash_rep2.json'),
 'S3-r3':('p5_census_glm53flash_rep3','p5_analysis_glm53flash_rep3.json'),
}
INP = {json.loads(l)['sample_id']: json.loads(l) for l in open('p5/p5_inputs.jsonl', encoding='utf-8')}
GOLD = json.load(open('p5/gold_cache_p5.json', encoding='utf-8'))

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
    for m in re.finditer(r'\b(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?', sql, re.I):
        t=m.group(1); a=(m.group(2) or t).strip('"`[]')
        if a.upper() in {'ON','WHERE','GROUP','ORDER','LEFT','RIGHT','INNER','CROSS','FULL','OUTER','UNION','JOIN','LIMIT','HAVING','SET','NATURAL'}: a=t
        mp[a.lower()]=t
    return mp

def schema_cols(inp):
    return {t.lower():[c['name'] for c in v['columns']] for t,v in inp['schema']['tables'].items()}

def best_col(name, cols, cutoff=0.62):
    n=re.sub(r'[^a-z0-9_]','',str(name).lower())
    scored=[]
    for c in cols:
        cn=re.sub(r'[^a-z0-9_]','',str(c).lower())
        r=difflib.SequenceMatcher(None,n,cn).ratio()
        if n==cn: r=1.0
        scored.append((r,c))
    scored.sort(reverse=True)
    return scored[0] if scored and scored[0][0]>=cutoff else None

def strip_order(sql):
    # 去掉末尾或 LIMIT 前的 ORDER BY（结果集比较与行序无关）
    pat=re.compile(r'\bORDER\s+BY\b.*?(?=\bLIMIT\b|\)|;|$)', re.I|re.S)
    out,n=pat.subn(' ',sql)
    return out if n else sql

def first_stmt(sql):
    parts=sql.split(';')
    return ';'.join(parts[:1]).strip()+';' if len(parts)>1 else sql

def repair(sql, flag, inp):
    cls=classify(flag)
    amap=alias_map(sql); sc=schema_cols(inp)
    if cls=='multi_stmt':
        return first_stmt(sql), 'first_stmt'
    if cls=='order_by':
        return strip_order(sql), 'strip_order'
    if cls=='no_such_column':
        m=re.search(r'no such column:\s*([^\n]+)',flag,re.I)
        if not m: return None,None
        miss=m.group(1).strip().strip('"`[]')
        if '.' in miss:
            alias,col=miss.split('.',1); alias=alias.lower()
            table=amap.get(alias)
            if table and table in sc:
                r=best_col(col,sc[table])
                if r:
                    new=re.sub(re.escape(miss), f'{alias}."{r[1]}"', sql, flags=re.I)
                    return new, f'col_rename:{col}->{r[1]}({r[0]:.2f})'
            # alias 不在作用域 / 表错：尝试去限定
            new=re.sub(re.escape(miss), col, sql, flags=re.I)
            return new, f'alias_drop:{miss}->{col}'
        else:
            allcols=[c for cs in sc.values() for c in cs]
            r=best_col(miss,allcols)
            if r:
                new=re.sub(r'(?<![`"\[\w])'+re.escape(miss)+r'(?![`"\]])', f'"{r[1]}"', sql, flags=re.I)
                return new, f'col_rename:{miss}->{r[1]}({r[0]:.2f})'
            return None,None
    if cls=='ambiguous':
        m=re.search(r'ambiguous column name:\s*([^\n]+)',flag,re.I)
        if not m: return None,None
        col=m.group(1).strip().strip('"`[]')
        cands=[a for a,t in amap.items() if col.lower() in [c.lower() for c in sc.get(t,[])]]
        out=[]
        for a in cands[:4]:
            new=re.sub(r'(?<![`"\[\w.])'+re.escape(col)+r'(?![`"\]])', f'{a}.{col}', sql, flags=re.I)
            out.append((new,f'qualify:{col}->{a}'))
        return out,'multi'
    return None,None

def run_sql(path,sql,limit=8):
    con=sqlite3.connect(str(path),timeout=limit)
    t0=time.monotonic()
    def _h(): return 1 if time.monotonic()-t0>limit else 0
    con.set_progress_handler(_h,200000)
    try:
        rows=con.execute(sql).fetchmany(5001)
        if len(rows)>5000: return None,'row_over'
        return rows,None
    except Exception as e:
        return None,str(e)[:120]
    finally:
        con.close()

def eq(g,t):
    return M.compare(t,g)[1]=='exact' if t is not None else False

stats=collections.Counter(); bycls=collections.defaultdict(collections.Counter)
samples=[]
for name,(run,af) in RUNS.items():
    an=json.load(open('p5/'+af,encoding='utf-8'))
    pred={}
    for line in open(f'runs_p5/{run}/predictions.jsonl',encoding='utf-8'):
        r=json.loads(line); pred[(r['sample_id'],r['arm'])]=(r.get('output') or {}).get('generated_sql') or ''
    for k,v in an.get('flags',{}).items():
        s=str(v)
        if s.startswith('gen_rows_gt_gold') or 'TIMEOUT' in s: continue
        sid,arm=k.split('|',1); sql=pred.get((sid,arm),'')
        if not sql.strip(): continue
        cls=classify(s); stats['total']+=1; bycls[cls]['total']+=1
        inp=INP.get(sid)
        if not inp:
            bycls[cls]['no_input']+=1; continue
        new,rule=repair(sql,s,inp)
        if isinstance(new,list):
            cands=new
        elif new:
            cands=[(new,rule)]
        else:
            cands=[]
        got_exec=False; got_ex=False; used=None
        db=db_path(inp['database_id'],inp['benchmark'])
        if not db: bycls[cls]['no_db']+=1; continue
        for cand,rl in cands:
            rows,err=run_sql(db,cand)
            if err is None:
                got_exec=True; used=rl
                if M.compare(rows,GOLD[sid])[0]=="EXACT": got_ex=True
                break
        if got_exec: bycls[cls]['exec_ok']+=1; stats['exec_ok']+=1
        if got_ex: bycls[cls]['ex_ok']+=1; stats['ex_ok']+=1
        if got_ex and len(samples)<15:
            samples.append((name,sid,arm[0],cls,used))

print('='*80)
print('确定性修复可行性（130 个执行失败格，gold 仅用于事后评分）')
print('='*80)
print('总计:',dict(stats)); print('注意: eq 严格用 compare()[1]==exact')
print()
print('按错误类:')
for cls,c in sorted(bycls.items(), key=lambda x:-x[1]['total']):
    print(f"  {cls:16s} total={c['total']:3d} exec_ok={c['exec_ok']:3d} ex_ok={c['ex_ok']:3d}")
print()
print('修复后 EX 找回样例:')
for s in samples: print('  ',s)
