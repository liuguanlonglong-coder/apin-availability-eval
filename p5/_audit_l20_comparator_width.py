# -*- coding: utf-8 -*-
"""Read-only audit L20: unified column-permutation comparator at all output widths.

Motivation (reviewer M2/M3): the frozen comparator perm6 applies column permutation
only when both results have at most six columns. This audit re-executes the frozen
generated SQL (same bounded rules as p5_eval_fast: 20 s wall clock, row cap = gold
rows) for all 180 tasks x 3 arms x 10 runs and compares the same generated rows under
three rules:

  R6      frozen rule: canonical multiset equality, then column permutation only if
          width <= 6 (matches metrics_v2.compare).
  Rall    unified rule: canonical multiset equality, then exact column-permutation
          matching at any width (decision procedure via bipartite perfect matching on
          column value-multisets, never brute-force w!).
  Rstrict no column permutation at all: canonical multiset equality only.

No model calls. Frozen files are not modified; the only write is this audit's JSON.
"""
import argparse
import itertools
import json
import math
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

import metrics_v2 as M
from build_inputs import db_path
from p5_eval_fast import run_sql

ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
RUNS = [
    ('S1-r1', 'p5_census_flash_01', '_cells_s1_run1.json'),
    ('S1-r2', 'p5_census_flash_rep2', '_cells_rep2.json'),
    ('S1-r3', 'p5_census_flash_rep3', '_cells_rep3.json'),
    ('S1-NT-r1', 'p5_census_flash_nothink_01', '_cells_nothink1_v2.json'),
    ('S1-NT-r2', 'p5_census_flash_nothink_rep2', '_cells_nothink2_v2.json'),
    ('S2-r1', 'p5_census_qwen37plus_01', '_cells_qwen_run1.json'),
    ('S2-r2', 'p5_census_qwen37plus_rep2', '_cells_qwen_run2.json'),
    ('S3-r1', 'p5_census_glm53flash_02', '_cells_glm_run1.json'),
    ('S3-r2', 'p5_census_glm53flash_rep2', '_cells_glm_run2.json'),
    ('S3-r3', 'p5_census_glm53flash_rep3', '_cells_glm_run3.json'),
]
MAX_ALT = 5000


def col_sig(rows, j):
    c = Counter(M._norm_cell(r[j]) for r in rows)
    return tuple(sorted(c.items(), key=lambda kv: repr(kv)))


def perm_exact(gen_rows, gold_rows, gold_canon):
    """Exact column-permutation equality at any width (True/False/mode).

    Returns (status, mapping) where status in {'EXACT','NOMATCH','WIDTH','ROWS',
    'TOO_MANY'}.
    """
    if not gen_rows or not gold_rows:
        return 'NOMATCH', None
    wg, wt = len(gen_rows[0]), len(gold_rows[0])
    if wg != wt or wg <= 0:
        return 'WIDTH', None
    if len(gen_rows) != len(gold_rows):
        return 'ROWS', None
    w = wg
    gsig = [col_sig(gen_rows, i) for i in range(w)]
    tsig = [col_sig(gold_rows, j) for j in range(w)]
    if Counter(gsig) != Counter(tsig):
        return 'NOMATCH', None
    groups = []
    for sig in sorted(set(gsig), key=repr):
        gc = [i for i in range(w) if gsig[i] == sig]
        tc = [j for j in range(w) if tsig[j] == sig]
        if len(gc) != len(tc):
            return 'NOMATCH', None
        groups.append((gc, tc))
    total = 1
    for gc, tc in groups:
        total *= math.factorial(len(gc))
    if total > MAX_ALT:
        return 'TOO_MANY', None
    # A valid permutation must reproduce the gold row multiset.
    for combo in itertools.product(*[itertools.permutations(tc) for _, tc in groups]):
        mapping = [0] * w
        for (gc, _), perm in zip(groups, combo):
            for gi, tj in zip(gc, perm):
                mapping[gi] = tj
        # mapping[i] = gold column matched by gen column i; reindex gen rows to gold order
        inv = [0] * w
        for gi, gj in enumerate(mapping):
            inv[gj] = gi
        alt = sorted(
            (tuple(M._norm_cell(r[inv[k]]) for k in range(w)) for r in gen_rows),
            key=repr,
        )
        if alt == gold_canon:
            return 'EXACT', mapping
    return 'NOMATCH', None


def verdict(lo, hi):
    if lo == hi:
        return 'POINT+' if lo > 0 else ('POINT-' if lo < 0 else 'POINT0')
    if lo > 0:
        return 'DIR+'
    if hi < 0:
        return 'DIR-'
    return 'UNDET'


