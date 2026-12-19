# -*- coding: utf-8 -*-
"""Audit: 32 truncated exec row-lists x comparator ablation.

Part A: classify the 32 truncated cells (20 in runs that appear among the
previously reported 10 comparator-changed pairs; 13 cells have n_rows ==
len(gold) and thus *could* be EXACT under an alternative comparator, but the
stored rows are only the first 200).
Part B: re-execute the SQL of those 13 cells from the frozen predictions
(local SQLite, zero model calls, frozen files untouched), confirm the stored
prefix is a multiset subset of the re-executed rows, then recompute the
4-comparator ablation with complete rows. Compare with the earlier probe that
used truncated rows.
Writes p5/_audit_truncation_comparator.json.
"""
import json, os, sys, glob, itertools, collections, hashlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'p5'))
import p5_eval_fast as E
from build_inputs import db_path
import metrics_v2 as M

RUNS = [
    ('S1-r1', 'p5_census_flash_01', '_cells_s1_run1.json'),
    ('S1-r2', 'p5_census_flash_rep2', '_cells_rep2.json'),
    ('S1-r3', 'p5_census_flash_rep3', '_cells_rep3.json'),
    ('NT-r1', 'p5_census_flash_nothink_01', '_cells_nothink1_v2.json'),
    ('NT-r2', 'p5_census_flash_nothink_rep2', '_cells_nothink2_v2.json'),
    ('S2-r1', 'p5_census_qwen37plus_01', '_cells_qwen_run1.json'),
    ('S2-r2', 'p5_census_qwen37plus_rep2', '_cells_qwen_run2.json'),
    ('S3-r1', 'p5_census_glm53flash_02', '_cells_glm_run1.json'),
    ('S3-r2', 'p5_census_glm53flash_rep2', '_cells_glm_run2.json'),
    ('S3-r3', 'p5_census_glm53flash_rep3', '_cells_glm_run3.json'),
]
PAIRS = [('A_full_constraint', 'B_no_constraint_aligned', 'A-B'),
         ('A_full_constraint', 'C_no_constraint_no_retry', 'A-C'),
         ('B_no_constraint_aligned', 'C_no_constraint_no_retry', 'B-C')]
MODES = ['perm6', 'unordered', 'exact', '2dp']
OLD_CHANGED = {
    ('S1-r1', 'A-B'), ('S2-r1', 'A-B'), ('S2-r1', 'A-C'), ('S2-r1', 'B-C'),
    ('S2-r2', 'B-C'), ('S3-r1', 'A-B'), ('S3-r1', 'A-C'), ('S3-r1', 'B-C'),
    ('S3-r2', 'A-C'), ('S3-r3', 'A-B'),
}
GOLD = json.load(open(os.path.join(ROOT, 'p5', 'gold_cache_p5.json'), encoding='utf-8'))
RECS = {json.loads(l)['sample_id']: json.loads(l)
        for l in open(os.path.join(ROOT, 'p5', 'p5_inputs.jsonl'), encoding='utf-8')}


def norm(v, d=4):
    if v is None:
        return ('NULL',)
    if isinstance(v, (int, float)):
        return ('F', round(float(v), d))
    return ('S', str(v))


def canon(rows, d=4):
    return sorted([tuple(norm(c, d) for c in r) for r in rows], key=repr)


def ym(rows, mode, sid):
    if rows is None:
        return 0
    g = GOLD[sid]
    if mode == 'exact':
        return 1 if rows == g else 0
    d = 2 if mode == '2dp' else 4
    a, b = canon(rows, d), canon(g, d)
    if a == b:
        return 1
    if mode == 'unordered':
        return 0
    w = len(rows[0]) if rows else 0
    if 0 < w <= 6 and len(rows) == len(g):
        for p in itertools.permutations(range(w)):
            if p == tuple(range(w)):
                continue
            if sorted([tuple(norm(r[i], d) for i in p) for r in rows], key=repr) == b:
                return 1
    return 0


def verdict(lo, hi):
    return '+' if lo > 0 else ('-' if hi < 0 else '0')


def bounds(states):
    C = D = E = Z = sa = sb = 0
    for ua, ya, ub, yb in states:
        if ua and ub:
            C += 1
        elif ua:
            D += 1
        elif ub:
            E += 1
        else:
            Z += 1
        if ua:
            sa += ya
        if ub:
            sb += yb
    d = sa - sb
    return d - (D + Z), d + (E + Z)


