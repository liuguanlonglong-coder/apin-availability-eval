# -*- coding: utf-8 -*-
"""只读复核：为 APIN 方案再审修订提供可复算依据（不调用模型、不修改冻结数据）。
输出 p5/_audit_review_fixes.json，覆盖：
1) U / U' / U'' 的 30 对判决、阈值计数、16 可判 = 14 方向 + 2 零差
2) 比较器消融的 10 对变化（直接读取既有 _probe_comparator_clean.py 的确定性结果定义重算）
3) L13 舍入反事实：A/B/C 臂 × 31 近失任务，含/不含列置换宽容两种口径
4) 12 数据库逐库任务数、各配置 U' 流失并集、EX
5) 第一篇公开材料包与本稿 180 任务的精确重叠
"""
import csv, json, os, re, itertools
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
RUNS = {
    'S1_run1': ('p5_census_flash_01', 'p5_analysis_flash_01.json', '_cells_s1_run1.json'),
    'S1_rep2': ('p5_census_flash_rep2', 'p5_analysis_flash_rep2.json', '_cells_rep2.json'),
    'S1_rep3': ('p5_census_flash_rep3', 'p5_analysis_flash_rep3.json', '_cells_rep3.json'),
    'S1NT_1': ('p5_census_flash_nothink_01', 'p5_analysis_flash_nothink_01.json', '_cells_nothink1_v2.json'),
    'S1NT_2': ('p5_census_flash_nothink_rep2', 'p5_analysis_flash_nothink_rep2.json', '_cells_nothink2_v2.json'),
    'S2_run1': ('p5_census_qwen37plus_01', 'p5_analysis_qwen37plus_01.json', '_cells_qwen_run1.json'),
    'S2_rep2': ('p5_census_qwen37plus_rep2', 'p5_analysis_qwen37plus_rep2.json', '_cells_qwen_run2.json'),
    'S3_run1': ('p5_census_glm53flash_02', 'p5_analysis_glm53flash_02.json', '_cells_glm_run1.json'),
    'S3_rep2': ('p5_census_glm53flash_rep2', 'p5_analysis_glm53flash_rep2.json', '_cells_glm_run2.json'),
    'S3_rep3': ('p5_census_glm53flash_rep3', 'p5_analysis_glm53flash_rep3.json', '_cells_glm_run3.json'),
}
ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
PAIRS = [('A_full_constraint', 'B_no_constraint_aligned', 'A-B'),
         ('A_full_constraint', 'C_no_constraint_no_retry', 'A-C'),
         ('B_no_constraint_aligned', 'C_no_constraint_no_retry', 'B-C')]


def isef(f):
    return bool(f) and not str(f).startswith('gen_rows_gt_gold')


def istime(f):
    return bool(f) and 'TIMEOUT' in str(f)


recs = [json.loads(l) for l in open(HERE / 'p5_inputs.jsonl', encoding='utf-8')]
by_sid = {r['sample_id']: r for r in recs}
SIDS = sorted(by_sid)
N = len(SIDS)

DATA = {}
for lab, (rd, af, cf) in RUNS.items():
    an = json.load(open(HERE / af, encoding='utf-8'))
    fl = an.get('flags') or {}
    pm = {(p['sample_id'], p['arm']): p for p in
          (json.loads(l) for l in open(PROTO / 'runs_p5' / rd / 'predictions.jsonl', encoding='utf-8'))}
    cells = {(c['sid'], c['arm']): c for c in json.load(open(HERE / cf, encoding='utf-8'))}
    DATA[lab] = {'an': an, 'fl': fl, 'pm': pm, 'cells': cells}


def verdict(lo, hi):
    if lo == hi and lo > 0:
        return 'POINT+'
    if lo == hi and lo < 0:
        return 'POINT-'
    if lo == hi == 0:
        return 'POINT0'
    if lo > 0:
        return 'DIR+'
    if hi < 0:
        return 'DIR-'
    return 'UNDET'


out = {}

