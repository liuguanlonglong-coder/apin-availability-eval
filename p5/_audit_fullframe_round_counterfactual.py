# -*- coding: utf-8 -*-
"""Full-frame ROUND counterfactual (2026-12-18, revised V32): recompute EXACT
labels at 4dp (perm6), 2dp and 1dp for all 5,400 frozen cells; report ROUND-only
(131 tasks) and full-frame y changes with gained/lost/net counts, plus verdict
changes for the 20 interpretable comparisons and the ROUND subframe (n=131).
Availability follows the authoritative evaluation-time flags in the frozen
analysis JSON (not the two stale timeout flags in the per-cell dump), matching
Table 3 L3 = 4,344. Zero model calls; 13 truncated cells are re-executed locally
exactly as in _final_verify_comparator.py."""
import json, sqlite3, time, sys, itertools
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
from build_inputs import db_path

ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
AS = {'A_full_constraint': 'A', 'B_no_constraint_aligned': 'B', 'C_no_constraint_no_retry': 'C'}
RUNS = [
    ('S1-r1', 'p5_census_flash_01', '_cells_s1_run1.json', 'p5_analysis_flash_01.json'),
    ('S1-r2', 'p5_census_flash_rep2', '_cells_rep2.json', 'p5_analysis_flash_rep2.json'),
    ('S1-r3', 'p5_census_flash_rep3', '_cells_rep3.json', 'p5_analysis_flash_rep3.json'),
    ('S1-NT-r1', 'p5_census_flash_nothink_01', '_cells_nothink1_v2.json', 'p5_analysis_flash_nothink_01.json'),
    ('S1-NT-r2', 'p5_census_flash_nothink_rep2', '_cells_nothink2_v2.json', 'p5_analysis_flash_nothink_rep2.json'),
    ('S2-r1', 'p5_census_qwen37plus_01', '_cells_qwen_run1.json', 'p5_analysis_qwen37plus_01.json'),
    ('S2-r2', 'p5_census_qwen37plus_rep2', '_cells_qwen_run2.json', 'p5_analysis_qwen37plus_rep2.json'),
    ('S3-r1', 'p5_census_glm53flash_02', '_cells_glm_run1.json', 'p5_analysis_glm53flash_02.json'),
    ('S3-r2', 'p5_census_glm53flash_rep2', '_cells_glm_run2.json', 'p5_analysis_glm53flash_rep2.json'),
    ('S3-r3', 'p5_census_glm53flash_rep3', '_cells_glm_run3.json', 'p5_analysis_glm53flash_rep3.json'),
]
PAIRS = [(ARMS[0], ARMS[1]), (ARMS[1], ARMS[2])]
GOLD = json.loads((HERE / 'gold_cache_p5.json').read_text(encoding='utf-8'))
RECS = {json.loads(l)['sample_id']: json.loads(l)
        for l in (HERE / 'p5_inputs.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()}
ROUND = {json.loads(l)['sample_id'] for l in (HERE / 'gold_audit_results.jsonl').read_text(encoding='utf-8').splitlines()
         if l.strip() and json.loads(l).get('group') == 'ROUND'}


def norm(v, d=4):
    if v is None: return ('NULL',)
    if isinstance(v, (int, float)): return ('F', round(float(v), d))
    return ('S', str(v))


def canon(rows, d=4):
    return sorted([tuple(norm(c, d) for c in r) for r in rows], key=repr)


def ym(rows, mode, sid):
    if rows is None: return 0
    g = GOLD[sid]
    if mode == 'perm6': d = 4
    elif mode == '2dp': d = 2
    elif mode == '1dp': d = 1
    else: raise ValueError(mode)
    a, b = canon(rows, d), canon(g, d)
    if a == b: return 1
    w = len(rows[0]) if rows else 0
    if 0 < w <= 6 and len(rows) == len(g):
        for p in itertools.permutations(range(w)):
            if p == tuple(range(w)): continue
            if sorted([tuple(norm(r[i], d) for i in p) for r in rows], key=repr) == b: return 1
    return 0


def sign(lo, hi):
    return '+' if lo > 0 else ('-' if hi < 0 else '0')


def bounds(states):
    C = D = E = Z = sa = sb = 0
    for ua, ya, ub, yb in states:
        if ua and ub: C += 1
        elif ua: D += 1
        elif ub: E += 1
        else: Z += 1
        if ua: sa += ya
        if ub: sb += yb
    delta = sa - sb
    return delta - (D + Z), delta + (E + Z)


def run_sql(path, sql, limit_s=30):
    con = sqlite3.connect(str(path))
    t0 = time.monotonic()
    con.set_progress_handler(lambda: 1 if (time.monotonic() - t0) > limit_s else 0, 200000)
    try:
        return con.execute(sql).fetchall(), None
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'
    finally:
        con.close()


def main():
    per_pair_full, per_pair_round = {}, {}
    ystat = {'round_executable_cells': 0, 'perm6': 0, '2dp': 0, '1dp': 0,
             'gain_2dp': 0, 'gain_1dp': 0, 'loss_2dp': 0, 'loss_1dp': 0,
             'all_executable_cells': 0, 'all_perm6': 0, 'all_2dp': 0, 'all_1dp': 0,
             'all_gain_2dp': 0, 'all_gain_1dp': 0, 'all_loss_2dp': 0, 'all_loss_1dp': 0}
    reexec = []
    for run, rd, cf, af in RUNS:
        cells = {(c['sid'], c['arm']): c for c in json.loads((HERE / cf).read_text(encoding='utf-8'))}
        aflags = {k: str(v) for k, v in json.loads((HERE / af).read_text(encoding='utf-8')).get('flags', {}).items()}
        preds = [json.loads(l) for l in (PROTO / 'runs_p5' / rd / 'predictions.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        sqlmap = {(p['sample_id'], p['arm']): ((p.get('output') or {}).get('generated_sql') or '') for p in preds}
        rowsmap, okmap = {}, {}
        for (sid, arm), c in cells.items():
            if int(c['u']) != 1: continue
            e = json.loads(((PROTO / 'runs_p5' / rd / 'exec') / f'{arm}__{sid}.json').read_text(encoding='utf-8'))
            rows, nr, err = e.get('rows'), e.get('n_rows'), e.get('error')
            fl = aflags.get(f'{sid}|{arm}')  # authoritative evaluation-time flag
            ok = (rows is not None and err is None and (fl is None or 'TIMEOUT' not in str(fl)))
            if rows is not None and len(rows) == 200 and (nr or 0) > 200:
                if nr == len(GOLD[sid]):
                    rec = RECS[sid]
                    r2, err2 = run_sql(db_path(rec['database_id'], rec.get('benchmark')), sqlmap[(sid, arm)], 30)
                    if err2 is None and len(r2) == nr: rows = r2
                    reexec.append((run, sid, arm, len(r2) if r2 is not None else 'ERR', err2))
            rowsmap[(sid, arm)] = rows
            okmap[(sid, arm)] = ok
            if ok:
                ystat['all_executable_cells'] += 1
                yy = {m: ym(rows, m, sid) for m in ['perm6', '2dp', '1dp']}
                for m in yy: ystat['all_' + m] += yy[m]
                for m in ['2dp', '1dp']:
                    if yy['perm6'] == 0 and yy[m] == 1: ystat['all_gain_' + m] += 1
                    if yy['perm6'] == 1 and yy[m] == 0: ystat['all_loss_' + m] += 1
                if sid in ROUND:
                    ystat['round_executable_cells'] += 1
                    for m in yy: ystat[m] += yy[m]
                    if yy['perm6'] == 0 and yy['2dp'] == 1: ystat['gain_2dp'] += 1
                    if yy['perm6'] == 0 and yy['1dp'] == 1: ystat['gain_1dp'] += 1
                    if yy['perm6'] == 1 and yy['2dp'] == 0: ystat['loss_2dp'] += 1
                    if yy['perm6'] == 1 and yy['1dp'] == 0: ystat['loss_1dp'] += 1
        for a, b in PAIRS:
            states_full, states_round = [], []
            for s in sorted({k[0] for k in cells}):
                ua, ub = int(cells[(s, a)]['u']), int(cells[(s, b)]['u'])
                ys = {}
                for arm, u in [(a, ua), (b, ub)]:
                    for m in ['perm6', '2dp', '1dp']:
                        ys[(arm, m)] = ym(rowsmap.get((s, arm)), m, s) if (u and okmap.get((s, arm))) else 0
                st = (ua, ys[(a, 'perm6')], ub, ys[(b, 'perm6')])
                states_full.append(st)
                if s in ROUND: states_round.append(st)
                # store per-mode states separately
                for m in ['2dp', '1dp']:
                    pass
            modes_full, modes_round = {}, {}
            for m in ['perm6', '2dp', '1dp']:
                sf = [(ua, ym(rowsmap.get((s, a)), m, s) if (ua and okmap.get((s, a))) else 0,
                       ub, ym(rowsmap.get((s, b)), m, s) if (ub and okmap.get((s, b))) else 0)
                      for s in sorted({k[0] for k in cells})
                      for ua, ub in [(int(cells[(s, a)]['u']), int(cells[(s, b)]['u']))]]
                sr = [(ua, ym(rowsmap.get((s, a)), m, s) if (ua and okmap.get((s, a))) else 0,
                       ub, ym(rowsmap.get((s, b)), m, s) if (ub and okmap.get((s, b))) else 0)
                      for s in sorted({k[0] for k in cells} & ROUND)
                      for ua, ub in [(int(cells[(s, a)]['u']), int(cells[(s, b)]['u']))]]
                lo, hi = bounds(sf); modes_full[m] = [sign(lo, hi), lo, hi]
                lo, hi = bounds(sr); modes_round[m] = [sign(lo, hi), lo, hi]
            key = f"{run}|{AS[a]}-{AS[b]}"
            per_pair_full[key] = modes_full
            per_pair_round[key] = modes_round
    ch_full = {m: [k for k in per_pair_full if per_pair_full[k][m][0] != per_pair_full[k]['perm6'][0]]
               for m in ['2dp', '1dp']}
    ch_round = {m: [k for k in per_pair_round if per_pair_round[k][m][0] != per_pair_round[k]['perm6'][0]]
                for m in ['2dp', '1dp']}
    out = {'meta': {'round_tasks': len(ROUND), 'zero_model_calls': True,
                    'availability_source': 'authoritative evaluation-time flags in p5_analysis_*.json (matches Table 3 L3)',
                    'stale_dump_flags_excluded': ['S1-r2|C_no_constraint_no_retry', 'S3-r2|C_no_constraint_no_retry'],
                    'local_reexec_cells': reexec},
           'ystat': ystat, 'per_pair_full_n180': per_pair_full,
           'per_pair_round_n131': per_pair_round,
           'changed_full': ch_full, 'changed_round': ch_round}
    (HERE / '_audit_fullframe_round_counterfactual.json').write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print('ROUND tasks:', len(ROUND))
    print('ystat:', json.dumps(ystat, ensure_ascii=False))
    print('all gains/losses:', {m: (ystat['all_gain_' + m], ystat['all_loss_' + m],
                                    ystat['all_gain_' + m] - ystat['all_loss_' + m])
                                for m in ['2dp', '1dp']})
    print('reexec:', len(reexec))
    print('changed full n=180:', {m: len(v) for m, v in ch_full.items()})
    print('changed round n=131:', {m: len(v) for m, v in ch_round.items()})
    print('full changed keys:', ch_full)
    print('round changed keys:', ch_round)


if __name__ == '__main__':
    main()
