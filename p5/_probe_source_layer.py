# -*- coding: utf-8 -*-
"""第十一轮：实验核心机制层——约束层(S5/conflicts)价值检验 + retrieved_sources 黑盒打开。只读。"""
import json, os, collections

CFG = {
    'S1':  ('p5_census_flash_01',        '_cells_s1_run1.json'),
    'S2':  ('p5_census_qwen37plus_01',   '_cells_qwen_run1.json'),
    'S3':  ('p5_census_glm53flash_02',   '_cells_glm_run1.json'),
}
A='A_full_constraint'; B='B_no_constraint_aligned'
INP={json.loads(l)['sample_id']:json.loads(l) for l in open('p5/p5_inputs.jsonl',encoding='utf-8')}

def load_pred(run):
    d={}
    for line in open(f'runs_p5/{run}/predictions.jsonl',encoding='utf-8'):
        r=json.loads(line); o=r.get('output') or {}
        d[(r['sample_id'],r['arm'])]=o
    return d

def cells(cf):
    return {(c['sid'],c['arm']):c for c in json.load(open('p5/'+cf,encoding='utf-8'))}

# ===== 1. A臂 conflicts 与 decision / 正确性的关系 =====
print('='*90)
print('核心检验1 | A臂 S5 conflicts 是否导致弃答；这些弃答在B臂(无约束层)是否正确')
print('='*90)
for n,(run,cf) in CFG.items():
    pred=load_pred(run); C=cells(cf)
    a_with_conf=[]; a_undec=[]; rescued=0; conf_type=collections.Counter()
    for sid in INP:
        oa=pred.get((sid,A)); ob=pred.get((sid,B))
        if not oa: continue
        conf=oa.get('conflicts') or []
        dec=oa.get('decision')
        if conf:
            a_with_conf.append(sid)
            for c in conf:
                t=c.get('type') if isinstance(c,dict) else str(c)
                conf_type[str(t)[:20]]+=1
            if dec=='UNDECIDABLE': a_undec.append(sid)
            # B臂同任务是否正确
            if ob and C.get((sid,B)) and C[(sid,B)]['y']:
                rescued+=1
    print(f'{n:3s} A臂有conflicts的任务 {len(a_with_conf):3d}/180, 其中decision=UNDECIDABLE {len(a_undec):3d}')
    print(f'    这些有conflicts的任务里, B臂(无约束层)答对 {rescued}/{len(a_with_conf)} '
          f'({100*rescued/len(a_with_conf) if a_with_conf else 0:.1f}%)  ← 越高说明约束层越"过度保守"')
    print(f'    conflicts type分布: {dict(conf_type.most_common(8))}')

# ===== 2. A臂 decision=UNDECIDABLE 但B臂答对（约束层 false-abstain）=====
print()
print('='*90)
print('核心检验2 | A弃答(UNDECIDABLE/REJECT)但B答对 —— 约束层净流失 vs 净收益')
print('='*90)
for n,(run,cf) in CFG.items():
    pred=load_pred(run); C=cells(cf)
    a_abstain_b_right=[]; a_accept_b_wrong=[]; both_right=[]; both_wrong=[]
    for sid in INP:
        oa=pred.get((sid,A)); ob=pred.get((sid,B))
        if not oa or not ob: continue
        da=oa.get('decision'); ya=C.get((sid,A),{}).get('y',0); yb=C.get((sid,B),{}).get('y',0)
        abstAIN = da in ('UNDECIDABLE','REJECT')
        if abstAIN and yb: a_abstain_b_right.append(sid)
        if (not abstAIN) and ya and not yb: a_accept_b_wrong.append(sid)
        if ya and yb: both_right.append(sid)
        if not ya and not yb: both_wrong.append(sid)
    tot=len(a_abstain_b_right)+len(a_accept_b_wrong)+len(both_right)+len(both_wrong)
    print(f'{n:3s} A弃答但B对={len(a_abstain_b_right):3d} | A对但B错={len(a_accept_b_wrong):3d} '
          f'| 都对={len(both_right):3d} 都错={len(both_wrong):3d}')
    print(f'    约束层净效应(保住的 - 错杀的) = {len(a_accept_b_wrong)-len(a_abstain_b_right):+d}')

# ===== 3. retrieved_sources availability 黑盒 =====
print()
print('='*90)
print('核心检验3 | retrieved_sources: availability / 来源数 / 复用组件 与 U/EX')
print('='*90)
avail=collections.Counter(); nsrc=collections.Counter(); nreuse=collections.Counter(); ncond=collections.Counter()
for sid,r in INP.items():
    ss=r.get('retrieved_sources') or []
    nsrc[len(ss)]+=1
    for s in ss:
        avail[str(s.get('availability'))]+=1
        nreuse[len(s.get('reused_components') or [])]+=1
        ncond[len(s.get('source_conditions') or [])]+=1
print('每任务来源数分布:',dict(sorted(nsrc.items())))
print('来源availability分布:',dict(avail))
print('reused_components数分布:',dict(sorted(nreuse.items())))
print('source_conditions数分布:',dict(sorted(ncond.items())))
# availability 与正确性：availability!=ok 的来源占比高的任务是否更难
nonok_by_sid={}
for sid,r in INP.items():
    ss=r.get('retrieved_sources') or []
    nonok_by_sid[sid]=sum(1 for s in ss if str(s.get('availability'))!='ok')
print('有非ok来源的任务数:',sum(1 for v in nonok_by_sid.values() if v>0))
for n,(run,cf) in CFG.items():
    C=cells(cf)
    clean=[s for s in INP if nonok_by_sid[s]==0]; dirty=[s for s in INP if nonok_by_sid[s]>0]
    def rate(ss,key): 
        vals=[C.get((s,A),{}).get(key,0) for s in ss]; return f'{sum(vals)}/{len(ss)}'
    print(f'{n:3s} 来源全ok({len(clean)}题) U={rate(clean,"u")} EX={rate(clean,"y")} | '
          f'含非ok({len(dirty)}题) U={rate(dirty,"u")} EX={rate(dirty,"y")}')