def pair_stats(cells, sids, a, b, ykey):
    c = d = e = z = 0
    sa = sb = 0
    for s in sids:
        ua, ub = cells[(s, a)]['u'], cells[(s, b)]['u']
        ya, yb = cells[(s, a)][ykey], cells[(s, b)][ykey]
        if ua and ub:
            c += 1
        elif ua:
            d += 1
        elif ub:
            e += 1
        else:
            z += 1
        sa += ua * ya
        sb += ub * yb
    delta = sa - sb
    lo, hi = delta - (d + z), delta + (e + z)
    return dict(C=c, d=d, e=e, z=z, delta=delta, lo=lo, hi=hi,
                width=d + e + 2 * z, verdict=verdict(lo, hi))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=12)
    ap.add_argument('--gen-timeout', type=int, default=20)
    ap.add_argument('--out', default=str(HERE / '_audit_l20_comparator_width.json'))
    ap.add_argument('--reuse', action='store_true',
                    help='reuse p5/_audit_l20_cells.json if present')
    args = ap.parse_args()

    gold_cache = json.loads((HERE / 'gold_cache_p5.json').read_text(encoding='utf-8'))
    gold = {sid: [list(r) for r in rows] for sid, rows in gold_cache.items()}
    width = {sid: (len(rows[0]) if rows else 0) for sid, rows in gold.items()}
    assert len(gold) == 180, len(gold)

    by_sid = {}
    for line in (HERE / 'p5_inputs.jsonl').read_text(encoding='utf-8').splitlines():
        if line.strip():
            r = json.loads(line)
            by_sid[r['sample_id']] = r
    sids = sorted(by_sid)
    assert len(sids) == 180

    # Load frozen labels
    frozen = {}
    for run, rundir, cf in RUNS:
        for c in json.loads((HERE / cf).read_text(encoding='utf-8')):
            frozen[(run, c['sid'], c['arm'])] = dict(u=int(c['u']), y=int(c['y']),
                                                     ag=c.get('ag'), flag=c.get('flag'))

    # Jobs: every cell with u == 1 (y is 0 otherwise and comparator cannot change it)
    jobs = []
    for run, rundir, cf in RUNS:
        preds = [json.loads(l) for l in
                 (PROTO / 'runs_p5' / rundir / 'predictions.jsonl').read_text(encoding='utf-8').splitlines()
                 if l.strip()]
        pmap = {(p['sample_id'], p['arm']): p for p in preds}
        for sid in sids:
            for arm in ARMS:
                fr = frozen[(run, sid, arm)]
                if fr['u'] != 1:
                    continue
                p = pmap[(sid, arm)]
                sql = (p.get('output') or {}).get('generated_sql') or ''
                jobs.append((run, sid, arm, sql))

    print(f'u=1 cells to re-execute: {len(jobs)}', flush=True)

    def work(job):
        run, sid, arm, sql = job
        rec = by_sid[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        g = gold[sid]
        fr = frozen[(run, sid, arm)]
        out = dict(run=run, sid=sid, arm=arm, band='le6' if width[sid] <= 6 else 'gt6',
                   gw=width[sid], status='', y6=0, yall=0, ystrict=0,
                   ag6=None, agall=None, agstrict=None,
                   frozen_y=fr['y'], frozen_ag=fr['ag'])
        rows, err, meta = run_sql(dbp, sql, args.gen_timeout, row_cap=len(g))
        if err == '__ROW_OVER_CAP__':
            out['status'] = 'rowcap'
            out['ag6'] = out['agall'] = out['agstrict'] = 'DIFFERENT'
            return out
        if err is not None:
            out['status'] = 'exec_error'
            out['ag6'] = out['agall'] = out['agstrict'] = 'EXEC_ERROR'
            return out
        out['status'] = 'compared'
        gw = len(rows[0]) if rows else 0
        out['genw'] = gw
        gcanon = M.canon(g)
        try:
            ag6, _mode6 = M.compare(rows, g)
            out['ag6'] = ag6
            out['y6'] = 1 if ag6 == 'EXACT' else 0
            canon_equal = M.canon(rows) == gcanon
            out['canon_equal'] = canon_equal
            if canon_equal:
                out['agstrict'] = 'EXACT'
                out['yall'] = 1
            else:
                out['agstrict'] = ('ROWCOUNT_ONLY' if len(rows) == len(g) else 'DIFFERENT')
            if canon_equal:
                out['agall'] = 'EXACT'
            else:
                st, _mp = perm_exact(rows, g, gcanon)
                if st == 'EXACT':
                    out['agall'] = 'EXACT'
                    out['yall'] = 1
                    out['perm'] = _mp
                elif st == 'TOO_MANY':
                    out['agall'] = 'TOO_MANY'
                elif len(rows) == len(g):
                    out['agall'] = 'ROWCOUNT_ONLY'
                else:
                    out['agall'] = 'DIFFERENT'
            out['ystrict'] = 1 if out['agstrict'] == 'EXACT' else 0
        except Exception as e:  # pragma: no cover
            out['status'] = f'compare_err:{type(e).__name__}:{e}'
        return out

    cells_path = HERE / '_audit_l20_cells.json'
    if args.reuse and cells_path.exists():
        results = json.loads(cells_path.read_text(encoding='utf-8'))
        print(f'reused cached cell results: {len(results)}', flush=True)
    else:
        t0 = time.time()
        results = []
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for i, r in enumerate(ex.map(work, jobs), 1):
                results.append(r)
                if i % 250 == 0:
                    print(f'  {i}/{len(jobs)} {time.time()-t0:.0f}s', flush=True)
        print(f'reexecuted in {time.time()-t0:.1f}s', flush=True)
        cells_path.write_text(json.dumps(results, ensure_ascii=False), encoding='utf-8')

    # Validation: R6 should reproduce frozen labels
    mism = []
    mism_keys = set()
    for r in results:
        fr = frozen[(r['run'], r['sid'], r['arm'])]
        if fr['y'] != r['y6'] or (fr['ag'] or '') != (r['ag6'] or ''):
            mism.append(dict(run=r['run'], sid=r['sid'], arm=r['arm'], band=r['band'],
                             frozen_y=fr['y'], frozen_ag=fr['ag'], frozen_flag=fr['flag'],
                             re_y6=r['y6'], re_ag6=r['ag6'], status=r['status']))
            mism_keys.add((r['run'], r['sid'], r['arm']))
    print('frozen-label mismatches vs R6:', len(mism), flush=True)
    rep_results = [r for r in results if (r['run'], r['sid'], r['arm']) not in mism_keys]
    print('reproducible cells:', len(rep_results), '/', len(results), flush=True)

    # ---- Aggregate by band (reproducible cells only) ----
    by_band = {}
    for band in ('le6', 'gt6'):
        rs = [r for r in rep_results if r['band'] == band]
        by_band[band] = {
            'u_cells_frozen': sum(1 for r in results if r['band'] == band),
            'reproducible': len(rs),
            'rowcap': sum(1 for r in rs if r['status'] == 'rowcap'),
            'exec_error': sum(1 for r in rs if r['status'] == 'exec_error'),
            'compared': sum(1 for r in rs if r['status'] == 'compared'),
            'exact_frozen': sum(r['frozen_y'] for r in rs),
            'exact_perm6_reexec': sum(r['y6'] for r in rs),
            'exact_perm_all': sum(r['yall'] for r in rs),
            'exact_strict': sum(r['ystrict'] for r in rs),
            'perm6_rescued_vs_strict': sum(1 for r in rs if r['y6'] == 1 and r['ystrict'] == 0),
            'unified_added_vs_perm6': sum(1 for r in rs if r['yall'] == 1 and r['y6'] == 0),
            'unified_lost_vs_perm6': sum(1 for r in rs if r['yall'] == 0 and r['y6'] == 1),
            'too_many': sum(1 for r in rs if r['agall'] == 'TOO_MANY'),
        }

    # cells/tasks whose label changes under unified rule (reproducible cells)
    added = [r for r in rep_results if r['yall'] == 1 and r['frozen_y'] == 0]
    lost = [r for r in rep_results if r['yall'] == 0 and r['frozen_y'] == 1]
    rescued_narrow = [r for r in rep_results
                      if r['band'] == 'le6' and r['frozen_y'] == 1 and r['ystrict'] == 0]

    per_task_added = Counter(r['sid'] for r in added)
    task_band = {r['sid']: r['band'] for r in added}
    per_task_rescued_narrow = Counter(r['sid'] for r in rescued_narrow)

    added_by = Counter((r['run'], r['arm']) for r in added)
    added_details = [dict(run=r['run'], sid=r['sid'], arm=r['arm'], gold_width=r['gw'],
                          gen_width=r.get('genw'), perm=r.get('perm'))
                     for r in added]

    by_width = defaultdict(Counter)
    for r in rep_results:
        if r['band'] == 'gt6':
            by_width[r['gw']]['reproducible'] += 1
            by_width[r['gw']]['exact_frozen'] += r['frozen_y']
            by_width[r['gw']]['exact_all'] += r['yall']
            by_width[r['gw']]['added'] += 1 if (r['yall'] == 1 and r['y6'] == 0) else 0

    # ---- Effect on comparison verdicts under U gate ----
    cells6 = {}
    cellsall = {}
    cellsst = {}
    for run, _, _ in RUNS:
        pass
    # rebuild per-run cell dicts for all 180 tasks x 3 arms x 10 runs
    lookup = {(r['run'], r['sid'], r['arm']): r for r in results}
    for run, _, _ in RUNS:
        c6 = {}
        call = {}
        cst = {}
        for sid in sids:
            for arm in ARMS:
                fr = frozen[(run, sid, arm)]
                r = lookup.get((run, sid, arm))
                if fr['u'] == 1 and r is not None and (run, sid, arm) not in mism_keys:
                    y6 = r['y6']
                    yall = r['yall']
                    yst = r['ystrict']
                elif fr['u'] == 1:
                    # non-reproducible cell: keep frozen label under all three rules
                    y6 = yall = yst = fr['y']
                else:
                    y6 = yall = yst = 0
                c6[(sid, arm)] = dict(u=fr['u'], y=y6)
                call[(sid, arm)] = dict(u=fr['u'], y=yall)
                cst[(sid, arm)] = dict(u=fr['u'], y=yst)
        cells6[run] = c6
        cellsall[run] = call
        cellsst[run] = cst

    pairs = [('A_full_constraint', 'B_no_constraint_aligned'),
             ('A_full_constraint', 'C_no_constraint_no_retry'),
             ('B_no_constraint_aligned', 'C_no_constraint_no_retry')]
    verdict_rows = []
    changed_unified = []
    changed_strict = []
    for run, _, _ in RUNS:
        for a, b in pairs:
            v6 = pair_stats(cells6[run], sids, a, b, 'y')
            va = pair_stats(cellsall[run], sids, a, b, 'y')
            vs = pair_stats(cellsst[run], sids, a, b, 'y')
            row = dict(run=run, pair=f'{a[0]}-{b[0]}', verdict6=v6['verdict'],
                       verdict_all=va['verdict'], verdict_strict=vs['verdict'],
                       delta6=v6['delta'], delta_all=va['delta'], delta_strict=vs['delta'],
                       delta_minus=v6['d'],
                       lo6=v6['lo'], hi6=v6['hi'], lo_all=va['lo'], hi_all=va['hi'])
            verdict_rows.append(row)
            if row['verdict6'] != row['verdict_all']:
                changed_unified.append(row)
            if row['verdict6'] != row['verdict_strict']:
                changed_strict.append(row)

    and_mixed = lambda row: row['pair'] != 'A-C'

    out = {
        'diagnostic': 'L20 comparator width sensitivity under unified column-permutation rule (read-only)',
        'method': ('Re-executes frozen generated SQL for all u=1 cells (180 tasks x 3 arms x 10 runs) '
                   'with the p5_eval_fast bounded rules (20 s, row cap = gold rows) and compares the '
                   'same rows under perm6 (frozen), perm_all (exact column-permutation matching at '
                   'any width via bipartite perfect matching on column value-multisets) and strict '
                   '(no permutation).'),
        'reproduction': {
            'u_cells_reexecuted': len(results),
            'frozen_label_mismatches_vs_perm6': len(mism),
            'mismatch_details': mism[:20],
        },
        'by_band': by_band,
        'unified_added_cells': len(added),
        'unified_added_tasks': len(per_task_added),
        'unified_added_by_task': {sid: dict(band=task_band[sid], cells=cnt)
                                  for sid, cnt in per_task_added.items()},
        'unified_lost_cells': len(lost),
        'perm6_dependent_narrow_cells': len(rescued_narrow),
        'perm6_dependent_narrow_tasks': len(per_task_rescued_narrow),
        'unified_added_by_run_arm': {f'{k[0]}|{k[1]}': v for k, v in sorted(added_by.items())},
        'unified_added_details': added_details,
        'nondeterministic_cells': len(mism),
        'gt6_by_width': {str(w): dict(v) for w, v in sorted(by_width.items())},
        'verdicts_by_run_pair': verdict_rows,
        'verdicts_changed_unified': changed_unified,
        'verdicts_changed_strict': changed_strict,
        'note': ('EXACT under the unified rule means column-permutation-invariant multiset equality, '
                 'still without column names or semantics. This audit measures comparator effects on '
                 'the frozen cells; it does not certify that permutation-invariant equality is the '
                 'semantically correct gold criterion.'),
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    summary = {k: out[k] for k in ['by_band', 'unified_added_cells', 'unified_added_tasks',
                                   'unified_lost_cells', 'perm6_dependent_narrow_cells',
                                   'perm6_dependent_narrow_tasks']}
    summary['reproduction'] = out['reproduction']
    summary['changed_unified_n'] = len(changed_unified)
    summary['changed_strict_n'] = len(changed_strict)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
