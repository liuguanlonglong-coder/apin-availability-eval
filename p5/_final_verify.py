# -*- coding: utf-8 -*-
"""Final numeric verification (2026-12-17): recompute ladder, U/U'/U'' verdicts, rho
from frozen per-cell data; write p5/_final_verification.json. Read-only on frozen files."""
import json, sys, os
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
import metrics_v2 as M

ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
ARM1 = {'A_full_constraint': 'A', 'B_no_constraint_aligned': 'B', 'C_no_constraint_no_retry': 'C'}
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
PAIRS = [('A_full_constraint', 'B_no_constraint_aligned'),
         ('A_full_constraint', 'C_no_constraint_no_retry'),
         ('B_no_constraint_aligned', 'C_no_constraint_no_retry')]


def verdict(lo, hi):
    if lo == hi:
        if lo > 0: return 'POINT+'
        if lo < 0: return 'POINT-'
        return 'POINT0'
    if lo > 0: return 'DIR+'
    if hi < 0: return 'DIR-'
    return 'UNDET'


def pair_stats(cells, sids, a, b, key):
    c = d = e = z = 0
    sa = sb = 0
    for s in sids:
        ua, ub = cells[(s, a)][key], cells[(s, b)][key]
        ya, yb = cells[(s, a)]['y'], cells[(s, b)]['y']
        if ua and ub: c += 1
        elif ua: d += 1
        elif ub: e += 1
        else: z += 1
        sa += ua * ya
        sb += ub * yb
    delta = sa - sb
    lo, hi = delta - (d + z), delta + (e + z)
    return dict(C=c, d=d, e=e, z=z, delta=delta, lo=lo, hi=hi, width=d + e + 2 * z,
                verdict=verdict(lo, hi))


