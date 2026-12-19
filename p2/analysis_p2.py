# -*- coding: utf-8 -*-
"""P2 统计分析（预注册口径，独立执行层，不改 EXP2 analysis.py）

统计单位 = 36 个任务（不是 108 个逻辑输出、不是调用数）。

比较地位（写入冻结配置，运行后不得调整）：
  * A vs B —— 唯一主要比较（配对 McNemar 精确检验，EX）
  * B vs C —— 预先登记的次要比较（输出修复机制贡献）
  * A vs C —— 预先登记的综合比较
  * 若对三个比较都报显著性结论，采用 Holm 校正（预先确定，不按结果挑选）

输出（用户 2026-12-14 要求）：
  A/B/C 各组 EX、有效输出率、ACSR、coverage、CVR；
  A/B、B/C、A/C 配对检验；逐任务 A/B/C 组合；失败类型明细。

ACSR/coverage 保护：条件性 ACSR 必须在 coverage 可比时解释；
某组无有效 SQL 会抬高"条件性 ACSR"，不得解释为更好约束保留。
"""
import argparse
import json
import math
from pathlib import Path

ARMS = ('A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry')
PAIRS = [
    ('A_full_constraint', 'B_no_constraint_aligned', 'primary', 'A_vs_B'),
    ('B_no_constraint_aligned', 'C_no_constraint_no_retry', 'secondary', 'B_vs_C'),
    ('A_full_constraint', 'C_no_constraint_no_retry', 'comprehensive', 'A_vs_C'),
]


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def holm(pvals):
    """pvals: list[(key, p)] -> Holm 调整后 p 与是否显著(alpha=0.05)。"""
    order = sorted(pvals, key=lambda kv: kv[1])
    m = len(order)
    adj, out = {}, {}
    running = 0.0
    for i, (k, p) in enumerate(order):
        val = min(1.0, (m - i) * p)
        running = max(running, val)
        adj[k] = round(running, 6)
    for k, p in pvals:
        out[k] = {'p_raw': round(p, 6), 'p_holm': adj[k],
                  'sig_raw_005': p < 0.05, 'sig_holm_005': adj[k] < 0.05}
    return out


def load_metrics_by_arm(metrics_path):
    m = json.loads(Path(metrics_path).read_text(encoding='utf-8'))
    by = {}
    for r in m['per_sample']:
        arm = r.get('arm') or r.get('method')
        by.setdefault(arm, {})[r['sample_id']] = r
    return m, by


def arm_summary(by, gate_stats):
    out = {}
    for arm in ARMS:
        rows = by.get(arm, {})
        n = len(rows)
        ex = sum(1 for r in rows.values() if r.get('ex') == 1)
        # coverage: decision==ACCEPT 的比例（沿用 EXP2）
        acc = [r for r in rows.values() if r.get('decision') == 'ACCEPT']
        coverage = len(acc) / n if n else None
        # 条件性 ACSR：仅在有 spec 的样本上定义；先按非 None 求均值，并标注选择性风险
        acsr_vals = [r['acsr'] for r in rows.values() if r.get('acsr') is not None]
        acsr = sum(acsr_vals) / len(acsr_vals) if acsr_vals else None
        # CVR：样本级 cvr_sample==1 的比例（仅标注样本）
        cvr_vals = [r['cvr_sample'] for r in rows.values() if r.get('cvr_sample') is not None]
        cvr = (sum(1 for v in cvr_vals if v == 1) / len(cvr_vals)) if cvr_vals else None
        g = gate_stats.get(arm, {})
        out[arm] = {
            'n_tasks': n,
            'EX': round(ex / n, 4) if n else None,
            'n_EX': ex,
            'usable_rate': g.get('U'),
            'coverage': round(coverage, 4) if coverage is not None else None,
            'n_accept': len(acc),
            'conditional_ACSR': round(acsr, 4) if acsr is not None else None,
            'n_acsr_evaluable': len(acsr_vals),
            'CVR_sample_pass_rate': round(cvr, 4) if cvr is not None else None,
            'n_cvr_evaluable': len(cvr_vals),
            'gate_category_counts': g.get('category_counts'),
            'n_exec_fail': g.get('n_exec_fail'),
        }
    return out