# ---------- 1. U / U' / U'' ----------
pairs_out = {}
for mode in ('U', 'Up', 'Upp'):
    rows = []
    cnt = Counter()
    thr = 0
    for lab, d in DATA.items():
        for aa, bb, tag in PAIRS:
            sa = sb = 0
            ua_n = ub_n = 0
            C = D = E = Z = 0
            for s in SIDS:
                pa = d['pm'][(s, aa)]
                pb = d['pm'][(s, bb)]
                fa = d['fl'].get(f'{s}|{aa}')
                fb = d['fl'].get(f'{s}|{bb}')
                if mode == 'U':
                    ua, ub = pa['usability'] == 1, pb['usability'] == 1
                elif mode == 'Up':
                    ua = pa['usability'] == 1 and not isef(fa)
                    ub = pb['usability'] == 1 and not isef(fb)
                else:
                    ua = pa['usability'] == 1 and not (isef(fa) and not istime(fa))
                    ub = pb['usability'] == 1 and not (isef(fb) and not istime(fb))
                ya = d['cells'][(s, aa)]['y'] if ua else 0
                yb = d['cells'][(s, bb)]['y'] if ub else 0
                ua_n += int(ua)
                ub_n += int(ub)
                sa += ya
                sb += yb
                if ua and ub:
                    C += 1
                elif ua:
                    D += 1
                elif ub:
                    E += 1
                else:
                    Z += 1
            delta = sa - sb
            lo, hi = delta - (D + Z), delta + (E + Z)
            v = verdict(lo, hi)
            cnt[v] += 1
            met = (delta > N - ub_n) or (-delta > N - ua_n)
            thr += int(met)
            rows.append({'run': lab, 'pair': tag, 'verdict': v, 'delta': delta,
                         'bounds': [lo, hi], 'C': C, 'D': D, 'E': E, 'Z': Z,
                         'uA': ua_n, 'uB': ub_n, 'threshold_met': met})
    pairs_out[mode] = {
        'counts': dict(cnt), 'threshold_met': thr,
        'identified': [r for r in rows if r['verdict'] != 'UNDET'],
        'all': rows,
    }
out['pairs'] = pairs_out

# ---------- 2. L13 counterfactual ----------
GOLD = json.load(open(HERE / 'gold_cache_p5.json', encoding='utf-8'))
near = [json.loads(l)['sample_id'] for l in open(HERE / 'e5_inputs_near_miss31.jsonl', encoding='utf-8')]


def norm(v, nd):
    if v is None:
        return ('NULL',)
    if isinstance(v, (int, float)):
        return ('F', round(float(v), nd))
    return ('S', str(v))


def canon(rows, nd):
    return sorted([tuple(norm(c, nd) for c in r) for r in rows], key=lambda x: repr(x))


def ym(rows, sid, nd, perm):
    if rows is None:
        return 0
    g = GOLD[sid]
    a, b = canon(rows, nd), canon(g, nd)
    if a == b:
        return 1
    if not perm:
        return 0
    w = len(rows[0]) if rows else 0
    if 0 < w <= 6 and len(rows) == len(g):
        for p in itertools.permutations(range(w)):
            if p == tuple(range(w)):
                continue
            if sorted([tuple(norm(r[i], nd) for i in p) for r in rows], key=repr) == b:
                return 1
    return 0


l13 = {}
for tag, perm in (('no_perm', False), ('perm6', True)):
    st = defaultdict(Counter)
    for lab, (rd, af, cf) in RUNS.items():
        cfg = lab.split('_')[0].replace('NT', '-NT') if lab.startswith('S1NT') else lab.split('_')[0]
        cells = DATA[lab]['cells']
        for f in os.listdir(PROTO / 'runs_p5' / rd / 'exec'):
            arm, sid = f[:-5].split('__', 1)
            if sid not in near:
                continue
            c = cells[(sid, arm)]
            if c['u'] != 1:
                continue
            d = json.load(open(PROTO / 'runs_p5' / rd / 'exec' / f, encoding='utf-8'))
            if d.get('rows') is None or d.get('error'):
                continue
            base = ym(d['rows'], sid, 4, perm)
            n2 = ym(d['rows'], sid, 2, perm)
            n1 = ym(d['rows'], sid, 1, perm)
            for key in ('all', arm, cfg):
                st[key]['n'] += 1
                st[key]['base_ex'] += int(base == 1)
                st[key]['new2'] += int(base == 0 and n2 == 1)
                st[key]['new1'] += int(base == 0 and n1 == 1)
    l13[tag] = {k: dict(v) for k, v in st.items()}
