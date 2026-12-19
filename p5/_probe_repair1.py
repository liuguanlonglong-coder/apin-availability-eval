"""可行性探查：执行失败 SQL 是否可被确定性规则修复（零模型调用）。
只读：不改任何冻结文件。输出错误分类与可修复性上界。
"""
import json, glob, os, re, sys, collections
sys.path.insert(0, '.')
from build_inputs import db_path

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

def load_pred(run):
    d = {}
    for line in open(f'runs_p5/{run}/predictions.jsonl', encoding='utf-8'):
        r = json.loads(line)
        o = r.get('output') or {}
        d[(r['sample_id'], r['arm'])] = o.get('generated_sql') or ''
    return d

def classify(flag):
    s = str(flag)
    if 'no such column' in s.lower(): return 'no_such_column'
    if 'ORDER BY term' in s: return 'order_by_term'
    if 'only execute one statement' in s: return 'multi_statement'
    if 'ambiguous column name' in s: return 'ambiguous'
    if 'syntax error' in s: return 'syntax'
    if 'misuse of' in s or 'window function' in s: return 'window'
    if 'SELECTs to the left and right' in s: return 'setop_mismatch'
    if 'no such table' in s.lower(): return 'no_such_table'
    return 'other'

all_cells = []
for name,(run,af) in RUNS.items():
    an = json.load(open('p5/'+af, encoding='utf-8'))
    pred = load_pred(run)
    for k,v in an.get('flags',{}).items():
        s = str(v)
        if s.startswith('gen_rows_gt_gold') or 'TIMEOUT' in s:
            continue
        sid, arm = k.split('|',1)
        sql = pred.get((sid,arm),'')
        all_cells.append(dict(run=name, sid=sid, arm=arm, flag=s[:200], sql=sql,
                              inp=INP.get(sid), cls=classify(s)))

print('总执行失败格(排除超时/行溢出):', len(all_cells))
print('分类:', dict(collections.Counter(c['cls'] for c in all_cells)))
print()
for cls in ['no_such_column','order_by_term','multi_statement','ambiguous','syntax','window','setop_mismatch','no_such_table','other']:
    sub=[c for c in all_cells if c['cls']==cls]
    if not sub: continue
    print('='*70); print(cls, len(sub))
    for c in sub[:6]:
        m=re.search(r'no such column: ([^\n]+)', c['flag'])
        miss=m.group(1).strip() if m else c['flag'][:70]
        print(f"  {c['run']:6s} {c['sid']}|{c['arm'][0]}  缺={miss[:40]:40s} sql_len={len(c['sql'])}")
print()
print('有非空SQL的比例:', sum(1 for c in all_cells if c['sql'].strip()), '/', len(all_cells))
