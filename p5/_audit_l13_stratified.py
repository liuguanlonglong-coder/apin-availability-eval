# -*- coding: utf-8 -*-
"""L13 rounding counterfactual, stratified by the 2026-12-17 gold audit (OK vs UNDER).

Zero model calls; frozen files untouched. For the 31 near-miss tasks (all of
which have ROUND in the gold SQL), take the 10 runs x 3 arms = 930 cells,
keep U'-executable cells (U holds and no execution-failure flag; the
row-overflow flag gen_rows_gt_gold is NOT an execution failure), then
recompute result-set agreement against gold under tolerance comparators
2dp and 1dp (multiset + <=6-column permutation tolerance, same as perm6 but
with round(.,2) / round(.,1) canonicalisation) and count flips from EXACT=0
to EXACT=1.

Strata: adjudication OK vs UNDER (gold_audit_adjudication.csv), and audit
subgroup (no_clue vs clue).

Outputs p5/_audit_l13_stratified.json and prints a summary.
"""
import csv, json, os, sys, itertools, collections

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GOLD = json.load(open(os.path.join(HERE, 'gold_cache_p5.json'), encoding='utf-8'))
NEAR = [json.loads(l) for l in open(os.path.join(HERE, 'e5_inputs_near_miss31.jsonl'), encoding='utf-8')]
SIDS = [r['sample_id'] for r in NEAR]
ADJ = {r['sample_id']: r for r in csv.DictReader(
    open(os.path.join(HERE, 'gold_audit_adjudication.csv'), encoding='utf-8-sig'))}

RUNS = [
    ('S1-r1', 'p5_census_flash_01', '_cells_s1_run1.json', 'S1'),
    ('S1-r2', 'p5_census_flash_rep2', '_cells_rep2.json', 'S1'),
    ('S1-r3', 'p5_census_flash_rep3', '_cells_rep3.json', 'S1'),
    ('NT-r1', 'p5_census_flash_nothink_01', '_cells_nothink1_v2.json', 'S1-NT'),
    ('NT-r2', 'p5_census_flash_nothink_rep2', '_cells_nothink2_v2.json', 'S1-NT'),
    ('S2-r1', 'p5_census_qwen37plus_01', '_cells_qwen_run1.json', 'S2'),
    ('S2-r2', 'p5_census_qwen37plus_rep2', '_cells_qwen_run2.json', 'S2'),
    ('S3-r1', 'p5_census_glm53flash_02', '_cells_glm_run1.json', 'S3'),
    ('S3-r2', 'p5_census_glm53flash_rep2', '_cells_glm_run2.json', 'S3'),
    ('S3-r3', 'p5_census_glm53flash_rep3', '_cells_glm_run3.json', 'S3'),
]
ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
ARMSHORT = {'A_full_constraint': 'A', 'B_no_constraint_aligned': 'B', 'C_no_constraint_no_retry': 'C'}


def norm(v, d=4):
    if v is None:
        return ('NULL',)
    if isinstance(v, (int, float)):
        return ('F', round(float(v), d))
    return ('S', str(v))


def match(rows, gold, d):
    """perm6-style comparison with round(.,d) canonicalisation."""
    if rows is None:
        return False
    a = sorted([tuple(norm(c, d) for c in r) for r in rows], key=repr)
    b = sorted([tuple(norm(c, d) for c in r) for r in gold], key=repr)
    if a == b:
        return True
    w = len(rows[0]) if rows else 0
    if 0 < w <= 6 and len(rows) == len(gold) and all(len(r) == w for r in rows):
        for p in itertools.permutations(range(w)):
            if p == tuple(range(w)):
                continue
            if sorted([tuple(norm(r[i], d) for i in p) for r in rows], key=repr) == b:
                return True
    return False


def is_exec_failure(flag):
    if not flag:
        return False
    return not str(flag).startswith('gen_rows')


