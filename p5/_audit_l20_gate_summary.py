# -*- coding: utf-8 -*-
"""Read-only summary L20b: gate-level verdicts under frozen perm6, unified
column-permutation, and strict (no permutation) comparators.

Reads p5/_audit_l20_cells.json (per-cell re-execution decisions produced by
_audit_l20_comparator_width.py) and the frozen per-cell dumps; writes
p5/_audit_l20_gate_summary.json. Zero model calls; frozen files untouched.
"""
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent

ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
PAIRS = [('A_full_constraint', 'B_no_constraint_aligned'),
         ('A_full_constraint', 'C_no_constraint_no_retry'),
         ('B_no_constraint_aligned', 'C_no_constraint_no_retry')]
RUNS = [
    ('S1-r1', '_cells_s1_run1.json'), ('S1-r2', '_cells_rep2.json'),
    ('S1-r3', '_cells_rep3.json'), ('S1-NT-r1', '_cells_nothink1_v2.json'),
    ('S1-NT-r2', '_cells_nothink2_v2.json'), ('S2-r1', '_cells_qwen_run1.json'),
    ('S2-r2', '_cells_qwen_run2.json'), ('S3-r1', '_cells_glm_run1.json'),
    ('S3-r2', '_cells_glm_run2.json'), ('S3-r3', '_cells_glm_run3.json'),
]
ALL30_PAIRS = ['A-B', 'A-C', 'B-C']


def verdict(lo, hi):
    if lo == hi:
        return 'POINT+' if lo > 0 else ('POINT-' if lo < 0 else 'POINT0')
    if lo > 0:
        return 'DIR+'
    if hi < 0:
        return 'DIR-'
    return 'UNDET'


def main():
    gold = json.loads((HERE / 'gold_cache_p5.json').read_text(encoding='utf-8'))
    sids = sorted(gold)
    l20 = json.loads((HERE / '_audit_l20_comparator_width.json').read_text(encoding='utf-8'))
    cells_reexec = json.loads((HERE / '_audit_l20_cells.json').read_text(encoding='utf-8'))
    res = {(r['run'], r['sid'], r['arm']): r for r in cells_reexec}
    mism = {(r['run'], r['sid'], r['arm']) for r in cells_reexec
            if r['y6'] != r['frozen_y'] or (r['ag6'] or '') != (r['frozen_ag'] or '')}

    base = {}
    for run, cf in RUNS:
        d = {}
        for c in json.loads((HERE / cf).read_text(encoding='utf-8')):
            d[(c['sid'], c['arm'])] = dict(u=int(c['u']), y=int(c['y']), flag=c.get('flag'))
        base[run] = d

    def gate_av(fr, gate):
        u, fl = fr['u'], fr['flag']
        fl_s = '' if fl in (None, 'None') else str(fl)
        rowcap = fl_s.startswith('gen_rows_gt_gold')
        timeout = fl_s == '__TIMEOUT_20s__'
        if gate == 'U':
            return u
        if gate == 'Up':  # executable, no execution failure (timeout is an exec failure)
            return 1 if (u == 1 and fl_s == '') else 0
        if gate == 'Upp':  # timeout retained as available
            return 1 if (u == 1 and (fl_s == '' or rowcap or timeout)) else 0
        raise ValueError(gate)

    def cell_table(run, gate, ymode):
        out = {}
        for sid in sids:
            for arm in ARMS:
                fr = base[run][(sid, arm)]
                av = gate_av(fr, gate)
                if av == 1 and ymode != 'frozen':
                    r = res.get((run, sid, arm))
                    if r is not None and (run, sid, arm) not in mism:
                        y = r['yall'] if ymode == 'unified' else r['ystrict']
                    else:
                        y = fr['y']  # frozen fallback for non-reproducible cells
                else:
                    y = fr['y']
                out[(sid, arm)] = dict(av=av, y=y)
        return out

    def stats(c, a, b):
        C = d = e = z = sa = sb = 0
        for s in sids:
            ua, ub = c[(s, a)]['av'], c[(s, b)]['av']
            ya, yb = c[(s, a)]['y'], c[(s, b)]['y']
            if ua and ub:
                C += 1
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
        return dict(delta=delta, lo=lo, hi=hi, verdict=verdict(lo, hi))

    out = {'diagnostic': 'L20b gate-level verdicts under three comparator rules (read-only)',
           'gates': {}, 'changed_vs_frozen': {'unified': [], 'strict': []}, 'note': (
               'Cells whose re-execution under perm6 did not reproduce the frozen label (7 timeout-'
               'sensitive cells, all with gold width >= 7) keep their frozen label under all three '
               'rules; all other cells use the re-executed labels.')}

    for gate in ('U', 'Up', 'Upp'):
        g = {}
        for ymode in ('frozen', 'unified', 'strict'):
            cnt = Counter()
            cnt_nm = Counter()
            rows = []
            for run, _ in RUNS:
                c = cell_table(run, gate, ymode)
                for a, b in PAIRS:
                    pn = f'{a[0]}-{b[0]}'
                    st = stats(c, a, b)
                    st.update(run=run, pair=pn, mixed=(pn == 'A-C'))
                    rows.append(st)
                    cnt[st['verdict']] += 1
                    if not st['mixed']:
                        cnt_nm[st['verdict']] += 1
            g[ymode] = dict(
                all30=dict(counts=dict(cnt), decidable=sum(v for k, v in cnt.items() if k != 'UNDET')),
                nonmixed20=dict(counts=dict(cnt_nm), decidable=sum(v for k, v in cnt_nm.items() if k != 'UNDET')),
                rows=rows)
        out['gates'][gate] = g
        for ymode in ('unified', 'strict'):
            base_rows = {(r['run'], r['pair']): r for r in g['frozen']['rows']}
            for r in g[ymode]['rows']:
                b = base_rows[(r['run'], r['pair'])]
                if b['verdict'] != r['verdict']:
                    out['changed_vs_frozen'][ymode].append(dict(
                        gate=gate, run=r['run'], pair=r['pair'], mixed=r['mixed'],
                        verdict_frozen=b['verdict'], verdict=r['verdict'],
                        delta_frozen=b['delta'], delta=r['delta']))

    path = HERE / '_audit_l20_gate_summary.json'
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for gate in ('U', 'Up', 'Upp'):
        for ymode in ('frozen', 'unified', 'strict'):
            g = out['gates'][gate][ymode]
            print(gate, ymode, 'all30 decidable', g['all30']['decidable'], g['all30']['counts'],
                  '| nonmixed20 decidable', g['nonmixed20']['decidable'], g['nonmixed20']['counts'])
    print('changed unified:')
    for r in out['changed_vs_frozen']['unified']:
        print('  ', r)
    print('changed strict:')
    for r in out['changed_vs_frozen']['strict']:
        print('  ', r)


if __name__ == '__main__':
    main()
