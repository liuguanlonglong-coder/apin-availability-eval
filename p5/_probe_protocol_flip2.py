# -*- coding: utf-8 -*-
"""协议选择 × 判决复现性（口径修正版）
- perm6/retry=on 一律用冻结 cells 的 y（权威口径）
- 其余组合：对冻结 flag 为 TIMEOUT 的格强制 y=0；否则用 exec rows 重算
一次预计算所有 y，避免重复枚举。
"""
import json, os, collections, itertools

RUNS=[('S1-r1','p5_census_flash_01'),('S1-r2','p5_census_flash_rep2'),('S1-r3','p5_census_flash_rep3'),
('NT-r1','p5_census_flash_nothink_01'),('NT-r2','p5_census_flash_nothink_rep2'),
('S2-r1','p5_census_qwen37plus_01'),('S2-r2','p5_census_qwen37plus_rep2'),
('S3-r1','p5_census_glm53flash_02'),('S3-r2','p5_census_glm53flash_rep2'),('S3-r3','p5_census_glm53flash_rep3')]
CELLS={'S1-r1':'_cells_s1_run1.json','S1-r2':'_cells_rep2.json','S1-r3':'_cells_rep3.json',
'NT-r1':'_cells_nothink1_v2.json','NT-r2':'_cells_nothink2_v2.json',
'S2-r1':'_cells_qwen_run1.json','S2-r2':'_cells_qwen_run2.json',
'S3-r1':'_cells_glm_run1.json','S3-r2':'_cells_glm_run2.json','S3-r3':'_cells_glm_run3.json'}
GOLD=json.load(open('p5/gold_cache_p5.json',encoding='utf-8'))
def norm(v,d=4):
    if v is None: return ('NULL',)
    if isinstance(v,float): return ('F',round(v,d))
    if isinstance(v,int): return ('F',round(float(v),d))
    return ('S',str(v))
def canon(rows,d=4): return sorted([tuple(norm(c,d) for c in r) for r in rows],key=repr)
def ymode(rows,gold,mode):
    if rows is None or gold is None: return 0
    if mode=='exact': return 1 if rows==gold else 0
    d=2 if mode=='2dp' else 4
    a,b=canon(rows,d),canon(gold,d)
    if a==b: return 1
    if mode=='unordered': return 0
    w=len(rows[0]) if rows else 0
    if 0<w<=6:
        for p in itertools.permutations(range(w)):
            if p==tuple(range(w)): continue
            if sorted([tuple(norm(r[i],d) for i in p) for r in rows],key=repr)==b: return 1
    return 0
def verdict(lo,hi): return '+' if lo>0 else ('-' if hi<0 else '0')
def bounds(states):
    C=D=E=Z=0; sa=sb=0
    for ua,ya,ub,yb in states:
        if ua and ub: C+=1
        elif ua: D+=1
        elif ub: E+=1
        else: Z+=1
        if ua: sa+=ya
        if ub: sb+=yb
    d=sa-sb; return d-(D+Z),d+(E+Z)

# 预计算每格 y(mode)
Y={}
U0={}
UF={}
for name,run in RUNS:
    ex={}
    for f in os.listdir(f'runs_p5/{run}/exec'):
        d=json.load(open(f'runs_p5/{run}/exec/'+f,encoding='utf-8'))
        arm,sid=f[:-5].split('__',1); ex[(sid,arm)]=d
    cells=json.load(open('p5/'+CELLS[name],encoding='utf-8'))
    for c in cells:
        k=(c['sid'],c['arm']) if False else (c['sid'],c['arm'])
    # correct below
    break
