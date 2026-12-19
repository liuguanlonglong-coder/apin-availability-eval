# -*- coding: utf-8 -*-
"""Independent verification of the availability-reclassification sensitivity radius rho.

Design goals (responds to review 2026-12-17):
- Does NOT import `_probe_radius*` and does NOT use any closed-form increment table.
- Every single-cell effect is measured by mutating the full state vector and
  recomputing C/D/E/Z and (lo, hi) from scratch.
- Minimality: exhaustive full-recompute enumeration of all 1-flip and 2-flip
  subsets for every direction pair; for rho > 2, additivity of the bound over
  cells is validated on random subsets, so with every measured single-flip
  effect being 0/-1 on lo (or 0/+1 on hi) no k < rho flips can lose the claim;
  and a witness of size exactly rho is checked by full recompute.
- Empirical attainability: the witness is also constructed from actually
  observed U -> U' flipped cells (execution-fail flags at U=1), not from
  hypothetical cells.
Read-only; writes only p5/_probe_radius_independent.json.
"""
import json, os, random, itertools, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RUNS = {
    'S1_r1': ('p5_analysis_flash_01.json', '_cells_s1_run1.json'),
    'S1_r2': ('p5_analysis_flash_rep2.json', '_cells_rep2.json'),
    'S1_r3': ('p5_analysis_flash_rep3.json', '_cells_rep3.json'),
    'NT_r1': ('p5_analysis_flash_nothink_01.json', '_cells_nothink1_v2.json'),
    'NT_r2': ('p5_analysis_flash_nothink_rep2.json', '_cells_nothink2_v2.json'),
    'S2_r1': ('p5_analysis_qwen37plus_01.json', '_cells_qwen_run1.json'),
    'S2_r2': ('p5_analysis_qwen37plus_rep2.json', '_cells_qwen_run2.json'),
    'S3_r1': ('p5_analysis_glm53flash_02.json', '_cells_glm_run1.json'),
    'S3_r2': ('p5_analysis_glm53flash_rep2.json', '_cells_glm_run2.json'),
    'S3_r3': ('p5_analysis_glm53flash_rep3.json', '_cells_glm_run3.json'),
}


def bounds(states):
    """Recompute C/D/E/Z and (lo, hi) from scratch. No incremental shortcut."""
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


def claim(lo, hi):
    return '+' if lo > 0 else ('-' if hi < 0 else '0')


def claim_lost(sign, lo, hi):
    if sign == '+':
        return lo <= 0
    if sign == '-':
        return hi >= 0
    return False


def is_exec_fail(flag):
    s = str(flag or '')
    return bool(s) and not s.startswith('gen_rows_gt_gold')


def flip_state(state, side):
    ua, ya, ub, yb = state
    return (0, ya, ub, yb) if side == 0 else (ua, ya, 0, yb)


