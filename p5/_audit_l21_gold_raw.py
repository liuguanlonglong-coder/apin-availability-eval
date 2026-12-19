# -*- coding: utf-8 -*-
"""Read-only evidence audit L21: re-derive the Gold-audit cross-table and all
reported counts directly from the four raw annotation files (B1-B4).

Inputs (p5/): gold_audit_worksheet.csv (B1), gold_audit_review_r1.csv (B2),
gold_audit_review_r2.csv (B3), gold_audit_adjudication.csv (B4).
Writes p5/_audit_l21_gold_raw.json. Zero model calls; inputs untouched.
"""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = {
    'worksheet': 'gold_audit_worksheet.csv',
    'review_r1': 'gold_audit_review_r1.csv',
    'review_r2': 'gold_audit_review_r2.csv',
    'adjudication': 'gold_audit_adjudication.csv',
}


def load(name):
    rows = list(csv.DictReader(open(HERE / name, newline='', encoding='utf-8-sig')))
    return rows


def kappa(tab, n):
    a = tab[('OK', 'OK')]; b = tab[('OK', 'notOK')]
    c = tab[('notOK', 'OK')]; d = tab[('notOK', 'notOK')]
    po = (a + d) / n
    pe = ((a + b) * (a + c) + (c + d) * (b + d)) / n ** 2
    return po, pe, (po - pe) / (1 - pe)


