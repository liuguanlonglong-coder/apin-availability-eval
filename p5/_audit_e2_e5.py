# -*- coding: utf-8 -*-
"""E2/E5 全量核对：输入集、提示词、运行日志、评估文件、独立重放。
只读，不调用模型。输出 p5/_audit_e2_e5.json
"""
import json, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(PROTO / 'p2'))
sys.path.insert(0, str(HERE))

import p2_prompts as PP
from p5_eval_fast import run_sql
from build_inputs import db_path
import metrics_v2 as M

recs = {r['sample_id']: r for r in (json.loads(l) for l in open(HERE / 'p5_inputs.jsonl', encoding='utf-8'))}
gold = json.loads((HERE / 'gold_cache_p5.json').read_text(encoding='utf-8'))

sys.path.insert(0, str(HERE))
import e2_prompt_shim
E2_HINT = e2_prompt_shim.HINT
import e5_prompt_shim
E5_HINT = e5_prompt_shim.HINT

out = {'e2': {}, 'e5': {}, 'meta': {}}

# ---------- E2 ----------
sel = json.load(open(HERE / 'e2_selected_ids.json', encoding='utf-8'))
e2in = [json.loads(l) for l in open(HERE / 'e2_inputs_forced60.jsonl', encoding='utf-8')]
out['e2']['inputs'] = {
    'selected_n': len(sel), 'unique': len(set(sel)), 'input_n': len(e2in),
    'ids_match': set(sel) == {r['sample_id'] for r in e2in},
    'records_equal_p5': all(r == recs[r['sample_id']] for r in e2in),
}
e2_base = {k: PP.build('B_no_constraint_aligned', recs[k]) for k in sel}
def e2_forced_build(k):
    b = e2_base[k]
    user = b['user'] + E2_HINT
    full = b['system'] + '\n' + user
    import hashlib
    return {'system': b['system'], 'user': user, 'prompt_sha256': hashlib.sha256(full.encode('utf-8')).hexdigest()}