def main():
    out = {'pairs': [], 'summary': {}}
    n_bounds_match = 0
    n_pairs = 0
    n_dir = 0
    n_exact_rho = 0
    n_min_ok = 0
    n_real_ok = 0
    n_full_enum_ok = 0
    rng = random.Random(20261217)

    for name, (af, cf) in RUNS.items():
        A = json.load(open(os.path.join(ROOT, 'p5', af), encoding='utf-8'))
        C = json.load(open(os.path.join(ROOT, 'p5', cf), encoding='utf-8'))
        by = collections.defaultdict(dict)
        for c in C:
            by[c['sid']][c['arm']] = c
        flags = A.get('flags') or {}
        sids = sorted(by.keys())
        for pname, p in A['pairs'].items():
            n_pairs += 1
            a, b = pname.split('__vs__')
            states = [(int(by[s][a]['u']), int(by[s][a]['y']),
                       int(by[s][b]['u']), int(by[s][b]['y'])) for s in sids]
            lo0, hi0 = bounds(states)
            fl = p['bounds_tasks']
            match = (lo0 == fl[0] and hi0 == fl[1])
            n_bounds_match += int(match)
            sign = claim(lo0, hi0)
            rec = {'run': name, 'pair': pname.split('__vs__')[1][0], 'pid': pname,
                   'bounds_recomputed': [lo0, hi0], 'bounds_frozen': list(fl),
                   'bounds_match': match, 'sign': sign}

            # candidates: (task_idx, side) where that arm is currently u=1
            cand = []
            for i, s in enumerate(states):
                if s[0]:
                    cand.append((i, 0))
                if s[2]:
                    cand.append((i, 1))

            # measure each single-cell effect by full recompute
            effects = {}
            for (i, side) in cand:
                st2 = list(states)
                st2[i] = flip_state(st2[i], side)
                l2, h2 = bounds(st2)
                effects[(i, side)] = (l2 - lo0, h2 - hi0)
            rec['n_candidates'] = len(cand)
            rec['single_effect_set_lo'] = sorted(set(e[0] for e in effects.values()))
            rec['single_effect_set_hi'] = sorted(set(e[1] for e in effects.values()))

            # additivity check on random subsets (bounds are additive over cells)
            add_ok = True
            for _ in range(300):
                k = rng.randint(1, min(5, len(cand)))
                sub = rng.sample(cand, k)
                st2 = list(states)
                for (i, side) in sub:
                    st2[i] = flip_state(st2[i], side)
                l2, h2 = bounds(st2)
                dl = sum(effects[c][0] for c in sub)
                dh = sum(effects[c][1] for c in sub)
                if (l2, h2) != (lo0 + dl, hi0 + dh):
                    add_ok = False
                    break
            rec['additivity_checked'] = add_ok

            if sign != '0':
                n_dir += 1
                # ---- minimality via measured effects + exhaustive full recompute ----
                if sign == '+':
                    rel = sorted(effects[c][0] for c in cand)  # most negative first
                    rho = lo0
                    if sum(1 for x in rel if x <= -1) < rho:
                        rho = None
                    worst = min(rel)
                    bound_ok = worst >= -1
                else:
                    rel = sorted((effects[c][1] for c in cand), reverse=True)
                    rho = -hi0
                    if sum(1 for x in rel if x >= 1) < rho:
                        rho = None
                    worst = max(rel)
                    bound_ok = worst <= 1
                rec['rho_independent'] = rho
                rec['single_flip_bound_ok'] = bound_ok

                def subset_loses(sub):
                    st2 = list(states)
                    for (i, side) in sub:
                        st2[i] = flip_state(st2[i], side)
                    l2, h2 = bounds(st2)
                    return claim_lost(sign, l2, h2), (l2, h2)

                # exhaustive k=1
                k1_loss = [c for c in cand if subset_loses([c])[0]]
                rec['k1_loss_count'] = len(k1_loss)
                # exhaustive k=2
                k2_loss = 0
                if len(cand) >= 2:
                    for sub in itertools.combinations(cand, 2):
                        if subset_loses(sub)[0]:
                            k2_loss += 1
                rec['k2_loss_count'] = k2_loss
                # witness of size rho from measured reducing cells
                if sign == '+':
                    pick = [c for c in cand if effects[c][0] == -1][:rho] if rho else []
                else:
                    pick = [c for c in cand if effects[c][1] == 1][:rho] if rho else []
                wit_lost, wit_bounds = subset_loses(pick) if pick else (False, (lo0, hi0))
                rec['witness_size'] = len(pick)
                rec['witness_bounds'] = list(wit_bounds)
                rec['witness_loses'] = wit_lost
                rec['witness_is_actual_up_flip'] = False

                # minimality verdict:
                # k=1,2 exhaustively no loss below rho; for rho>2 rely on bound_ok+additivity
                if rho == 1:
                    min_ok = (len(k1_loss) >= 1)
                elif rho == 2:
                    min_ok = (len(k1_loss) == 0 and k2_loss >= 1)
                else:
                    min_ok = (len(k1_loss) == 0 and k2_loss == 0 and bound_ok)
                # if rho could be 0 (base loss) impossible; rho None -> fail
                if rho is None:
                    min_ok = False
                rec['minimality_ok'] = bool(min_ok and wit_lost)
                n_min_ok += int(rec['minimality_ok'])
                rec['rho_known'] = rho

                # ---- empirical attainability from actual U->U' flipped cells ----
                real_cells = []
                for i, s in enumerate(states):
                    sid = sids[i]
                    fa = is_exec_fail(flags.get(f'{sid}|{a}'))
                    fb = is_exec_fail(flags.get(f'{sid}|{b}'))
                    if s[0] and fa:
                        real_cells.append((i, 0))
                    if s[2] and fb:
                        real_cells.append((i, 1))
                rec['n_real_flipped_cells'] = len(real_cells)
                real_eff = {c: effects[c] for c in real_cells}
                if sign == '+':
                    rpick = [c for c in real_cells if real_eff[c][0] == -1]
                else:
                    rpick = [c for c in real_cells if real_eff[c][1] == 1]
                rec['n_real_reducing_cells'] = len(rpick)
                if rho is not None and len(rpick) >= rho:
                    rsub = rpick[:rho]
                    rl, rb = subset_loses(rsub)
                    rec['real_witness_size'] = rho
                    rec['real_witness_bounds'] = list(rb)
                    rec['real_witness_loses'] = rl
                    rec['real_witness_cells'] = [[sids[i], [a, b][side]] for (i, side) in rsub]
                    rec['empirical_attainability'] = bool(rl)
                else:
                    rec['real_witness_size'] = None
                    rec['empirical_attainability'] = False
                n_real_ok += int(rec.get('empirical_attainability', False))
            else:
                rec['rho_independent'] = None
                rec['note'] = 'non-direction (UNDET or POINT0); not in the 14 rho objects'

            if rec.get('witness_loses'):
                n_exact_rho += 1
            n_full_enum_ok += int(rec.get('minimality_ok', False))
            out['pairs'].append(rec)

    out['summary'] = {
        'pairs_total': n_pairs,
        'bounds_match_frozen': n_bounds_match,
        'direction_pairs': n_dir,
        'minimality_ok': n_min_ok,
        'empirical_attainability_ok': n_real_ok,
        'witness_ok': n_exact_rho,
        'note': 'bounds recomputed from scratch from _cells; no increment formulas used',
    }
    dst = os.path.join(ROOT, 'p5', '_probe_radius_independent.json')
    json.dump(out, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print('run    pair  sign  bounds          rho   k1_loss k2_loss witness_ok min_ok real_flips(red)  real_ok')
    for r in out['pairs']:
        if r['sign'] == '0':
            continue
        print(f"{r['run']:6s} {r['pair']:5s} {r['sign']:4s} {str(r['bounds_recomputed']):16s} "
              f"{str(r.get('rho_independent')):4s}  {r.get('k1_loss_count'):5d}  {r.get('k2_loss_count'):6d}  "
              f"{str(r.get('witness_loses')):5s}  {str(r.get('minimality_ok')):5s}  "
              f"{r.get('n_real_flipped_cells'):3d}({r.get('n_real_reducing_cells'):2d})       {r.get('empirical_attainability')}")
    print()
    print('summary:', json.dumps(out['summary'], ensure_ascii=False))
    print('wrote', dst)


if __name__ == '__main__':
    main()