def main():
    gold = json.loads((HERE / 'gold_cache_p5.json').read_text(encoding='utf-8'))
    out = {'runs': {}, 'checks': {}}
    all_cells = {}
    trunc_cells = []
    flag_mismatch = []
    for run, rundir, cf, af in RUNS:
        cells_raw = json.loads((HERE / cf).read_text(encoding='utf-8'))
        an = json.loads((HERE / af).read_text(encoding='utf-8'))
        preds = [json.loads(l) for l in (PROTO / 'runs_p5' / rundir / 'predictions.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        pmap = {(p['sample_id'], p['arm']): p for p in preds}
        sids = sorted({p['sample_id'] for p in preds})
        # authoritative flags: analysis JSON; cells may have 2 stale timeout flags
        aflags = {k: str(v) for k, v in an.get('flags', {}).items()}
        cells = {}
        for c in cells_raw:
            k = f"{c['sid']}|{c['arm']}"
            fl = aflags.get(k)
            if fl is None and c.get('flag') not in (None, 'None', ''):
                flag_mismatch.append((run, k, c.get('flag')))
            u = int(c['u']); y = int(c['y'])
            timeout = fl == '__TIMEOUT_20s__' if fl else False
            rowcap = bool(fl) and fl.startswith('gen_rows_gt_gold')
            exec_fail = bool(fl) and not rowcap
            cells[(c['sid'], c['arm'])] = dict(
                u=u, y=y, flag=fl, timeout=timeout, rowcap=rowcap, exec_fail=exec_fail,
                up=1 if (u == 1 and not exec_fail) else 0,
                upp=1 if (u == 1 and (fl is None or rowcap or timeout)) else 0,
                ag=c.get('ag'), p2=c.get('p2_category'))
        # cross-check predictions usability
        mism_u = sum(1 for (s, a), v in cells.items() if int(pmap[(s, a)]['usability']) != v['u'])
        # cross-check y via exec rows + comparator (skip truncated stored rows)
        mism_y = 0; checked = 0
        for (s, a), v in cells.items():
            ep = PROTO / 'runs_p5' / rundir / 'exec' / f'{a}__{s}.json'
            if not ep.exists():
                continue
            e = json.loads(ep.read_text(encoding='utf-8'))
            rows = e.get('rows'); nrows = e.get('n_rows')
            if rows is not None and len(rows) == 200 and (nrows or 0) > 200:
                trunc_cells.append((run, s, a, nrows, len(rows)))
                continue
            if v['u'] == 0:
                continue
            checked += 1
            if e.get('error') is not None or v['timeout']:
                y2 = 0
            elif v['rowcap']:
                y2 = 0
            else:
                ag, _ = M.compare(rows, gold[s])
                y2 = 1 if ag == 'EXACT' else 0
            if y2 != v['y']:
                mism_y += 1
        # ladder
        l1 = sum(1 for (s, a), v in cells.items() if pmap[(s, a)].get('p2_category') != 'parse_failed')
        l2 = sum(v['u'] for v in cells.values())
        l3 = sum(v['up'] for v in cells.values())
        l4 = sum(v['u'] * v['y'] for v in cells.values())
        l1_alt = sum(1 for (s, a), v in cells.items() if pmap[(s, a)].get('p2_category') != 'parse_failed')
        arms = {}
        for a in ARMS:
            arms[ARM1[a]] = dict(U=sum(cells[(s, a)]['u'] for s in sids),
                                 Up=sum(cells[(s, a)]['up'] for s in sids),
                                 Upp=sum(cells[(s, a)]['upp'] for s in sids),
                                 EX=sum(cells[(s, a)]['u'] * cells[(s, a)]['y'] for s in sids),
                                 exec_fail=sum(cells[(s, a)]['exec_fail'] for s in sids),
                                 timeout=sum(cells[(s, a)]['timeout'] for s in sids),
                                 rowcap=sum(cells[(s, a)]['rowcap'] for s in sids))
        pairs = {}
        for label, key in [('U', 'u'), ('Up', 'up'), ('Upp', 'upp')]:
            for a, b in PAIRS:
                pairs[(label, ARM1[a] + '-' + ARM1[b])] = pair_stats(cells, sids, a, b, key)
        anyu = sum(1 for s in sids if any(cells[(s, a)]['u'] == 0 for a in ARMS))
        anyup = sum(1 for s in sids if any(cells[(s, a)]['up'] == 0 for a in ARMS))
        anyupp = sum(1 for s in sids if any(cells[(s, a)]['upp'] == 0 for a in ARMS))
        out['runs'][run] = dict(
            ladder=dict(L1=l1, L2=l2, L3=l3, L4=l4), arms=arms,
            anyU=anyu, anyUp=anyup, anyUpp=anyupp,
            pairs={f'{k[0]}|{k[1]}': v for k, v in pairs.items()},
            flags=dict(total=sum(1 for v in cells.values() if v['flag']),
                       timeout=sum(1 for v in cells.values() if v['timeout']),
                       exec_fail=sum(1 for v in cells.values() if v['exec_fail']),
                       rowcap=sum(1 for v in cells.values() if v['rowcap'])),
            checks=dict(mism_u=mism_u, mism_y=mism_y, y_checked=checked, L1_alt=l1_alt))
        all_cells[run] = cells
    out['checks']['flag_mismatch_cells'] = flag_mismatch
    out['checks']['truncated_cells'] = len(trunc_cells)
    out['checks']['truncated_list'] = trunc_cells

    # aggregated 30-pair verdict tables
    for label in ['U', 'Up', 'Upp']:
        vs = Counter()
        dec = []
        for run in out['runs']:
            for pn in ['A-B', 'A-C', 'B-C']:
                p = out['runs'][run]['pairs'][f'{label}|{pn}']
                vs[p['verdict']] += 1
                if p['verdict'] != 'UNDET':
                    dec.append((run, pn, p['verdict'], p['delta'], p['lo'], p['hi']))
        out[f'verdict_{label}'] = dict(counts=dict(vs), n_decidable=sum(v for k, v in vs.items() if k != 'UNDET'),
                                       decidable=sorted(dec))

    # rho for directional claims under U. V32: the claim-destroying direction is
    # X-side cells with y_X=1 for a positive claim and Y-side cells with y_Y=1
    # for a negative claim. The older two-sided "effective" counts are retained
    # as observed_effective_broad / witness_ok_broad for audit, but are not used
    # in the manuscript; the narrow counts are the reported ones.
    rho = []
    for run in out['runs']:
        cells = all_cells[run]
        for pn, (x, yarm) in {'A-B': (ARMS[0], ARMS[1]), 'A-C': (ARMS[0], ARMS[2]), 'B-C': (ARMS[1], ARMS[2])}.items():
            p = out['runs'][run]['pairs'][f'U|{pn}']
            v = p['verdict']
            if v not in ('DIR+', 'DIR-', 'POINT+', 'POINT-'):
                continue
            positive = v in ('DIR+', 'POINT+')
            if positive:
                dec_narrow = sum(1 for (s, a), c in cells.items() if a == x and c['u'] == 1 and c['y'] == 1)
                dec_broad = dec_narrow + sum(1 for (s, a), c in cells.items()
                                             if a == yarm and c['u'] == 1 and c['y'] == 0)
                lo_need = p['lo']
                obs_narrow = sum(1 for (s, a), c in cells.items()
                                 if a == x and c['u'] == 1 and c['up'] == 0 and c['y'] == 1)
                obs_broad = obs_narrow + sum(1 for (s, a), c in cells.items()
                                             if a == yarm and c['u'] == 1 and c['up'] == 0 and c['y'] == 0)
                direction = 'X-side y_X=1'
            else:
                dec_narrow = sum(1 for (s, a), c in cells.items() if a == yarm and c['u'] == 1 and c['y'] == 1)
                dec_broad = dec_narrow + sum(1 for (s, a), c in cells.items()
                                             if a == x and c['u'] == 1 and c['y'] == 0)
                lo_need = -p['hi']
                obs_narrow = sum(1 for (s, a), c in cells.items()
                                 if a == yarm and c['u'] == 1 and c['up'] == 0 and c['y'] == 1)
                obs_broad = obs_narrow + sum(1 for (s, a), c in cells.items()
                                             if a == x and c['u'] == 1 and c['up'] == 0 and c['y'] == 0)
                direction = 'Y-side y_Y=1'
            flips = sum(1 for (s, a), c in cells.items() if c['u'] == 1 and c['up'] == 0 and a in (x, yarm))
            rho.append(dict(run=run, pair=pn, verdict=v, lo=p['lo'], hi=p['hi'], rho=lo_need,
                            direction=direction, candidate_narrow=dec_narrow,
                            enough_candidates=dec_narrow >= lo_need,
                            observed_all_flips=flips, observed_effective=obs_narrow,
                            witness_ok=obs_narrow >= lo_need,
                            candidate_broad=dec_broad, observed_effective_broad=obs_broad,
                            witness_ok_broad=obs_broad >= lo_need))
    out['rho'] = rho
    (HERE / '_final_verification.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    # print compact
    print('flag mismatches:', flag_mismatch)
    print('truncated cells (exec 200 rows):', len(trunc_cells))
    for run in out['runs']:
        r = out['runs'][run]
        print(run, 'ladder', r['ladder'], 'anyU/Up/Upp', r['anyU'], r['anyUp'], r['anyUpp'],
              'flags', r['flags'], 'chk', r['checks'])
        print('   arms', r['arms'])
    for label in ['U', 'Up', 'Upp']:
        print(label, out[f'verdict_{label}']['counts'], 'decidable', out[f'verdict_{label}']['n_decidable'])
    print('rho values:', [(x['run'], x['pair'], x['verdict'], x['rho'], x['observed_all_flips'], x['observed_effective'], x['witness_ok']) for x in rho])
    print('rho dist:', Counter(x['rho'] for x in rho))


if __name__ == '__main__':
    main()