def main():
    out = {'truncated_cells': [], 'uncertain_reexec': [], 'runs_changed': {}}
    # ---------- Part A: classify truncated cells ----------
    trunc = []
    preds_cache = {}
    for name, rd, cf in RUNS:
        cells = {(c['sid'], c['arm']): c for c in
                 json.load(open(os.path.join(ROOT, 'p5', cf), encoding='utf-8'))}
        for fn in sorted(glob.glob(os.path.join(ROOT, f'runs_p5/{rd}/exec', '*.json'))):
            d = json.load(open(fn, encoding='utf-8'))
            rows = d.get('rows')
            nr = d.get('n_rows')
            if isinstance(rows, list) and isinstance(nr, int) and nr > len(rows):
                arm, sid = os.path.basename(fn)[:-5].split('__', 1)
                c = cells[(sid, arm)]
                gl = len(GOLD[sid])
                trunc.append({
                    'run': name, 'sid': sid, 'arm': arm, 'n_rows': nr,
                    'stored_rows': len(rows), 'gold_rows': gl,
                    'u': int(c['u']), 'y_frozen': int(c['y']), 'ag': c.get('ag'),
                    'flag': c.get('flag'),
                    'class': ('uncertain_rowcount_eq_gold'
                              if (nr == gl and c.get('flag') is None) else
                              ('immutable_rowcount_ne_gold' if nr != gl else 'immutable_flag')),
                })
    # ---------- Part B: re-execute uncertain cells ----------
    preds_cache = {}
    for name, rd, cf in RUNS:
        preds_cache[name] = {(p['sample_id'], p['arm']): p
                             for p in (json.loads(l) for l in open(
                                 os.path.join(ROOT, f'runs_p5/{rd}/predictions.jsonl'), encoding='utf-8'))}

    reexec_rows = {}
    for t in trunc:
        if t['class'] != 'uncertain_rowcount_eq_gold':
            continue
        p = preds_cache[t['run']][(t['sid'], t['arm'])]
        sql = (p.get('output') or {}).get('generated_sql') or ''
        rec = RECS[t['sid']]
        dbp = db_path(rec['database_id'], rec['benchmark'])
        rows, err, meta = E.run_sql(dbp, sql, 20, None)
        ex = json.load(open(os.path.join(
            ROOT, f"runs_p5/{[r[1] for r in RUNS if r[0] == t['run']][0]}/exec/{t['arm']}__{t['sid']}.json"),
            encoding='utf-8'))
        stored = ex['rows']
        prefix_subset = bool(rows is not None and all(
            x in set(canon(rows)) for x in canon(stored)))
        rec_out = {'run': t['run'], 'sid': t['sid'], 'arm': t['arm'], 'sql_sha256': hashlib.sha256(sql.encode()).hexdigest()[:16],
                   'err': err, 'rows_after_reexec': len(rows) if rows else None,
                   'n_rows_frozen': t['n_rows'], 'n_rows_match': bool(rows is not None and len(rows) == t['n_rows']),
                   'stored_prefix_multiset_subset': prefix_subset,
                   'y_frozen_perm6': t['y_frozen'],
                   'y_storedrows_perm6': ym(stored, 'perm6', t['sid']),
                   'y_reexec': {m: ym(rows, m, t['sid']) for m in MODES} if rows else None}
        out['uncertain_reexec'].append(rec_out)
        if rows is not None and rec_out['n_rows_match'] and prefix_subset:
            reexec_rows[(t['run'], t['sid'], t['arm'])] = rows
    for t in trunc:
        t['in_old_changed_pair_run'] = any(t['run'] == r for r, _ in OLD_CHANGED)
    out['truncated_cells'] = trunc
    out['truncation_summary'] = {
        'total_truncated_cells': len(trunc),
        'tasks': sorted(set(t['sid'] for t in trunc)),
        'cells_in_runs_with_old_changed_pairs': sum(1 for t in trunc if t['in_old_changed_pair_run']),
        'uncertain_cells': sum(1 for t in trunc if t['class'] == 'uncertain_rowcount_eq_gold'),
        'immutable_cells': sum(1 for t in trunc if t['class'] != 'uncertain_rowcount_eq_gold'),
    }

    # ---------- Part C: comparator ablation with corrected rows ----------
    res = {'per_pair': [], 'changed_old_metric': [], 'signflip_old_metric': [], 'diff_vs_old_probe': []}
    corrected_changed = set()
    for name, rd, cf in RUNS:
        cells = json.load(open(os.path.join(ROOT, 'p5', cf), encoding='utf-8'))
        ex = {}
        for fn in glob.glob(os.path.join(ROOT, f'runs_p5/{rd}/exec', '*.json')):
            d = json.load(open(fn, encoding='utf-8'))
            arm, sid = os.path.basename(fn)[:-5].split('__', 1)
            ex[(sid, arm)] = d
        yc = {}
        y_old = {}
        for c in cells:
            sid, arm = c['sid'], c['arm']
            d = ex.get((sid, arm))
            ok = (int(c['u']) == 1 and d and d.get('rows') is not None and not d.get('error')
                  and 'TIMEOUT' not in str(c.get('flag')))
            rows_full = reexec_rows.get((name, sid, arm))
            stored = d['rows'] if ok else None
            for m in MODES:
                y_old[(sid, arm, m)] = ym(stored, m, sid) if ok else 0
                if rows_full is not None and ok:
                    yc[(sid, arm, m)] = ym(rows_full, m, sid)
                else:
                    yc[(sid, arm, m)] = y_old[(sid, arm, m)]
        by = collections.defaultdict(dict)
        for c in cells:
            by[c['sid']][c['arm']] = int(c['u'])
        for aa, bb, tag in PAIRS:
            vs = {}
            vs_old = {}
            for m in MODES:
                lo, hi = bounds([(by[s][aa], yc[(s, aa, m)], by[s][bb], yc[(s, bb, m)]) for s in by])
                vs[m] = (verdict(lo, hi), lo, hi)
                lo, hi = bounds([(by[s][aa], y_old[(s, aa, m)], by[s][bb], y_old[(s, bb, m)]) for s in by])
                vs_old[m] = (verdict(lo, hi), lo, hi)
            changed = len({v[0] for v in vs.values()}) > 1
            if changed:
                corrected_changed.add((name, tag))
            row = {'run': name, 'pair': tag,
                   'corrected': {m: list(vs[m]) for m in MODES},
                   'storedrows_old': {m: list(vs_old[m]) for m in MODES},
                   'changed_corrected': changed,
                   'changed_old': len({v[0] for v in vs_old.values()}) > 1}
            res['per_pair'].append(row)
            if changed != row['changed_old'] or any(vs[m][1:] != vs_old[m][1:] for m in MODES):
                res['diff_vs_old_probe'].append({'run': name, 'pair': tag,
                                                 'old_changed': row['changed_old'],
                                                 'new_changed': changed,
                                                 'old': {m: list(vs_old[m]) for m in MODES},
                                                 'new': {m: list(vs[m]) for m in MODES}})
            if changed:
                res['changed_old_metric'].append({'run': name, 'pair': tag,
                                                  'perm6': vs['perm6'][0], 'modes': {m: vs[m][0] for m in MODES},
                                                  'bounds': {m: list(vs[m][1:]) for m in MODES}})
                sgn = {'+': 1, '-': -1, '0': 0}
                base = sgn[vs['perm6'][0]]
                if base != 0 and any(sgn[vs[m][0]] == -base for m in MODES):
                    res['signflip_old_metric'].append({
                        'run': name, 'pair': tag,
                        'flipped_in': [m for m in MODES[1:] if sgn[vs[m][0]] == -base],
                        'modes': {m: vs[m][0] for m in MODES}})
    res['summary'] = {
        'changed_pairs_count_corrected': len(corrected_changed),
        'changed_pairs_corrected': sorted([list(x) for x in corrected_changed]),
        'old_changed_count': len(OLD_CHANGED),
        'same_as_old': corrected_changed == OLD_CHANGED,
        'diff_pairs_vs_old_probe': len(res['diff_vs_old_probe']),
        'signflip_count_corrected': len(res['signflip_old_metric']),
    }
    out['comparator_corrected'] = res

    dst = os.path.join(ROOT, 'p5', '_audit_truncation_comparator.json')
    json.dump(out, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print('truncation summary:', json.dumps(out['truncation_summary'], ensure_ascii=False))
    print('\nuncertain cells re-executed:')
    for r in out['uncertain_reexec']:
        print(f"{r['run']:6s} {r['arm']:26s} {r['sid']} err={r['err']} rows={r['rows_after_reexec']} "
              f"match={r['n_rows_match']} prefix={r['stored_prefix_multiset_subset']} "
              f"frozen={r['y_frozen_perm6']} stored_perm6={r['y_storedrows_perm6']} reexec={r['y_reexec']}")
    print('\ncomparator corrected vs old probe:')
    for d in res['diff_vs_old_probe']:
        print(f"{d['run']:6s} {d['pair']:4s} old_chg={d['old_changed']} new_chg={d['new_changed']}")
        print('   old:', {k: v for k, v in d['old'].items()})
        print('   new:', {k: v for k, v in d['new'].items()})
    print('\nsummary:', json.dumps(res['summary'], ensure_ascii=False))
    print('changed pairs:', res['changed_old_metric'])
    print('signflips:', res['signflip_old_metric'])
    print('wrote', dst)


if __name__ == '__main__':
    main()
