# -*- coding: utf-8 -*-
"""金标准审计（只读）：跨 10 run × 3 臂找"所有系统一致但与 gold 不同"的格，
作为 gold 潜在错误的候选集；并统计语义等价的正确 SQL 写法多样性。"""
import json, os, collections, sys
sys.path.insert(0,'p5')
from _probe_instrument import GOLD, compare, RUNS, load_cells

def canon_key(rows):
    return json.dumps(sorted([[str(c) for c in r] for r in rows], key=repr), ensure_ascii=False)

print('='*100)
print('G1 | 跨 10 run × 3 臂多数投票：所有出现过的可用输出都与 gold 不同的任务')
print('='*100)
# collect per (sid,arm,run) -> rows and y
vote = collections.defaultdict(list)
sqls = collections.defaultdict(set)
for name,run,af in RUNS:
    ex = load_cells(run)
    preds={}
    for line in open(f'runs_p5/{run}/predictions.jsonl',encoding='utf-8'):
        r=json.loads(line); preds[(r['sample_id'],r['arm'])]=r
    for (sid,arm), d in ex.items():
        if d.get('rows') is None or d.get('error'): continue
        if not preds[(sid,arm)]['usability']: continue
        k=canon_key(d['rows'])
        vote[sid].append((k, name, arm, compare(d['rows'],GOLD[sid],'perm6')))
        sqls[sid].add((preds[(sid,arm)]['output'] or {}).get('generated_sql','').strip())

all_wrong = []
for sid, vs in vote.items():
    if not vs: continue
    uniq = set(k for k,_,_,_ in vs)
    if len(uniq)<=2 and all(y==0 for _,_,_,y in vs):
        all_wrong.append((sid, len(vs), len(uniq), collections.Counter(k for k,_,_,_ in vs).most_common(1)[0][1]))
print('任务数(至少1次可用输出):', len(vote))
print('所有可用输出均≠gold 且输出种类≤2 的任务数:', len(all_wrong))
for sid,n,u,top in all_wrong[:30]:
    print(' ',sid,'可用输出次数',n,'不同结果数',u,'最多票数',top)

print()
print('='*100)
print('G2 | 正确 SQL 的文本多样性：同一任务存在多少种不同写法都被判 EXACT')
print('='*100)
dists=[]
for sid, ss in sqls.items():
    # count unique non-empty sql across all correct cells only
    corr=set()
    for name,run,af in RUNS:
        ex=load_cells(run)
        for (s,arm),d in ex.items():
            if s!=sid or d.get('rows') is None or d.get('error'): continue
            if compare(d['rows'],GOLD[sid],'perm6')==1:
                corr.add(d.get('_sql','') )  # placeholder: need SQL
    if corr: dists.append(len(corr))
print('(此节需要 SQL 与 cell 对齐，改用下方 G2b)')

print()
print('='*100)
print('G2b | 正确 SQL 文本唯一性（从 predictions 直接取，重算 EX 用 exec rows）')
print('='*100)
uniq_correct=[]
for sid in sorted(sqls):
    corr=set()
    for name,run,af in RUNS:
        ex=load_cells(run)
        preds={}
        for line in open(f'runs_p5/{run}/predictions.jsonl',encoding='utf-8'):
            r=json.loads(line); preds[(r['sample_id'],r['arm'])]=r
        for (s,arm),d in ex.items():
            if s!=sid or d.get('rows') is None or d.get('error'): continue
            if not preds[(s,arm)]['usability']: continue
            if compare(d['rows'],GOLD[sid],'perm6')==1:
                sql=(preds[(s,arm)]['output'] or {}).get('generated_sql','').strip()
                corr.add(' '.join(sql.split()).lower())
    if corr: uniq_correct.append((sid,len(corr)))
c=collections.Counter(n for _,n in uniq_correct)
print('有正确输出的任务数',len(uniq_correct))
print('每个任务正确SQL唯一写法数分布:',dict(sorted(c.items())))
print('平均',round(sum(n for _,n in uniq_correct)/len(uniq_correct),2))
