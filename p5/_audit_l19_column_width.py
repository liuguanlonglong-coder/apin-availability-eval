"""Read-only diagnostic L19: comparator exposure by gold output width.

Maps the ten frozen per-cell dumps to the ten reported runs by their
(ladder L2, ladder L4) totals in _final_verification.json, then tabulates
available cells and EXACT labels by whether the cached gold result has at
most six columns (perm6 permits column permutation) or more than six
(permutation is disabled by max_perm_width=6). No model calls; no frozen
file is modified.
"""
import json
import os
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))

RUN_FILES = {
    'S1-r1': '_cells_s1_run1.json',
    'S1-r2': '_cells_rep2.json',
    'S1-r3': '_cells_rep3.json',
    'S1-NT-r1': '_cells_nothink1_v2.json',
    'S1-NT-r2': '_cells_nothink2_v2.json',
    'S2-r1': '_cells_qwen_run1.json',
    'S2-r2': '_cells_qwen_run2.json',
    'S3-r1': '_cells_glm_run1.json',
    'S3-r2': '_cells_glm_run2.json',
    'S3-r3': '_cells_glm_run3.json',
}


def load(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as fh:
        return json.load(fh)


def main():
    verify = load('_final_verification.json')
    gold = load('gold_cache_p5.json')
    width = {
        sid: (len(rows[0]) if rows and isinstance(rows[0], (list, tuple)) else 0)
        for sid, rows in gold.items()
    }
    assert len(width) == 180
    bands = Counter('le6' if w <= 6 else 'gt6' for w in width.values())

    stat = defaultdict(Counter)
    run_check = {}
    for run, name in RUN_FILES.items():
        rows = load(name)
        u = sum(1 for r in rows if r.get('u'))
        y = sum(1 for r in rows if r.get('y') == 1)
        expect = verify['runs'][run]['ladder']
        assert (u, y) == (expect['L2'], expect['L4']), (run, u, y)
        run_check[run] = {'cells': len(rows), 'L2': u, 'L4': y}
        for r in rows:
            b = 'le6' if width[r['sid']] <= 6 else 'gt6'
            stat[b]['cells'] += 1
            if r.get('u'):
                stat[b]['available'] += 1
            if r.get('y') == 1:
                stat[b]['exact'] += 1

    out = {
        'diagnostic': 'L19 comparator output-width exposure (read-only)',
        'mapping_assertion': 'each per-cell dump reproduces L2 and L4 of its run',
        'gold_width_distribution': dict(sorted(Counter(width.values()).items())),
        'tasks_le6': bands['le6'],
        'tasks_gt6': bands['gt6'],
        'max_gold_width': max(width.values()),
        'by_band': {k: dict(v) for k, v in sorted(stat.items())},
        'note': ('For gt6 tasks perm6 never attempts column permutation; EXACT there '
                 'requires canonical multiset equality without permutation. The frozen '
                 'per-cell dumps record the coarse comparator verdict but not the '
                 'reason flag, so permutation-rescued EXACT cells cannot be counted '
                 'without re-execution and are not claimed here.'),
        'run_check': run_check,
    }
    path = os.path.join(HERE, '_audit_l19_column_width.json')
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
        fh.write('\n')
    print(json.dumps({k: v for k, v in out.items() if k != 'run_check'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