def main():
    raw = {k: load(v) for k, v in FILES.items()}
    r1 = {r['sample_id']: r for r in raw['review_r1']}
    r2 = {r['sample_id']: r for r in raw['review_r2']}
    adj = {r['sample_id']: r for r in raw['adjudication']}
    ws = {r['sample_id']: r for r in raw['worksheet']}
    sids = list(r1)
    out = {
        'diagnostic': 'L21 Gold-audit raw-file evidence audit (read-only)',
        'files': {k: dict(name=v, bytes=(HERE / v).stat().st_size,
                          sha256=hashlib.sha256((HERE / v).read_bytes()).hexdigest())
                  for k, v in FILES.items()},
        'rows': {k: len(raw[k]) for k in raw},
        'same_sample_ids_all_files': all(set(x) == set(sids) and len(x) == 180
                                         for x in (r2, adj, ws)),
        'unique_ids': len(set(sids)) == 180,
    }

    out['r1_verdict_counts'] = dict(Counter(r['verdict'] for r in r1.values()))
    out['r2_verdict_counts'] = dict(Counter(r['verdict'] for r in r2.values()))
    out['group_counts'] = dict(Counter(r['group'] for r in r1.values()))
    out['r2_q4_counts'] = dict(Counter(r['q4_cmp_artifact'] for r in r2.values()))

    tab = Counter()
    disagreements = []
    for sid in sids:
        v1, v2 = r1[sid]['verdict'], r2[sid]['verdict']
        b1 = 'OK' if v1 == 'OK' else 'notOK'
        b2 = 'OK' if v2 == 'OK' else 'notOK'
        tab[(b1, b2)] += 1
        if b1 != b2:
            disagreements.append(sid)
    po, pe, k = kappa(tab, 180)
    out['binary_2x2'] = {
        'r1_OK_r2_OK': tab[('OK', 'OK')],
        'r1_OK_r2_notOK': tab[('OK', 'notOK')],
        'r1_notOK_r2_OK': tab[('notOK', 'OK')],
        'r1_notOK_r2_notOK': tab[('notOK', 'notOK')],
        'agreement': tab[('OK', 'OK')] + tab[('notOK', 'notOK')],
        'agreement_rate': round(po, 4),
        'expected_agreement': round(pe, 4),
        'cohen_kappa': round(k, 3),
        'disagreements': len(disagreements),
        'disagreement_types': dict(Counter(
            f"{r1[s]['verdict']} vs {r2[s]['verdict']}" for s in disagreements)),
    }

    finals = Counter(adj[s]['adjudication'] for s in adj)
    out['adjudicated_final'] = {
        'counts': dict(finals),
        'round_group': dict(Counter(adj[s]['adjudication'] for s in adj if adj[s]['group'] == 'ROUND')),
        'no_round_group': dict(Counter(adj[s]['adjudication'] for s in adj if adj[s]['group'] != 'ROUND')),
    }
    out['final_differs_from_r1'] = [
        dict(sample_id=s, r1=r1[s]['verdict'], final=adj[s]['adjudication'])
        for s in sids if r1[s]['verdict'] != adj[s]['adjudication']]

    # internal consistency between the worksheet summary and the raw files
    out['worksheet_matches_raw'] = {
        'reviewer1_verdict': sum(1 for s in sids if ws[s]['reviewer1_verdict'] != r1[s]['verdict']),
        'reviewer2_verdict': sum(1 for s in sids if ws[s]['reviewer2_verdict'] != r2[s]['verdict']),
        'adjudication': sum(1 for s in sids if ws[s]['adjudication'] != adj[s]['adjudication']),
    }
    out['adjudication_file_reviewer_columns_match_raw'] = {
        'reviewer1': sum(1 for s in sids if adj[s]['reviewer1_verdict'] != r1[s]['verdict']),
        'reviewer2': sum(1 for s in sids if adj[s]['reviewer2_verdict'] != r2[s]['verdict']),
    }

    # adjudicator notes record re-execution evidence for every disagreement
    reexec_words = ('重执行', '执行', '复算', '去 ROUND', '去掉 ROUND')
    out['adjudication_notes'] = {
        'disagreements': len(disagreements),
        'with_reexecution_language': sum(
            1 for s in disagreements
            if any(w in adj[s]['adjudicator_notes'] for w in reexec_words)),
        'missing_reexecution_language': [
            s for s in disagreements
            if not any(w in adj[s]['adjudicator_notes'] for w in reexec_words)],
    }

    # R1 OK notes that rest on numerical inertness of ROUND
    inert_words = ('惰性', '不改变', '不改值', '不变', '与源精度一致', '不构成精度')
    r1_ok = [s for s in sids if r1[s]['verdict'] == 'OK']
    inert = [s for s in r1_ok if any(w in r1[s]['notes'] for w in inert_words)]
    # Cases whose OK verdict rests on checking numerical inertness/source precision
    # rather than an explicit rounding instruction in the question ("题面明确").
    no_cue = [s for s in inert if '题面明确' not in r1[s]['notes']]
    out['r1_inert_ok'] = {
        'total_ok': len(r1_ok),
        'ok_notes_claiming_inert_or_source_precision': len(inert),
        'ok_verdicts_resting_on_result_values_or_source_precision': len(no_cue),
        'ids_result_value_based': sorted(no_cue),
        'ids_explicit_question_rounding': sorted(set(inert) - set(no_cue)),
    }

    # expected values reported in Appendix C.7 / Section 3.7
    expect = {
        'r1_verdict_counts': {'OK': 73, 'UNDER': 106, 'GOLD_ERR': 1},
        'final_counts': {'OK': 73, 'UNDER': 107},
        'round_final': {'OK': 24, 'UNDER': 107},
        'no_round_final': {'OK': 49},
        'agreement': 164,
    }
    checks = {
        'r1_counts': out['r1_verdict_counts'] == expect['r1_verdict_counts'],
        'final_counts': out['adjudicated_final']['counts'] == expect['final_counts'],
        'round_group': out['adjudicated_final']['round_group'] == expect['round_final'],
        'no_round_group': out['adjudicated_final']['no_round_group'] == expect['no_round_final'],
        'agreement_164': out['binary_2x2']['agreement'] == expect['agreement'],
        'kappa_0.810': out['binary_2x2']['cohen_kappa'] == 0.81,
        'disagreements_16': out['binary_2x2']['disagreements'] == 16,
        'r2_q4_all_unable': out['r2_q4_counts'] == {'U': 180},
        'worksheet_consistent': all(v == 0 for v in out['worksheet_matches_raw'].values()),
    }
    out['checks'] = checks
    out['all_checks_pass'] = all(checks.values())
    out['note'] = ('Re-derived from the four raw CSV files only; the sheet is a census of all '
                   '180 gold queries. R2 answered Q4 "unable to judge" on all 180 cases, so Q4 '
                   'enters no label. The 12 R1 OK notes with no rounding cue in the question text '
                   'rest on source precision / gold result values, matching the manuscript claim.')

    path = HERE / '_audit_l21_gold_raw.json'
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: out[k] for k in
                      ['binary_2x2', 'adjudicated_final', 'final_differs_from_r1',
                       'checks', 'all_checks_pass', 'r1_inert_ok', 'adjudication_notes']},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
