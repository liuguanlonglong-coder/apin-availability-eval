# -*- coding: utf-8 -*-
"""Final comparator verification (2026-12-17): recompute perm6/unordered/exact/2dp
labels on all 30 U-pairs from frozen SQL + exec rows (re-exec only 13 truncated
cells locally, zero model calls); compare with _audit_truncation_comparator.json."""
import json, sqlite3, time, sys, itertools, os
from pathlib import Path
from collections import Counter, defaultdict

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
from build_inputs import db_path

ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
AS = {'A_full_constraint': 'A', 'B_no_constraint_aligned': 'B', 'C_no_constraint_no_retry': 'C'}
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
PAIRS = [('A_full_constraint', 'B_no_constraint_aligned'), ('A_full_constraint', 'C_no_constraint_no_retry'),
         ('B_no_constraint_aligned', 'C_no_constraint_no_retry')]
GOLD = json.loads((HERE / 'gold_cache_p5.json').read_text(encoding='utf-8'))
RECS = {json.loads(l)['sample_id']: json.loads(l) for l in (HERE / 'p5_inputs.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()}


def norm(v, d=4):
    if v is None: return ('NULL',)
    if isinstance(v, (int, float)): return ('F', round(float(v), d))
    return ('S', str(v))


def canon(rows, d=4):
    return sorted([tuple(norm(c, d) for c in r) for r in rows], key=repr)


def ym(rows, mode, sid):
    if rows is None: return 0
    g = GOLD[sid]
    if mode == 'exact':
        return 1 if rows == g else 0
    d = 2 if mode == '2dp' else 4
    a, b = canon(rows, d), canon(g, d)
    if a == b: return 1
    if mode == 'unordered': return 0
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
        rows = con.execute(sql).fetchall()
        return rows, None
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'
    finally:
        con.close()


def main():
    per_pair = {}
    reexec_log = []
    trunc_seen = 0
    for run, rd, cf in RUNS:
        cells = {(c['sid'], c['arm']): c for c in json.loads((HERE / cf).read_text(encoding='utf-8'))}
        preds = [json.loads(l) for l in (PROTO / 'runs_p5' / rd / 'predictions.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        sqlmap = {(p['sample_id'], p['arm']): ((p.get('output') or {}).get('generated_sql') or '') for p in preds}
        sids = sorted({k[0] for k in cells})
        # rows per cell (reuse one dict per run)
        rowsmap = {}; okmap = {}
        for (sid, arm), c in cells.items():
            if int(c['u']) != 1: continue
            ep = PROTO / 'runs_p5' / rd / 'exec' / f'{arm}__{sid}.json'
            e = json.loads(ep.read_text(encoding='utf-8'))
            rows = e.get('rows'); nr = e.get('n_rows'); err = e.get('error')
            fl = c.get('flag')
            ok = (rows is not None and err is None and (fl is None or 'TIMEOUT' not in str(fl)))
            if rows is not None and len(rows) == 200 and (nr or 0) > 200:
                trunc_seen += 1
                if nr == len(GOLD[sid]) and fl is None:
                    rec = RECS[sid]
                    dbp = db_path(rec['database_id'], rec.get('benchmark'))
                    r2, err2 = run_sql(dbp, sqlmap[(sid, arm)], 30)
                    if err2 is None and len(r2) == nr:
                        rows = r2
                    reexec_log.append((run, sid, arm, len(r2) if r2 is not None else 'ERR', err2))
            rowsmap[(sid, arm)] = rows
            okmap[(sid, arm)] = ok
        # compute labels
        for (a, b) in PAIRS:
            pn = AS[a] + '-' + AS[b]
            modes = {}
            for mode in ['perm6', 'unordered', 'exact', '2dp']:
                states = []
                for s in sids:
                    ua = int(cells[(s, a)]['u']); ub = int(cells[(s, b)]['u'])
                    ya = ym(rowsmap.get((s, a)), mode, s) if (ua and okmap.get((s, a))) else 0
                    yb = ym(rowsmap.get((s, b)), mode, s) if (ub and okmap.get((s, b))) else 0
                    states.append((ua, ya, ub, yb))
                lo, hi = bounds(states)
                modes[mode] = [sign(lo, hi), lo, hi]
            per_pair[f'{run}|{pn}'] = modes
    # analyze changes
    changed = []; signflip = []; zero2nz = []; nz2zero = []
    for k, m in per_pair.items():
        s0 = m['perm6'][0]
        alts = {mo: m[mo][0] for mo in ['unordered', 'exact', '2dp']}
        diff = [mo for mo, s in alts.items() if s != s0]
        if diff:
            changed.append((k, s0, alts))
            if s0 in '+-' and any(alts[mo] == ('-' if s0 == '+' else '+') for mo in diff):
                signflip.append((k, s0, alts, [mo for mo in diff if alts[mo] == ('-' if s0 == '+' else '+')]))
            if s0 == '0' and any(alts[mo] in '+-' for mo in diff):
                zero2nz.append((k, alts))
            if s0 in '+-' and any(alts[mo] == '0' for mo in diff):
                nz2zero.append((k, s0, alts))
    # compare with audit json
    aj = json.loads((HERE / '_audit_truncation_comparator.json').read_text(encoding='utf-8'))
    ap = {f"{x['run']}|{x['pair']}": x['corrected'] for x in aj['comparator_corrected']['per_pair']}
    mism = 0
    for k, m in per_pair.items():
        for mo in ['perm6', 'unordered', 'exact', '2dp']:
            exp = ap[k][mo]
            got = m[mo]
            if exp[0] != got[0] or int(exp[1]) != got[1] or int(exp[2]) != got[2]:
                mism += 1
                if mism < 8: print('CMP MISMATCH', k, mo, 'audit', exp, 'recomp', got)
    print('truncated seen:', trunc_seen, 'reexec:', len(reexec_log))
    for r in reexec_log:
        if r[4] is not None:
            print('  reexec err', r)
    print('mismatches vs audit json:', mism)
    print('changed pairs:', len(changed), sorted(k for k, _, _ in changed))
    print('strict sign reversals:', len(signflip), signflip)
    print('0->nonzero:', len(zero2nz), zero2nz)
    print('nonzero->0:', len(nz2zero), nz2zero)
    out = {'per_pair': per_pair, 'changed': changed, 'signflip': signflip,
           'zero_to_nonzero': zero2nz, 'nonzero_to_zero': nz2zero,
           'reexec_log': reexec_log, 'mismatch_vs_audit': mism}
    (HERE / '_final_comparator_verification.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
