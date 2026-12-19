# -*- coding: utf-8 -*-
"""第十轮：矩阵 L4.5/L6.3/L7.3/L7.4 四格冻结数据探查（只读，不改任何冻结产物）。"""
import json, os, collections, statistics, re

ROOT = '.'
CFG = {
    'S1':  ('p5_census_flash_01',        '_cells_s1_run1.json'),
    'NT':  ('p5_census_flash_nothink_01','_cells_nothink1_v2.json'),
    'S2':  ('p5_census_qwen37plus_01',   '_cells_qwen_run1.json'),
    'S3':  ('p5_census_glm53flash_02',   '_cells_glm_run1.json'),
}
A = 'A_full_constraint'
INP = {json.loads(l)['sample_id']: json.loads(l) for l in open('p5/p5_inputs.jsonl', encoding='utf-8')}
BENCH = {s: (r.get('benchmark') or (r.get('meta') or {}).get('benchmark')) for s, r in INP.items()}

def cells(name):
    return {(c['sid'], c['arm']): c for c in json.load(open('p5/' + CFG[name][1], encoding='utf-8'))}

C = {n: cells(n) for n in CFG}

# ---------- L4.5 benchmark 分层 ----------
print('=' * 88)
print('L4.5 | benchmark 来源分层：各配置 A 臂的 U / EX / U→EX 条件正确率')
print('=' * 88)
benches = ['bird_cleaned', 'bird_mini_dev', 'spider1']
print(f"{'bench':16s} {'n':>4s} | " + ' '.join(f'{n:>14s}' for n in CFG))
for b in benches:
    sids = [s for s in INP if BENCH[s] == b]
    row = f'{b:16s} {len(sids):4d} | '
    for n in CFG:
        u = sum(int(C[n][(s, A)]['u']) for s in sids)
        y = sum(int(C[n][(s, A)]['y']) for s in sids)
        row += f'U{u:3d} EX{y:3d} cond{100*y/u if u else 0:5.1f}% '
    print(row)
# 每bench的可解析率(U/180内该bench)
print('\n可解析率 U/n：')
for b in benches:
    sids = [s for s in INP if BENCH[s] == b]
    print(f'  {b:16s} ' + ' '.join(f'{n}={sum(int(C[n][(s,A)]["u"]) for s in sids):3d}/{len(sids)}' for n in CFG))

# ---------- L6.3 reasoning_tokens ----------
print()
print('=' * 88)
print('L6.3 | reasoning_tokens（raw 实测）与 U / EX 的关系')
print('=' * 88)
def load_reason(run):
    # 每 (sid,arm) 的最终尝试 reasoning_tokens 合计
    d = {}
    rp = f'runs_p5/{run}/raw'
    for f in os.listdir(rp):
        if not f.endswith('.json'):
            continue
        obj = json.load(open(os.path.join(rp, f), encoding='utf-8'))
        arm, sid = f[:-5].split('__', 1)
        rts = [a.get('reasoning_tokens') or 0 for a in (obj.get('attempt_responses') or [])]
        d[(sid, arm)] = (sum(rts), len(rts))
    return d

for n in ['S1', 'NT', 'S2', 'S3']:
    run = CFG[n][0]
    rt = load_reason(run)
    pos, neg, posy, negy = [], [], [], []
    for (sid, arm), (v, k) in rt.items():
        if arm != A:
            continue
        c = C[n][(sid, arm)]
        (pos if c['u'] else neg).append(v)
        if c['y']:
            posy.append(v)
    tot = [v for (sid, arm), (v, k) in rt.items() if arm == A]
    nonzero = sum(1 for v in tot if v > 0)
    print(f'{n:4s} 有推理token的格 {nonzero:3d}/540  中位(全)={int(statistics.median(tot)) if tot else 0:6d} '
          f'U=1中位={int(statistics.median(pos)) if pos else 0:6d}(n={len(pos)}) '
          f'U=0中位={int(statistics.median(neg)) if neg else 0:6d}(n={len(neg)})')

# ---------- L7.3 SQL 词法方言风格 ----------
print()
print('=' * 88)
print('L7.3 | SQL 引号风格跨配置分布，及与执行失败(flag执行错)的关系')
print('=' * 88)
def load_sql(run):
    d = {}
    for line in open(f'runs_p5/{run}/predictions.jsonl', encoding='utf-8'):
        r = json.loads(line)
        o = r.get('output') or {}
        d[(r['sample_id'], r['arm'])] = o.get('generated_sql') or ''
    return d

def style(sql):
    tags = set()
    if '`' in sql: tags.add('backtick')
    if re.search(r'(?<![`\w"])["][^"]*["]', sql): tags.add('dquote')
    if '[' in sql and ']' in sql: tags.add('bracket')
    if re.search(r'\b[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_]', sql): tags.add('qualified')
    return tags

for n in CFG:
    run = CFG[n][0]
    sq = load_sql(run)
    cnt = collections.Counter()
    fail = collections.Counter(); tot = collections.Counter()
    for (sid, arm), s in sq.items():
        if arm != A or not s.strip():
            continue
        tg = style(s)
        for t in tg:
            tot[t] += 1
        c = C[n][(sid, arm)]
        isfail = bool(c.get('flag')) and 'TIMEOUT' not in str(c['flag']) and not str(c['flag']).startswith('gen_rows')
        if isfail:
            for t in tg:
                fail[t] += 1
        cnt['|'.join(sorted(tg)) or 'plain'] += 1
    print(f'{n:4s} 风格组合: {dict(cnt.most_common(6))}')
    print(f'     执行失败率 by 风格: ' + ' '.join(f'{t}={fail[t]}/{tot[t]}({100*fail[t]/tot[t] if tot[t] else 0:.1f}%)' for t in ['backtick','dquote','bracket','qualified']))

# ---------- L7.4 JSON 输出结构合规性 ----------
print()
print('=' * 88)
print('L7.4 | output JSON 结构字段缺失/漂移（跨配置）')
print('=' * 88)
CORE = ['generated_sql', 'decision', 'requirements', 'evidence_units', 'coverage',
        'composition_plan', 'semantic_constraints', 'compatibility_decisions', 'conflicts']
for n in CFG:
    run = CFG[n][0]
    miss = collections.Counter()
    nrows = 0
    for line in open(f'runs_p5/{run}/predictions.jsonl', encoding='utf-8'):
        r = json.loads(line)
        o = r.get('output') or {}
        if r.get('p2_category') == 'parse_failed' or not o:
            miss['__no_output__'] += 1
            continue
        nrows += 1
        for f in CORE:
            if f not in o:
                miss[f] += 1
    print(f'{n:4s} 有output {nrows}/540  缺失字段: {dict(miss)}')
