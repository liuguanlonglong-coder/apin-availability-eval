# -*- coding: utf-8 -*-
"""
实验二 指标计算器（单一实现，M0-M3 共用同一套口径）
用法：
  python metrics.py --predictions preds.jsonl --out metrics.json [--gold-constraints]
预测文件每行：
  {"sample_id": "...", "method": "M0|M1|M2|M3", "output": {<m3_output schema>}, "run_id": "..."}
  也接受扁平写法：{"sample_id","method","decision","generated_sql", "composition_plan": [...]}
"""
import json
import argparse
import sqlite3
import itertools
from pathlib import Path

from constraint_check import load_specs, check
from build_inputs import db_path

ROOT = Path('D:/临科/论文投稿')
PROTO = ROOT / 'exp2_protocol'
TIMEOUT = 60


# ---------------- 结果集规范化与比较 ----------------
def _norm_cell(v):
    if v is None:
        return ('NULL',)
    if isinstance(v, float):
        return ('F', round(v, 4))
    if isinstance(v, int):
        return ('F', round(float(v), 4))
    return ('S', str(v))


def execute(path, sql):
    if not sql or not str(sql).strip():
        return None, 'empty_sql'
    con = sqlite3.connect(str(path), timeout=TIMEOUT)
    try:
        cur = con.execute(sql)
        rows = cur.fetchall()
        return rows, None
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'
    finally:
        con.close()


def canon(rows):
    return sorted([tuple(_norm_cell(c) for c in r) for r in rows], key=lambda x: repr(x))


def compare(gen_rows, gold_rows, max_perm_width=6):
    """返回 (agreement, mode)。agreement ∈ EXACT / ROWCOUNT_ONLY / DIFFERENT"""
    if gen_rows is None or gold_rows is None:
        return 'DIFFERENT', 'execution_error'
    g, t = canon(gen_rows), canon(gold_rows)
    if g == t:
        return 'EXACT', 'exact'
    # 列置换容忍：仅在列数相同且宽度不超过上限时尝试
    wg = len(gen_rows[0]) if gen_rows else 0
    wt = len(gold_rows[0]) if gold_rows else 0
    if wg == wt and 0 < wg <= max_perm_width:
        for perm in itertools.permutations(range(wg)):
            if perm == tuple(range(wg)):
                continue
            alt = sorted([tuple(_norm_cell(r[i]) for i in perm) for r in gen_rows],
                         key=lambda x: repr(x))
            if alt == t:
                return 'EXACT', f'column_permutation{list(perm)}'
    if len(gen_rows) == len(gold_rows):
        return 'ROWCOUNT_ONLY', 'rowcount_only'
    return 'DIFFERENT', 'different'


# ---------------- CPA ----------------
CLAUSE_FAMILY_LOCAL = {
    'where': 'filter', 'having': 'filter', 'time': 'filter', 'parameter': 'filter',
    'group': 'aggregation', 'group_by': 'aggregation', 'window': 'aggregation',
    'select': 'projection',
    'join': 'structure', 'from': 'structure', 'cte': 'structure', 'subquery': 'structure',
    'order': 'ordering', 'limit': 'ordering', 'question': 'spec',
}


def fam(clause):
    c = (clause or '').lower().replace(' ', '_')
    return CLAUSE_FAMILY_LOCAL.get(c, 'other')


def plan_accuracy(pred_plan, gold_steps):
    """元素级匹配：同 source_id 且 family 一致（gold family 为 other 时要求 clause 相同）"""
    preds = []
    for p in pred_plan or []:
        preds.append({'source_id': p.get('source_id'), 'family': fam(p.get('clause'))})
    golds = [{'source_id': g.get('source_id'), 'family': g.get('family') or fam(g.get('clause'))}
             for g in gold_steps]
    used = set()
    tp = 0
    for p in preds:
        for i, g in enumerate(golds):
            if i in used:
                continue
            if p['source_id'] == g['source_id'] and p['family'] == g['family']:
                used.add(i)
                tp += 1
                break
    prec = tp / len(preds) if preds else 0.0
    rec = tp / len(golds) if golds else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    exact = 1 if (len(preds) == len(golds) and tp == len(golds)) else 0
    return {'plan_precision': round(prec, 4), 'plan_recall': round(rec, 4),
            'plan_f1': round(f1, 4), 'plan_exact': exact,
            'n_pred_steps': len(preds), 'n_gold_steps': len(golds)}


# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--predictions', required=True)
    ap.add_argument('--out', default=str(PROTO / 'metrics.json'))
    ap.add_argument('--inputs', default=str(PROTO / 'exp2_inputs.jsonl'))
    args = ap.parse_args()

    recs = {json.loads(l)['sample_id']: json.loads(l)
            for l in open(args.inputs, encoding='utf-8')}
    gold_plans = json.loads((PROTO / 'gold_plans.json').read_text(encoding='utf-8'))
    labels = json.loads((PROTO / 'labels.json').read_text(encoding='utf-8'))
    specs = load_specs()

    preds = [json.loads(l) for l in open(args.predictions, encoding='utf-8')]
    per = []
    for p in preds:
        sid, method = p['sample_id'], p['method']
        rec = recs[sid]
        out = p.get('output') or p
        gen_sql = out.get('generated_sql') or p.get('generated_sql') or ''
        decision = out.get('decision') or p.get('decision') or 'UNDECIDABLE'

        path = db_path(rec['database_id'], rec.get('benchmark'))
        gen_rows, gen_err = execute(path, gen_sql)
        gold_rows, gold_err = execute(path, rec['gold_sql'])
        agreement, mode = compare(gen_rows, gold_rows)
        ex = 1 if (agreement == 'EXACT' and gen_err is None) else 0

        # CVR（仅 A 类有规格）
        cvr = None
        undetermined = None
        if sid in specs:
            c = check(gen_sql, specs[sid])
            cvr = 1 if c['violated'] else 0
            undetermined = 1 if c['undetermined'] else 0

        plan = plan_accuracy(out.get('composition_plan'), gold_plans[sid]['gold_steps'])

        conflicts = out.get('conflicts') or []
        compat_bad = any(not d.get('compatible', True)
                         for d in (out.get('compatibility_decisions') or []))
        conflict_pred = 1 if (conflicts or compat_bad) else 0

        per.append({
            'sample_id': sid, 'method': method, 'database_id': rec['database_id'],
            'protected_constraint': int(labels[sid]['protected_constraint']),
            'decision': decision, 'ex': ex, 'agreement': agreement, 'match_mode': mode,
            'exec_error': gen_err, 'gold_exec_error': gold_err,
            'cvr': cvr, 'cvr_undetermined': undetermined,
            'conflict_pred': conflict_pred,
            'n_constraints': len(out.get('semantic_constraints') or []),
            'n_evidence_units': len(out.get('evidence_units') or []),
            **plan,
        })

    # 聚合
    by_method = {}
    for m in sorted({x['method'] for x in per}):
        rows = [x for x in per if x['method'] == m]
        n = len(rows)
        accepted = [x for x in rows if x['decision'] == 'ACCEPT' and x['ex'] is not None]
        acc_rows = [x for x in rows if x['decision'] == 'ACCEPT']
        cvr_rows = [x for x in rows if x['cvr'] is not None]
        pos = [x for x in rows if x['protected_constraint'] == 1]
        neg = [x for x in rows if x['protected_constraint'] == 0]
        tp = sum(1 for x in pos if x['conflict_pred'] == 1)
        fp = sum(1 for x in neg if x['conflict_pred'] == 1)

        by_method[m] = {
            'n': n,
            'EX': round(sum(x['ex'] for x in rows) / n, 4) if n else 0,
            'ResultAgreement_EXACT': round(sum(1 for x in rows if x['agreement'] == 'EXACT') / n, 4) if n else 0,
            'ResultAgreement_ROWCOUNT_ONLY': sum(1 for x in rows if x['agreement'] == 'ROWCOUNT_ONLY'),
            'CVR_mean': round(sum(x['cvr'] for x in cvr_rows) / len(cvr_rows), 4) if cvr_rows else None,
            'CVR_n': len(cvr_rows),
            'CVR_undetermined': sum(x['cvr_undetermined'] or 0 for x in cvr_rows),
            'plan_f1_mean': round(sum(x['plan_f1'] for x in rows) / n, 4) if n else 0,
            'plan_exact_rate': round(sum(x['plan_exact'] for x in rows) / n, 4) if n else 0,
            'conflict_precision': round(tp / (tp + fp), 4) if (tp + fp) else None,
            'conflict_recall': round(tp / len(pos), 4) if pos else None,
            'conflict_tp': tp, 'conflict_fp': fp, 'n_pos': len(pos), 'n_neg': len(neg),
            'Coverage': round(len(acc_rows) / n, 4) if n else 0,
            'SelectiveRisk': round(sum(1 for x in acc_rows if x['ex'] == 0) / len(acc_rows), 4)
            if acc_rows else None,
            'AbstentionRate': round(sum(1 for x in rows if x['decision'] != 'ACCEPT') / n, 4) if n else 0,
            'n_constraints_mean': round(sum(x['n_constraints'] for x in rows) / n, 4) if n else 0,
            'accept_on_C': None,
        }
        c_rows = [x for x in rows if x['protected_constraint'] == 0]
        if c_rows:
            by_method[m]['accept_on_C'] = round(
                sum(1 for x in c_rows if x['decision'] == 'ACCEPT') / len(c_rows), 4)

    result = {'by_method': by_method, 'per_sample': per,
              'n_predictions': len(per),
              'predictions_file': args.predictions}
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f'{"method":7s} {"EX":7s} {"CVR":7s} {"planF1":7s} {"confP":7s} {"confR":7s} '
          f'{"Cov":7s} {"SelRisk":8s} {"Abstain":8s}')
    for m, v in by_method.items():
        fmt = lambda x: '  -    ' if x is None else f'{x:<7.4f}'
        print(f'{m:7s} {v["EX"]:<7.4f} {fmt(v["CVR_mean"])} {v["plan_f1_mean"]:<7.4f} '
              f'{fmt(v["conflict_precision"])} {fmt(v["conflict_recall"])} '
              f'{v["Coverage"]:<7.4f} {fmt(v["SelectiveRisk"])} {v["AbstentionRate"]:<8.4f}')
    print(f'\n写入 {args.out}')


if __name__ == '__main__':
    main()
