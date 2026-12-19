"""独立复核：随机抽取若干修复格，打印修复SQL、行数、gold、比较器结果。"""
import json,sys,re,sqlite3,difflib,time
sys.path.insert(0,'.'); sys.path.insert(0,'p5')
from build_inputs import db_path
import metrics_v2 as M
INP={json.loads(l)['sample_id']:json.loads(l) for l in open('p5/p5_inputs.jsonl',encoding='utf-8')}
GOLD=json.load(open('p5/gold_cache_p5.json',encoding='utf-8'))

def alias_map(sql):
    mp={}
    for m in re.finditer(r'\b(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?',sql,re.I):
        t=m.group(1); a=(m.group(2) or t).strip('"`[]')
        if a.upper() in {'ON','WHERE','GROUP','ORDER','LEFT','RIGHT','INNER','CROSS','FULL','OUTER','UNION','JOIN','LIMIT','HAVING','SET','NATURAL'}: a=t
        mp[a.lower()]=t
    return mp
def scols(inp): return {t.lower():[c['name'] for c in v['columns']] for t,v in inp['schema']['tables'].items()}
def best(name,cols,cut=0.62):
    n=re.sub(r'[^a-z0-9_]','',str(name).lower()); a=[]
    for c in cols:
        cn=re.sub(r'[^a-z0-9_]','',str(c).lower()); r=difflib.SequenceMatcher(None,n,cn).ratio()
        if n==cn: r=1.0
        a.append((r,c))
    a.sort(reverse=True); return a[0] if a and a[0][0]>=cut else None

def variants(sql,flag,inp):
    amap=alias_map(sql); sc=scols(inp)
    if 'only execute one statement' in flag:
        return [(sql.split(';')[0]+';','first_stmt')]
    if 'ORDER BY term' in flag:
        return [(re.compile(r'\bORDER\s+BY\b.*?(?=\bLIMIT\b|\)|;|$)',re.I|re.S).subn(' ',sql)[0],'strip_order')]
    m=re.search(r'no such column:\s*([^\n]+)',flag,re.I)
    if m:
        miss=m.group(1).strip().strip('"`[]')
        if '.' in miss:
            alias,col=miss.split('.',1); alias=alias.lower(); table=amap.get(alias)
            if table and table in sc:
                r=best(col,sc[table])
                if r: return [(re.sub(re.escape(miss),f'{alias}."{r[1]}"',sql,flags=re.I),f'rename {miss}->{r[1]}')]
            return [(re.sub(re.escape(miss),col,sql,flags=re.I),f'drop alias {miss}')]
        r=best(miss,[c for cs in sc.values() for c in cs])
        if r: return [(re.sub(r'(?<![`"\[\w])'+re.escape(miss)+r'(?![`"\]])',f'"{r[1]}"',sql,flags=re.I),f'rename {miss}->{r[1]}')]
    m=re.search(r'ambiguous column name:\s*([^\n]+)',flag,re.I)
    if m:
        col=m.group(1).strip().strip('"`[]')
        return [(re.sub(r'(?<![`"\[\w.])'+re.escape(col)+r'(?![`"\]])',f'{a}.{col}',sql,flags=re.I),f'qualify {col}->{a}') for a,t in amap.items() if col.lower() in [c.lower() for c in sc.get(t,[])]]
    return []

def execq(db,sql):
    con=sqlite3.connect(str(db),timeout=8); t0=time.monotonic()
    con.set_progress_handler(lambda:1 if time.monotonic()-t0>8 else 0,200000)
    try: return con.execute(sql).fetchmany(5001),None
    except Exception as e: return None,str(e)[:80]
    finally: con.close()

CASES=[('S3-r1','v2_01de19a7a903','A_full_constraint','p5_census_glm53flash_02','p5_analysis_glm53flash_02.json'),
       ('S2-r2','v2_74240848c632','B_no_constraint_aligned','p5_census_qwen37plus_rep2','p5_analysis_qwen37plus_rep2.json'),
       ('S3-r3','v2_74955d823618','B_no_constraint_aligned','p5_census_glm53flash_rep3','p5_analysis_glm53flash_rep3.json')]
for name,sid,arm,run,af in CASES:
    inp=INP[sid]; db=db_path(inp['database_id'],inp['benchmark'])
    flags=json.load(open('p5/'+af,encoding='utf-8'))['flags']; flag=[v for k,v in flags.items() if k==f'{sid}|{arm}'][0]
    preds=[json.loads(l) for l in open(f'runs_p5/{run}/predictions.jsonl',encoding='utf-8')]
    pred=[r for r in preds if r['sample_id']==sid and r['arm']==arm][0]; sql=pred['output']['generated_sql']
    print('='*70); print(name,sid,arm,'flag=',flag[:80])
    for cand,rule in variants(sql,flag,inp):
        rows,err=execq(db,cand)
        print(' rule:',rule,'| err=',err)
        if rows is not None:
            print(f'  rows={len(rows)} gold={len(GOLD[sid])} EXACT={M.compare(rows,GOLD[sid])}')
            print('  gold[:2]=',GOLD[sid][:2]); print('  got [:2]=',rows[:2])
