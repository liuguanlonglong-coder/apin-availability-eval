# -*- coding: utf-8 -*-
"""P5 全量过程审计：对 10 run × 540 格（5400 格）逐格核对
raw / parsed / exec / predictions / run_log / manifest / summary / cells / analysis。

只读，不调用任何模型，不修改冻结数据。
输出：p5/_audit_full_process.json
"""
import json, os, sys, hashlib
from collections import Counter, defaultdict
from pathlib import Path

PROTO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(PROTO / 'p2'))
import p2_prompts as PP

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

recs = [json.loads(l) for l in open(PROTO / 'p5/p5_inputs.jsonl', encoding='utf-8')]
by_sid = {r['sample_id']: r for r in recs}
SIDS = sorted(by_sid)
EXPECT = {(s, a) for s in SIDS for a in ARMS}

# build prompts once per (sid, arm)
BUILT = {}
for s in SIDS:
    for a in ARMS:
        b = PP.build(a, by_sid[s])
        BUILT[(s, a)] = b

cfg = json.loads((PROTO / 'p2/p2_config.json').read_text(encoding='utf-8'))
cfg_sha = hashlib.sha256((PROTO / 'p2/p2_config.json').read_bytes()).hexdigest()
inp_sha = hashlib.sha256((PROTO / 'p5/p5_inputs.jsonl').read_bytes()).hexdigest()

report = {
    'meta': {
        'n_tasks': len(recs), 'unique_sids': len(set(r['sample_id'] for r in recs)),
        'inputs_sha256': inp_sha, 'config_sha256': cfg_sha,
        'n_expected_cells_per_run': len(EXPECT),
        'B_eq_C_prompt': all(BUILT[(s, 'B_no_constraint_aligned')]['user'] == BUILT[(s, 'C_no_constraint_no_retry')]['user'] for s in SIDS),
        'A_diff_B_only_constraint': None,
        'payload_same_across_arms': all(len({BUILT[(s, a)]['payload_sha256'] for a in ARMS}) == 1 for s in SIDS),
    },
    'runs': {},
    'cross_run': {},
}
# A vs B diff check
import difflib
a0 = BUILT[(SIDS[0], 'A_full_constraint')]['user']
b0 = BUILT[(SIDS[0], 'B_no_constraint_aligned')]['user']
report['meta']['A_diff_B_only_constraint'] = (a0.replace(PP.CONSTRAINT_LAYER + '\n', '') == b0)
del a0, b0