def pair_compare(by, a, b, status, name):
    sa, sb = by.get(a, {}), by.get(b, {})
    common = sorted(set(sa) & set(sb))
    pairs = [(s, sa[s].get('ex'), sb[s].get('ex')) for s in common]
    # 仅两臂 ex 均有定义且不一致的样本进入 McNemar 非一致格
    disco = [(s, x, y) for s, x, y in pairs
             if x is not None and y is not None and x != y]
    bc = sum(1 for _, x, y in disco if x == 1 and y == 0)  # first 对 second 错
    cc = sum(1 for _, x, y in disco if x == 0 and y == 1)  # first 错 second 对
    p = mcnemar_exact(bc, cc)
    ex_a = sum(1 for _, x, _ in pairs if x == 1) / len(pairs) if pairs else None
    ex_b = sum(1 for _, _, y in pairs if y == 1) / len(pairs) if pairs else None
    return {
        'name': name, 'status': status, 'n_paired': len(pairs),
        'first_arm': a, 'second_arm': b,
        'EX_first': round(ex_a, 4) if ex_a is not None else None,
        'EX_second': round(ex_b, 4) if ex_b is not None else None,
        'delta_EX': round(ex_a - ex_b, 4) if ex_a is not None else None,
        'mcnemar_b_first_only': bc, 'mcnemar_c_second_only': cc,
        'mcnemar_exact_p': round(p, 6),
        'discordant_pairs': [
            {'sample_id': s, a: x, b: y} for s, x, y in disco],
    }


def per_task_combo(by):
    sa, sb, sc = by.get(ARMS[0], {}), by.get(ARMS[1], {}), by.get(ARMS[2], {})
    sids = sorted(set(sa) | set(sb) | set(sc))
    rows = []
    for s in sids:
        rows.append({
            'sample_id': s,
            ARMS[0]: sa.get(s, {}).get('ex'),
            ARMS[1]: sb.get(s, {}).get('ex'),
            ARMS[2]: sc.get(s, {}).get('ex'),
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--metrics', required=True)
    ap.add_argument('--gate', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    m, by = load_metrics_by_arm(args.metrics)
    gate_report = json.loads(Path(args.gate).read_text(encoding='utf-8'))
    gate_stats = gate_report.get('per_arm', {})

    summary = arm_summary(by, gate_stats)
    comps = []
    for a, b, status, name in PAIRS:
        comps.append(pair_compare(by, a, b, status, name))
    raw = [(c['name'], c['mcnemar_exact_p']) for c in comps]
    adj = holm(raw)
    for c in comps:
        c['holm'] = adj[c['name']]

    out = {
        'analysis_id': 'P2-STAT-PLAN-01',
        'n_tasks': 36,
        'unit': 'task(36), not logical outputs',
        'primary_comparison': 'A_vs_B',
        'secondary_comparisons': ['B_vs_C', 'A_vs_C'],
        'multiple_comparison': 'Holm (pre-specified, alpha=0.05)',
        'per_arm': summary,
        'comparisons': comps,
        'per_task_combo': per_task_combo(by),
        'acsr_coverage_guard': (
            '条件性 ACSR 只在 coverage 可比时解释；某臂无有效 SQL 会抬高条件性 ACSR，'
            '不得解释为更好的约束保留。须结合 usable_rate 与 coverage 一起读。'),
        'claim_rule': gate_report.get('gate', {}).get('interpretation'),
        'claim_boundary': (
            'A/B 差异只在 gate 通过时可描述为约束层增量（当前受控任务）；'
            '未观察到不等于证明无作用；P2 正面结果不外推真实项目（P1 外部有效性仍未建立）。'),
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'写入 {args.out}')


if __name__ == '__main__':
    main()
