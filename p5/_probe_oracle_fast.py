# -*- coding: utf-8 -*-
"""金标准审计（高效版，一次加载）：跨 10 run × 3 臂找一致反对 gold 的任务；
并统计同一任务被判 EXACT 的不同 SQL 写法数。"""
import json, os, collections, itertools

RUNS=['p5_census_flash_01','p5_census_flash_rep2','p5_census_flash_rep3',
 'p5_census_flash_nothink_01','p5_census_flash_nothink_rep2',
 'p5_census_qwen37plus_01','p5_census_qwen37plus_rep2',
 'p5_census_glm53flash_02','p5_census_glm53flash_rep2','p5_census_glm53flash_rep3']
GOLD=json.load(open('p5/gold_cache_p5.json',encoding='utf-8'))

def norm(v):
    if v is None: return ('NULL',)
    if isinstance(v,float): return ('F',round(v,4))
    if isinstance(v,int): return ('F',round(float(v),4))
    return ('S',str(v))
def canon(rows): return sorted([tuple(norm(c) for c in r) for r in rows],key=repr)
def eq(g,t):
    a,b=canon(g),canon(t)
    if a==b: return True
    w=len(g[0]) if g else 0
    if 0<w<=6:
        for p in itertools.permutations(range(w)):
            if p==tuple(range(w)): continue
            if sorted([tuple(norm(r[i]) for i in p) for r in g],key=repr)==b: return True
    return False

# key: sid -> list of (result_key, y, sql_norm)
vote=collections.defaultdict(list)
n_cells=0
for run in RUNS:
    preds={}
    for line in open(f'runs_p5/{run}/predictions.jsonl',encoding='utf-8'):
        r=json.loads(line)
        if r.get('usability'):
            preds[(r['sample_id'],r['arm'])]=' '.join(((r.get('output') or {}).get('generated_sql') or '').split()).lower()
    exdir=f'runs_p5/{run}/exec'
    for f in os.listdir(exdir):
        if not f.endswith('.json'): continue
        d=json.load(open(os.path.join(exdir,f),encoding='utf-8'))
        arm,sid=f[:-5].split('__',1)
        if (sid,arm) not in preds: continue
        rows=d.get('rows'); err=d.get('error')
        if rows is None or err: continue
        n_cells+=1
        y=eq(rows,GOLD[sid])
        vote[sid].append((json.dumps(canon(rows),ensure_ascii=False),y,preds[(sid,arm)]))

print('可用且执行成功的格数:',n_cells,'任务数:',len(vote))
print()
print('='*90)
print('G1 | 所有可用输出均与 gold 不同（全票反对）的任务')
print('='*90)
allwrong=[]
for sid,vs in vote.items():
    keys={k for k,_,_ in vs}
    if not any(y for _,y,_ in vs): allwrong.append((sid,len(vs),len(keys)))
print('全票反对任务数:',len(allwrong))
for x in sorted(allwrong,key=lambda z:-z[1])[:30]: print(' ',x)

print()
print('='*90)
print('G2 | 多数票反对 gold 的任务（>50% 执行成功输出≠gold）')
print('='*90)
maj=[]
for sid,vs in vote.items():
    n=len(vs); w=sum(1 for _,y,_ in vs if not y)
    if w>n/2: maj.append((sid,n,w,round(w/n,3)))
print('多数票反对任务数:',len(maj))
for x in sorted(maj,key=lambda z:(-z[3],-z[1]))[:30]: print(' ',x)

print()
print('='*90)
print('G3 | 被判 EXACT 的 SQL 写法多样性')
print('='*90)
c=collections.Counter()
for sid,vs in vote.items():
    corr={sql for _,y,sql in vs if y}
    if corr: c[len(corr)]+=1
print('有至少一次 EXACT 的任务:',sum(c.values()))
print('每任务不同正确 SQL 写法数分布:',dict(sorted(c.items())))
print('平均写法数:',round(sum(k*v for k,v in c.items())/max(sum(c.values()),1),2))