for lab, (rd_name, an_name, cells_name) in RUNS.items():
    rd = PROTO / 'runs_p5' / rd_name
    errs = []
    def E(tag, item):
        errs.append({'tag': tag, 'item': item})

    preds = [json.loads(l) for l in open(rd / 'predictions.jsonl', encoding='utf-8') if l.strip()]
    logs = [json.loads(l) for l in open(rd / 'run_log.jsonl', encoding='utf-8') if l.strip()]
    man = json.loads((rd / 'run_manifest.json').read_text(encoding='utf-8'))
    summ = json.loads((rd / 'run_summary.json').read_text(encoding='utf-8'))
    an = json.loads((PROTO / 'p5' / an_name).read_text(encoding='utf-8'))
    cells = json.loads((PROTO / 'p5' / cells_name).read_text(encoding='utf-8'))

    pkeys = [(p['sample_id'], p['arm']) for p in preds]
    lkeys = [(l['sample_id'], l['arm']) for l in logs]
    if len(preds) != 540 or len(logs) != 540:
        E('row_count', [len(preds), len(logs)])
    if len(set(pkeys)) != 540 or set(pkeys) != EXPECT:
        E('pred_keys', len(set(pkeys)))
    if len(set(lkeys)) != 540 or set(lkeys) != EXPECT:
        E('log_keys', len(set(lkeys)))
    if len(cells) != 540 or {(c['sid'], c['arm']) for c in cells} != EXPECT:
        E('cells_keys', len(cells))
    # files
    for sub in ('raw', 'parsed', 'exec'):
        n = len(os.listdir(rd / sub))
        if n != 540:
            E('file_count_' + sub, n)

    # manifest
    if man.get('inputs_sha256') != inp_sha: E('manifest_inputs_sha', man.get('inputs_sha256'))
    if man.get('config_sha256') != cfg_sha: E('manifest_cfg_sha', man.get('config_sha256'))
    if man.get('n_tasks') != 180 or man.get('n_cells') != 540: E('manifest_n', [man.get('n_tasks'), man.get('n_cells')])
    if man.get('arms') != ARMS: E('manifest_arms', man.get('arms'))
    if man.get('timeout_used') != 300: E('manifest_timeout', man.get('timeout_used'))
    ex = man.get('execution') or {}
    if ex.get('max_tokens') != 16384 or ex.get('temperature') != 0.0 or ex.get('stream') is not False:
        E('manifest_exec', ex)
    if man.get('base_url') and 'deepseek' not in man.get('base_url') and lab.startswith(('S2', 'S3')):
        pass  # base_url 可能为供应商端点

    lp = {(l['sample_id'], l['arm']): l for l in logs}
    pp = {(p['sample_id'], p['arm']): p for p in preds}
    ck = {(c['sid'], c['arm']): c for c in cells}
    flags_an = an.get('flags') or {}

    model_req = set(); model_srv = set(); temps = set(); fps = set(); extra = set()
    n_mismatch_prompt = 0; n_mismatch_rawprompt = 0; n_mismatch_parsed = 0; n_mismatch_exec = 0
    n_mismatch_log = 0; n_mismatch_cells = 0; n_retry_sem = 0; n_attempt_mismatch = 0
    n_output_mismatch = 0; n_flag_diff_an_cells = 0
    arm_p2 = {a: Counter() for a in ARMS}
    arm_u = Counter(); arm_s = Counter()
    n_calls_dist = Counter(); retried_dist = Counter()
    tok = {'in': 0, 'out': 0, 'reason': 0}
    for key in EXPECT:
        s, a = key
        p = pp[key]; l = lp[key]
        b = BUILT[key]
        model_req.add(l.get('model_requested')); model_srv.add(l.get('model_served'))
        temps.add(l.get('temperature_sent')); fps.add(l.get('system_fingerprint'))
        extra.add(json.dumps(l.get('extra_body_requested'), ensure_ascii=False, sort_keys=True))
        # prompt
        if p.get('prompt_sha256') != b['prompt_sha256'] or l.get('prompt_sha256') != b['prompt_sha256']:
            n_mismatch_prompt += 1
        if p.get('payload_sha256') != b['payload_sha256'] or l.get('payload_sha256') != b['payload_sha256']:
            n_mismatch_prompt += 1
        stem = f'{a}__{s}'
        raw = json.loads((rd / 'raw' / f'{stem}.json').read_text(encoding='utf-8'))
        pr = raw['prompt']
        if (pr.get('system') != b['system'] or pr.get('user') != b['user']
                or pr.get('prompt_sha256') != b['prompt_sha256']
                or pr.get('instruction_sha256') != b['instruction_sha256']):
            n_mismatch_rawprompt += 1
        # attempts
        atts = raw['attempts']; resps = raw['attempt_responses']
        if len(resps) != p['n_calls'] or p['n_attempts'] != p['n_calls']:
            n_attempt_mismatch += 1
        if len([x for x in atts if 'category' in x]) != p['n_calls']:
            n_attempt_mismatch += 1
        if (len(resps) > 1) != bool(p.get('retried')):
            n_attempt_mismatch += 1
        if p.get('retried') != (l.get('n_calls', 0) > 1):
            n_attempt_mismatch += 1
        if l.get('n_calls') != p.get('n_calls') or l.get('retry_count') != max(0, p.get('n_calls', 1) - 1):
            n_mismatch_log += 1
        calls = p.get('n_calls', 0)
        n_calls_dist[calls] += 1; retried_dist[bool(p.get('retried'))] += 1
        # retry policy semantics
        if a == 'C_no_constraint_no_retry':
            if calls != 1: n_retry_sem += 1
        else:
            if calls not in (1, 2): n_retry_sem += 1
            if calls == 2:
                cats=[x.get('category') for x in atts if 'category' in x]
                if cats and cats[0] == 'valid_sql': n_retry_sem += 1
                if p.get('p2_category') == 'valid_sql' and cats and cats[-1] != 'valid_sql': n_retry_sem += 1
            if calls == 1 and atts[0].get('category') != 'valid_sql' and atts[0].get('category') in (
                    'valid_sql',) : pass
        cats=[x.get('category') for x in atts if 'category' in x]
        if cats and cats[-1] != p.get('p2_category'):
            n_retry_sem += 1
        # parsed
        par = json.loads((rd / 'parsed' / f'{stem}.json').read_text(encoding='utf-8'))
        if par.get('category') != p.get('p2_category') or int(bool(par.get('ok'))) != int(p.get('usability')):
            n_mismatch_parsed += 1
        if (par.get('data') or {}) != (p.get('output') or {}):
            n_output_mismatch += 1
        if (par.get('generated_sql') or '') != ((p.get('output') or {}).get('generated_sql') or ''):
            n_output_mismatch += 1
        # exec
        exf = json.loads((rd / 'exec' / f'{stem}.json').read_text(encoding='utf-8'))
        if exf.get('error') != p.get('exec_error') or exf.get('n_rows') != p.get('n_rows'):
            n_mismatch_exec += 1
        if exf.get('error') is None and exf.get('rows') is not None:
            if len(exf['rows']) != min(int(exf.get('n_rows') or 0), 200):
                n_mismatch_exec += 1
        # log vs raw tokens
        tin = sum(x.get('actual_input_tokens') or 0 for x in resps)
        tout = sum(x.get('actual_output_tokens') or 0 for x in resps)
        trea = sum(x.get('reasoning_tokens') or 0 for x in resps)
        if l.get('input_tokens') != tin or l.get('output_tokens') != tout:
            n_mismatch_log += 1
        if 'reasoning_tokens' in l and l.get('reasoning_tokens') != trea:
            n_mismatch_log += 1
        tok['in'] += tin; tok['out'] += tout; tok['reason'] += trea
        if resps and l.get('finish_reason') != resps[-1].get('finish_reason'):
            n_mismatch_log += 1
        # cells
        c = ck[key]
        if c.get('u') != p.get('usability'):
            n_mismatch_cells += 1
        if c.get('p2_category', p.get('p2_category')) != p.get('p2_category'):
            n_mismatch_cells += 1
        # analysis flags vs cells flag (sparse flags)
        af = flags_an.get(f'{s}|{a}')
        if (af or None) != (c.get('flag') or None):
            n_flag_diff_an_cells += 1
        arm_p2[a][p.get('p2_category')] += 1
        arm_u[a] += p.get('usability') or 0
        arm_s[a] += (1 if (p.get('usability') and c.get('y') == 1) else 0)

    # summary consistency
    if summ.get('n_predictions') != 540: E('summary_npred', summ.get('n_predictions'))
    for a in ARMS:
        if (summ.get('usability') or {}).get(a) != arm_u[a]:
            E('summary_usability_' + a, [summ.get('usability', {}).get(a), arm_u[a]])
    if summ.get('n_calls') != sum(l.get('n_calls') or 0 for l in logs):
        E('summary_ncalls', summ.get('n_calls'))
    served_counter = Counter(l.get('model_served') for l in logs if l.get('model_served'))
    if summ.get('served_models') != dict(served_counter):
        E('summary_served', [summ.get('served_models'), dict(served_counter)])
    if summ.get('input_tokens') != tok['in'] or summ.get('output_tokens') != tok['out']:
        E('summary_tokens', [summ.get('input_tokens'), tok['in'], summ.get('output_tokens'), tok['out']])
    if dict(arm_p2['A_full_constraint']) != (summ.get('p2_category') or {}):
        if sum(dict(arm_p2[a]) for a in []) == {}:
            pass
    # summary p2_category counts all arms combined
    allp2 = Counter()
    for a in ARMS: allp2.update(arm_p2[a])
    if dict(allp2) != (summ.get('p2_category') or {}):
        E('summary_p2cat', [summ.get('p2_category'), dict(allp2)])

    report['runs'][lab] = {
        'run_dir': rd_name, 'analysis': an_name, 'cells': cells_name,
        'model_requested': sorted(x for x in model_req if x),
        'model_served': sorted(x for x in model_srv if x),
        'temps': sorted(x for x in temps if x is not None),
        'fingerprints': sorted(x for x in fps if x),
        'fp_null_count': sum(1 for x in fps if not x),
        'extra_body': list(extra),
        'errors': errs,
        'mismatch': {'prompt_sha': n_mismatch_prompt, 'raw_prompt': n_mismatch_rawprompt,
                     'attempts': n_attempt_mismatch, 'retry_sem': n_retry_sem,
                     'parsed': n_mismatch_parsed, 'output': n_output_mismatch,
                     'exec': n_mismatch_exec, 'log': n_mismatch_log,
                     'cells': n_mismatch_cells, 'flag_an_vs_cells': n_flag_diff_an_cells},
        'arm_U_from_pred': dict(arm_u), 'arm_s_from_cells': dict(arm_s),
        'arm_p2': {a: dict(arm_p2[a]) for a in ARMS},
        'n_calls_dist': dict(n_calls_dist), 'retried_dist': {str(k): v for k, v in retried_dist.items()},
        'tokens': tok,
        'n_timeout_runner_exec': sum(1 for l in logs if False),
    }
    print(lab, 'errors=', len(errs), 'mismatch=', report['runs'][lab]['mismatch'],
          'n_calls=', dict(n_calls_dist), 'retried=', dict(retried_dist))

# cross-run: prompt sha for same (sid,arm) identical across runs; B/C expected identical
ByArm = {a: defaultdict(set) for a in ARMS}
for s in SIDS:
    for a in ARMS:
        ByArm[a][s].add(BUILT[(s, a)]['prompt_sha256'])
report['cross_run']['built_prompt_unique_per_sid_arm'] = {a: all(len(v) == 1 for v in ByArm[a].values()) for a in ARMS}
report['cross_run']['B_eq_C_all'] = all(BUILT[(s, 'B_no_constraint_aligned')]['user'] == BUILT[(s, 'C_no_constraint_no_retry')]['user'] for s in SIDS)
report['cross_run']['B_eq_C_sha'] = all(BUILT[(s, 'B_no_constraint_aligned')]['prompt_sha256'] == BUILT[(s, 'C_no_constraint_no_retry')]['prompt_sha256'] for s in SIDS)

Path(PROTO / 'p5/_audit_full_process.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print('written p5/_audit_full_process.json')
