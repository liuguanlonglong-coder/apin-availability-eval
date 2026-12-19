# -*- coding: utf-8 -*-
"""P5 全量结果审计：从 predictions 独立重放全部 5400 格的生成 SQL（有界 20s、gold 缓存），
逐格与 _cells_*.json、p5_analysis_*.json 对照，并重算 U/EX/四格/判决。

只读，不调用模型。
输出：p5/_audit_full_results.json
"""
import json, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

import metrics_v2 as M
from build_inputs import db_path
from p5_eval_fast import run_sql
import p5_analysis as A

ARMS = A.ARMS
PAIRS = A.PAIRS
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

recs = [json.loads(l) for l in open(HERE / 'p5_inputs.jsonl', encoding='utf-8') if l.strip()]
by_sid = {r['sample_id']: r for r in recs}
SIDS = sorted(by_sid)
gold = json.loads((HERE / 'gold_cache_p5.json').read_text(encoding='utf-8'))

out = {'gen_timeout_s': 20, 'row_cap': 'len(gold)', 'runs': {}}

for lab, (rd_name, an_name, cells_name) in RUNS.items():
    rd = PROTO / 'runs_p5' / rd_name
    preds = [json.loads(l) for l in open(rd / 'predictions.jsonl', encoding='utf-8') if l.strip()]
    an = json.loads((HERE / an_name).read_text(encoding='utf-8'))
    cells_old = json.loads((HERE / cells_name).read_text(encoding='utf-8'))

    def ev(p):
        sid, arm = p['sample_id'], p['arm']
        rec = by_sid[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        g = gold[sid]
        u = int(p['usability'])
        info = {'sid': sid, 'arm': arm, 'u': u, 'y': 0, 's': 0, 'ag': None, 'flag': None}
        if u == 1:
            sql = (p.get('output') or {}).get('generated_sql') or ''
            rows, err, meta = run_sql(dbp, sql, 20, row_cap=len(g))
            if err == '__ROW_OVER_CAP__':
                info['ag'] = 'DIFFERENT'; info['flag'] = f'gen_rows_gt_gold({len(g)})'
            elif err is not None:
                info['ag'] = 'EXEC_ERROR'; info['flag'] = err
            else:
                try:
                    ag, _ = M.compare(rows, g)
                except Exception as e:
                    ag = 'EXEC_ERROR'; info['flag'] = f'compare_err:{type(e).__name__}'
                info['ag'] = ag
                info['y'] = 1 if ag == 'EXACT' else 0
                info['s'] = info['u'] * info['y']
        return info

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=12) as ex:
        new = list(ex.map(ev, preds))
    elapsed = round(time.time() - t0, 1)
    nk = {(c['sid'], c['arm']): c for c in new}
    old = {(c['sid'], c['arm']): c for c in cells_old}
    flips = []
    for key in sorted(old):
        o, n = old[key], nk[key]
        diffs = {}
        for f in ('u', 'y', 's', 'ag', 'flag'):
            ov = o.get(f); nv = n.get(f)
            if f == 'flag' and (ov or None) == (nv or None): continue
            if f != 'flag' and ov != nv: diffs[f] = [ov, nv]
        if diffs:
            flips.append({'cell': f'{key[0]}|{key[1]}', 'diff': diffs})

    # aggregates from new
    arms = {}
    for arm in ARMS:
        u = sum(nk[(s, arm)]['u'] for s in SIDS)
        ex = sum(nk[(s, arm)]['s'] for s in SIDS)
        arms[arm] = {'usable': u, 'EX_tasks': ex}
    pairs = {}
    for a, b in PAIRS:
        c = d = e = z = 0
        for s in SIDS:
            ua, ub = nk[(s, a)]['u'], nk[(s, b)]['u']
            if ua and ub: c += 1
            elif ua and not ub: d += 1
            elif (not ua) and ub: e += 1
            else: z += 1
        obs = sum(nk[(s, a)]['s'] for s in SIDS) - sum(nk[(s, b)]['s'] for s in SIDS)
        lo, hi = obs - (d + z), obs + (e + z)
        w = d + e + 2 * z
        if w == 0: v = 'POINT-IDENTIFIED'
        elif lo > 0: v = 'DIRECTION-IDENTIFIED+'
        elif hi < 0: v = 'DIRECTION-IDENTIFIED-'
        else: v = 'UNDETERMINED'
        pairs[f'{a}__vs__{b}'] = {'C': c, 'D': d, 'E': e, 'Z': z, 'lo': lo, 'hi': hi, 'verdict': v}

    # compare with analysis json
    agg_mismatch = []
    for arm in ARMS:
        if arms[arm]['usable'] != an['arms'][arm]['usable']:
            agg_mismatch.append(f'U {arm}: new {arms[arm]["usable"]} vs an {an["arms"][arm]["usable"]}')
        if arms[arm]['EX_tasks'] != an['arms'][arm]['EX_tasks']:
            agg_mismatch.append(f'EX {arm}: new {arms[arm]["EX_tasks"]} vs an {an["arms"][arm]["EX_tasks"]}')
    for a, b in PAIRS:
        k = f'{a}__vs__{b}'
        p = an['pairs'][k]
        for kk, name in [('C', 'C_both_usable'), ('D', 'D_only_first_usable'), ('E', 'E_only_second_usable'), ('Z', 'Z_neither_usable')]:
            if pairs[k][kk] != p[name]:
                agg_mismatch.append(f'{k} {kk}: new {pairs[k][kk]} vs an {p[name]}')
        if [pairs[k]['lo'], pairs[k]['hi']] != p['bounds_tasks']:
            agg_mismatch.append(f'{k} bounds: new {[pairs[k]["lo"], pairs[k]["hi"]]} vs an {p["bounds_tasks"]}')
        if pairs[k]['verdict'] != p['verdict']:
            agg_mismatch.append(f'{k} verdict: new {pairs[k]["verdict"]} vs an {p["verdict"]}')

    # flags from new vs analysis flags
    newflags = {f'{s}|{a}': nk[(s, a)]['flag'] for s in SIDS for a in ARMS if nk[(s, a)]['flag']}
    anflags = {k: v for k, v in (an.get('flags') or {}).items() if v}
    flag_diff = []
    for k in sorted(set(newflags) | set(anflags)):
        if (newflags.get(k) or None) != (anflags.get(k) or None):
            flag_diff.append({'cell': k, 'new': newflags.get(k), 'an': anflags.get(k)})
    # flags from old cells vs new
    oldflags = {(c['sid'], c['arm']): c['flag'] for c in cells_old if c.get('flag')}
    flag_old_diff = []
    for key in sorted(set(oldflags) | {k.split('|') and (k.split('|')[0], k.split('|')[1]) for k in newflags}):
        s, a = key
        if (oldflags.get((s, a)) or None) != (newflags.get(f'{s}|{a}') or None):
            flag_old_diff.append({'cell': f'{s}|{a}', 'old': oldflags.get((s, a)), 'new': newflags.get(f'{s}|{a}')})

    out['runs'][lab] = {
        'elapsed_s': elapsed,
        'n_flips_vs_cells': len(flips), 'flips_vs_cells': flips[:50],
        'n_flag_diff_new_vs_analysis': len(flag_diff), 'flag_diff_new_vs_analysis': flag_diff,
        'n_flag_diff_oldcells_vs_new': len(flag_old_diff), 'flag_diff_oldcells_vs_new': flag_old_diff,
        'arms': arms, 'pairs': pairs,
        'agg_mismatch': agg_mismatch,
        'n_flags_new': len(newflags),
        'n_timeout_flags_new': sum(1 for v in newflags.values() if 'TIMEOUT' in str(v)),
        'n_rowcap_flags_new': sum(1 for v in newflags.values() if 'gen_rows_gt_gold' in str(v)),
    }
    print(f"{lab} {elapsed}s flips={len(flips)} flag_diff_an={len(flag_diff)} agg_mis={len(agg_mismatch)} "
          f"flags={len(newflags)} timeout={out['runs'][lab]['n_timeout_flags_new']}", flush=True)

(HERE / '_audit_full_results.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print('written _audit_full_results.json')