E2_RUNS = {
    'baseline': ('e2_baseline_01', 'e2_cells_eval_base01.json', False),
    'forced_01': ('e2_forced_answer_01', 'e2_cells_eval_01.json', True),
    'forced_02': ('e2_forced_answer_02', 'e2_cells_eval_02.json', True),
}
for lab, (rdn, evf, forced) in E2_RUNS.items():
    rd = PROTO / 'runs_p5' / rdn
    preds = [json.loads(l) for l in open(rd / 'predictions.jsonl', encoding='utf-8')]
    logs = [json.loads(l) for l in open(rd / 'run_log.jsonl', encoding='utf-8')]
    ev = json.load(open(HERE / evf, encoding='utf-8'))
    evd = {c['sid']: c for c in ev}
    if lab == 'baseline':
        calls = Counter(l.get('n_calls') for l in logs)
    else:
        calls = Counter(l.get('n_calls') for l in logs)
    mism_prompt = 0; mism_ev = 0
    recs_eval = []
    for p in preds:
        s = p['sample_id']
        b = e2_forced_build(s) if forced else e2_base[s]
        if p.get('prompt_sha256') != b['prompt_sha256']:
            mism_prompt += 1
    # independent re-eval
    def evp(p):
        sid = p['sample_id']
        rec = recs[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        g = gold[sid]
        u = int(p['usability'])
        info = {'sid': sid, 'u': u, 'y': 0, 'agreement': None, 'flag': None,
                'decision': (p.get('output') or {}).get('decision'), 'sql': (p.get('output') or {}).get('generated_sql')}
        if u == 1:
            rows, err, meta = run_sql(dbp, info['sql'] or '', 20, row_cap=len(g))
            if err == '__ROW_OVER_CAP__':
                info['agreement'] = 'DIFFERENT'; info['flag'] = f'gen_rows_gt_gold({len(g)})'
            elif err is not None:
                info['agreement'] = 'EXEC_ERROR'; info['flag'] = err
            else:
                ag, _ = M.compare(rows, g)
                info['agreement'] = ag
                info['y'] = 1 if ag == 'EXACT' else 0
        return info
    with ThreadPoolExecutor(max_workers=8) as ex:
        new = list(ex.map(evp, preds))
    newd = {c['sid']: c for c in new}
    for c in new:
        o = evd.get(c['sid'])
        if o is None:
            mism_ev += 1; continue
        if (o.get('u'), int(o.get('y') or 0), o.get('agreement')) != (c['u'], c['y'], c['agreement']):
            mism_ev += 1
    out['e2'][lab] = {
        'n': len(preds), 'n_logs': len(logs), 'calls': dict(calls),
        'served': sorted(set(l.get('model_served') for l in logs if l.get('model_served'))),
        'temp': sorted(set(l.get('temperature_sent') for l in logs if l.get('temperature_sent') is not None)),
        'fp': sorted(set(str(l.get('system_fingerprint'))[:8] for l in logs if l.get('system_fingerprint'))),
        'extra_body': sorted(set(json.dumps(l.get('extra_body_requested'), sort_keys=True) for l in logs)),
        'prompt_mismatch': mism_prompt,
        'eval_mismatch': mism_ev,
        'U': sum(c['u'] for c in new), 'EX': sum(c['y'] for c in new),
        'agreement': dict(Counter(c['agreement'] for c in new)),
        'decisions': dict(Counter(c['decision'] for c in new)),
        'u_check_eval': sum(1 for c in new if c['u'] == evd[c['sid']]['u']),
        'sql_identical_across_forced': None,
    }
    out['e2'][lab]['_sql_by_sid'] = {c['sid']: c['sql'] for c in new}

f1 = out['e2']['forced_01'].pop('_sql_by_sid')
f2 = out['e2']['forced_02'].pop('_sql_by_sid')
ex1 = {c['sid'] for c in json.load(open(HERE / 'e2_cells_eval_01.json', encoding='utf-8')) if c.get('y') == 1}
ex2 = {c['sid'] for c in json.load(open(HERE / 'e2_cells_eval_02.json', encoding='utf-8')) if c.get('y') == 1}
out['e2']['stability'] = {
    'ex_overlap': len(ex1 & ex2), 'ex_union': len(ex1 | ex2), 'ex_flip': len(ex1 ^ ex2),
    'sql_identical': sum(1 for s in sel if (f1.get(s) or '') == (f2.get(s) or '')),
    'tri_state_agree': None,
}
# tri-state agreement
a1 = {c['sid']: c['agreement'] for c in json.load(open(HERE / 'e2_cells_eval_01.json', encoding='utf-8'))}
a2 = {c['sid']: c['agreement'] for c in json.load(open(HERE / 'e2_cells_eval_02.json', encoding='utf-8'))}
tri = {'EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT'}
out['e2']['stability']['tri_state_agree'] = sum(1 for s in sel if a1.get(s) in tri and a2.get(s) in tri and a1[s] == a2[s])

# ---------- E5 ----------
near = [json.loads(l) for l in open(HERE / 'e5_inputs_near_miss31.jsonl', encoding='utf-8')]
ctrl = [json.loads(l) for l in open(HERE / 'e5_inputs_control31.jsonl', encoding='utf-8')]
out['e5']['inputs'] = {
    'near_n': len(near), 'ctrl_n': len(ctrl),
    'near_equal_p5': all(r == recs[r['sample_id']] for r in near),
    'ctrl_equal_p5': all(r == recs[r['sample_id']] for r in ctrl),
    'disjoint': not ({r['sample_id'] for r in near} & {r['sample_id'] for r in ctrl}),
    'near_bench': dict(Counter(r['benchmark'] for r in near)),
    'ctrl_bench': dict(Counter(r['benchmark'] for r in ctrl)),
}

def e5_build(rec):
    real_arm = PP.ARM_INSTRUCTION['B_no_constraint_aligned']
    user = (PP.build('B_no_constraint_aligned', rec)['user']
            .replace(real_arm, real_arm + E5_HINT))
    full = PP.build('B_no_constraint_aligned', rec)['system'] + '\n' + user
    import hashlib
    return hashlib.sha256(full.encode('utf-8')).hexdigest(), user

E5_RUNS = {
    'near_01': ('e5_precision_hint_01', 'e5_cells_eval_01.json', near),
    'near_02': ('e5_precision_hint_02', 'e5_cells_eval_02.json', near),
    'control': ('e5_control_hint_01', 'e5_control_cells_eval.json', ctrl),
    'near_legacy': (None, 'e5_cells_eval.json', near),
}
for lab, (rdn, evf, arr) in E5_RUNS.items():
    ev = json.load(open(HERE / evf, encoding='utf-8'))
    evd = {c['sid']: c for c in ev}
    if rdn is None:
        # compare legacy with near_01
        out['e5'][lab] = {'n': len(ev), 'EX': sum(c['y'] for c in ev),
                          'equal_near01': sorted((c['sid'], c['u'], c.get('agreement'), c['y']) for c in ev) ==
                          sorted((c['sid'], c['u'], c.get('agreement'), c['y']) for c in json.load(open(HERE / 'e5_cells_eval_01.json', encoding='utf-8')))}
        continue
    rd = PROTO / 'runs_p5' / rdn
    preds = [json.loads(l) for l in open(rd / 'predictions.jsonl', encoding='utf-8')]
    logs = [json.loads(l) for l in open(rd / 'run_log.jsonl', encoding='utf-8')]
    mism_prompt = 0
    for p in preds:
        h, _ = e5_build(recs[p['sample_id']])
        if p.get('prompt_sha256') != h:
            mism_prompt += 1
    def evp(p):
        sid = p['sample_id']; rec = recs[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        g = gold[sid]; u = int(p['usability'])
        info = {'sid': sid, 'u': u, 'y': 0, 'agreement': None, 'flag': None,
                'sql': (p.get('output') or {}).get('generated_sql') or ''}
        if u == 1:
            rows, err, meta = run_sql(dbp, info['sql'], 20, row_cap=len(g))
            if err == '__ROW_OVER_CAP__':
                info['agreement'] = 'DIFFERENT'; info['flag'] = f'gen_rows_gt_gold({len(g)})'
            elif err is not None:
                info['agreement'] = 'EXEC_ERROR'; info['flag'] = err
            else:
                ag, _ = M.compare(rows, g)
                info['agreement'] = ag; info['y'] = 1 if ag == 'EXACT' else 0
        return info
    with ThreadPoolExecutor(max_workers=8) as ex:
        new = list(ex.map(evp, preds))
    mism_ev = sum(1 for c in new if (c['u'], c['y'], c['agreement']) !=
                  (evd[c['sid']].get('u'), int(evd[c['sid']].get('y') or 0), evd[c['sid']].get('agreement')))
    out['e5'][lab] = {
        'n': len(preds), 'n_logs': len(logs),
        'calls': dict(Counter(l.get('n_calls') for l in logs)),
        'tokens_in': sum(l.get('input_tokens') or 0 for l in logs),
        'tokens_out': sum(l.get('output_tokens') or 0 for l in logs),
        'served': sorted(set(l.get('model_served') for l in logs if l.get('model_served'))),
        'temp': sorted(set(l.get('temperature_sent') for l in logs if l.get('temperature_sent') is not None)),
        'fp': sorted(set(str(l.get('system_fingerprint'))[:8] for l in logs if l.get('system_fingerprint'))),
        'prompt_mismatch': mism_prompt, 'eval_mismatch': mism_ev,
        'U': sum(c['u'] for c in new), 'EX': sum(c['y'] for c in new),
        'agreement': dict(Counter(c['agreement'] for c in new)),
        'recovered': sorted(c['sid'] for c in new if c['y'] == 1),
        'sql_identical': {c['sid']: c['sql'] for c in new},
    }

# E5 repeated SQL identity & recovered sets
s1 = out['e5']['near_01'].pop('sql_identical')
s2 = out['e5']['near_02'].pop('sql_identical')
out['e5']['recovered_overlap'] = sorted(set(out['e5']['near_01']['recovered']) & set(out['e5']['near_02']['recovered']))
out['e5']['recovered_union'] = sorted(set(out['e5']['near_01']['recovered']) | set(out['e5']['near_02']['recovered']))
out['e5']['sql_identical_between_runs'] = sum(1 for s in s1 if (s1.get(s) or '') == (s2.get(s) or ''))

(HERE / '_audit_e2_e5.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in out.items() if k != 'e5'}, ensure_ascii=False, indent=1)[:2000])
for k, v in out['e5'].items():
    if isinstance(v, dict):
        print(k, {kk: vv for kk, vv in v.items() if kk != 'sql_identical'})
    else:
        print(k, v)
print('written _audit_e2_e5.json')