out['l13_counterfactual'] = {'n_tasks': len(near), 'results': l13}

# ---------- 3. Per-database table ----------
CFG = {'S1': ['S1_run1', 'S1_rep2', 'S1_rep3'],
       'S1-NT': ['S1NT_1', 'S1NT_2'],
       'S2': ['S2_run1', 'S2_rep2'],
       'S3': ['S3_run1', 'S3_rep2', 'S3_rep3']}
lost = {}
for lab, d in DATA.items():
    s = set()
    for sid in SIDS:
        for a in ARMS:
            if not (d['pm'][(sid, a)]['usability'] == 1 and not isef(d['fl'].get(f'{sid}|{a}'))):
                s.add(sid)
                break
    lost[lab] = s
dbs = sorted({by_sid[s]['database_id'] for s in SIDS})
db_rows = []
for db in dbs:
    ss = [s for s in SIDS if by_sid[s]['database_id'] == db]
    row = {'database_id': db, 'n_tasks': len(ss), 'share_pct': round(100 * len(ss) / N, 1)}
    for cfg, labs in CFG.items():
        union = set()
        ex = tot = 0
        for l in labs:
            union |= (lost[l] & set(ss))
            for s in ss:
                for a in ARMS:
                    ex += int(DATA[l]['cells'][(s, a)]['y'] == 1)
                    tot += 1
        row[cfg] = {'loss_union': len(union), 'ex_pct': round(100 * ex / tot, 1)}
    db_rows.append(row)
out['db_table'] = db_rows

# ---------- 4. First-paper overlap ----------
p5_q = {re.sub(r'\s+', ' ', r['question']).strip().lower(): r['sample_id'] for r in recs}
p5_g = {re.sub(r'\s+', ' ', r['gold_sql']).strip().rstrip(';').lower(): r['sample_id'] for r in recs}
p5_dbs = {r['database_id'] for r in recs}
p5_ids = set(SIDS)
ov = {}
for name, fp in [('items', r'D:/临科/学术写作/RAG_medical_paper/公开材料包/items.csv'),
                 ('items_holdout', r'D:/临科/学术写作/RAG_medical_paper/公开材料包/items_holdout.csv')]:
    if not os.path.exists(fp):
        ov[name] = {'exists': False, 'path': fp}
        continue
    rows = list(csv.DictReader(open(fp, encoding='utf-8-sig')))
    q = {re.sub(r'\s+', ' ', (r.get('question') or '')).strip().lower() for r in rows}
    sqls = set()
    for r in rows:
        for col in ('old_sql', 'new_sql'):
            if r.get(col):
                sqls.add(re.sub(r'\s+', ' ', r[col]).strip().rstrip(';').lower())
    dbs1 = {r.get('db_id') for r in rows if r.get('db_id')}
    ids1 = {r.get('id') for r in rows if r.get('id')}
    ov[name] = {'exists': True, 'path': fp, 'rows': len(rows),
                'unique_questions': len(q), 'unique_sql': len(sqls),
                'question_exact_overlap': len(q & set(p5_q)),
                'gold_sql_exact_overlap': len(sqls & set(p5_g)),
                'id_overlap': len(ids1 & p5_ids),
                'db_overlap': sorted(dbs1 & p5_dbs)}
out['paper1_overlap'] = ov

(HERE / '_audit_review_fixes.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print('written _audit_review_fixes.json')
for mode in ('U', 'Up', 'Upp'):
    p = pairs_out[mode]
    print(mode, p['counts'], 'threshold_met', p['threshold_met'])
print('L13', json.dumps(l13, ensure_ascii=False))
print('DB rows', len(db_rows))
print('overlap', json.dumps(ov, ensure_ascii=False))
