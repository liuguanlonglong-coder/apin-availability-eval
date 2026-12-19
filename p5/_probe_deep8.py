# -*- coding: utf-8 -*-
"""第八轮：五个全新维度，一次加载批量计算（只读）。"""
import json, os, collections, itertools

GOLD=json.load(open('p5/gold_cache_p5.json',encoding='utf-8'))
# 四配置各取第一次run的A臂（主对照臂）
CFG={
 'S1':('p5_census_flash_01','_cells_s1_run1.json'),
 'NT':('p5_census_flash_nothink_01','_cells_nothink1_v2.json'),
 'S2':('p5_census_qwen37plus_01','_cells_qwen_run1.json'),
 'S3':('p5_census_glm53flash_02','_cells_glm_run1.json'),
}
A='A_full_constraint'

# 一次加载全部：cells的u/y + exec rows
DATA={}
for name,(run,cf) in CFG.items():
    cells=json.load(open('p5/'+cf,encoding='utf-8'))
    by={(c['sid'],c['arm']):c for c in cells}
    ex={}
    for f in os.listdir(f'runs_p5/{run}/exec'):
        d=json.load(open(f'runs_p5/{run}/exec/'+f,encoding='utf-8'))
        arm,sid=f[:-5].split('__',1); ex[(sid,arm)]=d
    DATA[name]=(by,ex)

def norm(v):
    if v is None: return ('NULL',)
    if isinstance(v,float): return ('F',round(v,4))
    if isinstance(v,int): return ('F',round(float(v),4))
    return ('S',str(v))
def rows_key(rows): return collections.Counter(tuple(norm(c) for c in r) for r in rows)

print('='*100)
print('维度1 | 可用性状态跨配置转移（每任务在4配置的 U_A，180任务）')
print('='*100)
ustate={}
for name,(by,ex) in DATA.items():
    ustate[name]={sid:int(by[(sid,A)]['u']) for sid in GOLD}
sids=list(GOLD)
patterns=collections.Counter(tuple(ustate[n][s] for n in CFG) for s in sids)
print('四配置 U_A 模式分布（S1,NT,S2,S3）:')
for pat,cnt in sorted(patterns.items(),key=lambda x:-x[1]):
    print(f'  {pat}: {cnt} ({cnt/180*100:.1f}%)')
n_allgood=sum(1 for s in sids if all(ustate[n][s] for n in CFG))
n_allbad=sum(1 for s in sids if not any(ustate[n][s] for n in CFG))
n_confspec=sum(1 for s in sids if any(ustate[n][s] for n in CFG) and not all(ustate[n][s] for n in CFG))
print(f'全配置可用 {n_allgood}; 全配置不可用 {n_allbad}; 配置特定（部分可用）{n_confspec}')
# NT 是唯一导致不可用的配置？
nt_only=sum(1 for s in sids if not ustate['NT'][s] and all(ustate[n][s] for n in ['S1','S2','S3']))
print(f'仅 NT 不可用而其他三者可用: {nt_only}')

print()
print('='*100)
print('维度2 | 非二元结果指标：行集合 F1 / 单元格多重集 F1（可解析且执行成功格）')
print('='*100)
def partial(grows,gold_rows):
    gk,rk=rows_key(grows),rows_key(gold_rows)
    inter=sum((gk & rk).values())
    prec=inter/sum(gk.values()) if gk else 0
    rec=inter/sum(rk.values()) if rk else 0
    f1=2*prec*rec/(prec+rec) if prec+rec else 0
    return prec,rec,f1
for name,(by,ex) in DATA.items():
    ps=[]; ys=[]
    for sid in sids:
        c=by[(sid,A)]; d=ex.get((sid,A))
        if int(c['u'])!=1 or not d or d.get('rows') is None or d.get('error'): continue
        if 'TIMEOUT' in str(c.get('flag')): continue
        prec,rec,f1=partial(d['rows'],GOLD[sid])
        ps.append(f1); ys.append(int(c['y']))
    import statistics as st
    exact=sum(ys)
    print(f'{name:4s} 可解析执行成功 {len(ps):3d} 格: 二元EX {exact:3d}/{len(ps)}={exact/len(ps)*100:5.1f}%  部分F1均值 {st.mean(ps):.3f}  中位 {st.median(ps):.3f}  F1=1的格 {sum(1 for p in ps if p>=0.9999)}')
print('（部分F1>0 但二元EX=0 的格即"部分正确"，是二元指标掩盖的信息）')

print()
print('='*100)
print('维度3 | 正确性集合覆盖与 oracle 上界')
print('='*100)
correct={}
for name,(by,ex) in DATA.items():
    correct[name]={sid:int(by[(sid,A)]['y']) for sid in sids}
cov=collections.Counter(sum(correct[n][s] for n in CFG) for s in sids)
print('每任务被几个配置答对(0-4)的分布:',dict(sorted(cov.items())))
for k in range(5):
    print(f'  恰好{k}个配置答对: {cov[k]:3d} ({cov[k]/180*100:4.1f}%)')
allwrong=[s for s in sids if not any(correct[n][s] for n in CFG)]
anyright=[s for s in sids if any(correct[n][s] for n in CFG)]
print(f'oracle上界(任一配置答对): {len(anyright)}/180={len(anyright)/180*100:.1f}%')
print(f'全配置都答对: {cov[4]}/180={cov[4]/180*100:.1f}%')
print(f'四配置全错: {len(allwrong)}/180={len(allwrong)/180*100:.1f}%')
# 两两Jaccard
names=list(CFG)
for i in range(len(names)):
    for j in range(i+1,len(names)):
        a,b=names[i],names[j]
        Aset={s for s in sids if correct[a][s]}; Bset={s for s in sids if correct[b][s]}
        inter=len(Aset&Bset); union=len(Aset|Bset)
        print(f'  {a}-{b}: |A|={len(Aset)} |B|={len(Bset)} 交={inter} Jaccard={inter/union if union else 0:.3f}')

print()
print('='*100)
print('维度4 | Gold结果集行数分层 × 各配置EX / 可用性')
print('='*100)
bins=[(1,1),(2,3),(4,10),(11,30),(31,10**9)]
labels=['1行','2-3行','4-10行','11-30行','>30行']
for (lo,hi),lab in zip(bins,labels):
    grp=[s for s in sids if lo<=len(GOLD[s])<=hi]
    if not grp: continue
    parts=[f'{n}={sum(correct[n][s] for s in grp)/len(grp)*100:4.1f}%' for n in CFG]
    avail=[f'{n}={sum(ustate[n][s] for s in grp)/len(grp)*100:4.1f}%' for n in CFG]
    print(f'{lab:6s} n={len(grp):3d}: EX ' + ' '.join(parts) + ' | U ' + ' '.join(avail))

print()
print('='*100)
print('维度5 | 部分正确(F1>0但EX=0)的格数与分布——二元指标的盲区')
print('='*100)
for name,(by,ex) in DATA.items():
    partial_cells=[]
    for sid in sids:
        c=by[(sid,A)]; d=ex.get((sid,A))
        if int(c['u'])!=1 or not d or d.get('rows') is None or d.get('error'): continue
        if 'TIMEOUT' in str(c.get('flag')): continue
        prec,rec,f1=partial(d['rows'],GOLD[sid])
        if f1>0.0001 and f1<0.9999: partial_cells.append((sid,round(f1,3)))
    print(f'{name:4s}: 部分正确格 {len(partial_cells)}; 样例 {partial_cells[:6]}')