def main():
    cells = []  # one entry per U'-executable cell among the 930
    skipped = collections.Counter()
    for rname, rdir, cf, cfg in RUNS:
        cs = json.load(open(os.path.join(HERE, cf), encoding='utf-8'))
        for c in cs:
            sid = c.get('sid')
            if sid not in SIDS:
                continue
            arm = c.get('arm')
            if c.get('u') != 1:
                skipped['u0'] += 1
                continue
            flag = c.get('flag')
            if is_exec_failure(flag):
                skipped['exec_failure_flag'] += 1
                continue
            if c.get('y') == 1:
                skipped['baseline_exact'] += 1
            fn = os.path.join(ROOT, 'runs_p5', rdir, 'exec', f'{arm}__{sid}.json')
            d = json.load(open(fn, encoding='utf-8'))
            rows = d.get('rows')
            n_rows = d.get('n_rows')
            if not isinstance(rows, list):
                rows = []
            if isinstance(n_rows, int) and n_rows > len(rows):
                skipped['truncated_stored_rows'] += 1
            g = GOLD[sid]
            row_overflow = bool(flag and str(flag).startswith('gen_rows'))
            rec = {
                'run': rname, 'config': cfg, 'arm': arm, 'sid': sid, 'flag': flag,
                'gold_rows': len(g), 'n_rows': n_rows if isinstance(n_rows, int) else len(rows),
                'row_overflow': row_overflow,
                'y2': 1 if match(rows, g, 2) else 0,
                'y1': 1 if match(rows, g, 1) else 0,
                'adjudication': ADJ[sid]['adjudication'],
                'subgroup': ADJ[sid]['subgroup'],
                'database_id': ADJ[sid]['database_id'],
            }
            cells.append(rec)

    def agg(sel):
        n = len(sel)
        out = {'n': n}
        for tag, key in (('2dp', 'y2'), ('1dp', 'y1')):
            k = sum(c[key] for c in sel)
            out[tag] = {'flips': k, 'rate': round(k / n, 4) if n else None}
        return out

    by = {}
    by['all'] = agg(cells)
    by['by_arm'] = {ARMSHORT[a]: agg([c for c in cells if c['arm'] == a]) for a in ARMS}
    by['by_adjudication'] = {ad: agg([c for c in cells if c['adjudication'] == ad])
                             for ad in ('OK', 'UNDER')}
    by['by_adjudication_arm'] = {
        ad: {ARMSHORT[a]: agg([c for c in cells if c['adjudication'] == ad and c['arm'] == a])
             for a in ARMS} for ad in ('OK', 'UNDER')}
    by['by_subgroup'] = {sg: agg([c for c in cells if c['subgroup'] == sg])
                         for sg in ('no_clue', 'clue')}
    by['by_subgroup_arm'] = {
        sg: {ARMSHORT[a]: agg([c for c in cells if c['subgroup'] == sg and c['arm'] == a])
             for a in ARMS} for sg in ('no_clue', 'clue')}
    by['by_config'] = {cfg: agg([c for c in cells if c['config'] == cfg])
                       for cfg in ('S1', 'S1-NT', 'S2', 'S3')}
    # task-level: distinct tasks with >=1 flip, per stratifier and tolerance
    def tasks_with_flip(sel, key):
        return sorted({c['sid'] for c in sel if c[key] == 1})
    by['task_level'] = {
        'n_tasks_total': len(SIDS),
        'n_tasks_ok': len([s for s in SIDS if ADJ[s]['adjudication'] == 'OK']),
        'n_tasks_under': len([s for s in SIDS if ADJ[s]['adjudication'] == 'UNDER']),
        '2dp_all': tasks_with_flip(cells, 'y2'),
        '1dp_all': tasks_with_flip(cells, 'y1'),
        '2dp_by_adjudication': {ad: tasks_with_flip([c for c in cells if c['adjudication'] == ad], 'y2')
                                for ad in ('OK', 'UNDER')},
        '1dp_by_adjudication': {ad: tasks_with_flip([c for c in cells if c['adjudication'] == ad], 'y1')
                                for ad in ('OK', 'UNDER')},
    }
    # row-overflow cells (can never match gold: row counts differ)
    by['row_overflow_cells'] = sum(1 for c in cells if c['row_overflow'])
    by['skipped'] = dict(skipped)
    by['denominator_check'] = {ARMSHORT[a]: sum(1 for c in cells if c['arm'] == a) for a in ARMS}

    out = {
        'source': 'p5/_audit_l13_stratified.py',
        'note': 'L13 rounding counterfactual restricted to the 31 near-miss tasks; '
                'all 31 have ROUND in gold (by construction), so OK/UNDER strata '
                'compare audit judgments inside a ROUND-only subset, not ROUND vs no-ROUND.',
        'tolerance': 'perm6-style multiset comparison with column-permutation tolerance '
                     'and round(.,2) / round(.,1) canonicalisation',
        'summary': by,
        'cells': cells,
    }
    json.dump(out, open(os.path.join(HERE, '_audit_l13_stratified.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in by.items() if k != 'task_level'}, ensure_ascii=False, indent=1))
    tl = by['task_level']
    print('tasks 2dp', len(tl['2dp_all']), '1dp', len(tl['1dp_all']),
          '| OK tasks', tl['n_tasks_ok'], 'UNDER tasks', tl['n_tasks_under'])


if __name__ == '__main__':
    main()
