# -*- coding: utf-8 -*-
"""P2 output-usability gate 计算器（独立执行层）

冻结口径（AM-P2-01 C2 / AM-P2-02 C5）：
  * U_arm = (usability=1 的任务数) / 36，任务级，非调用级、非输出级；
  * usability=1 当且仅当统一 parser 判 category == valid_sql（非空有效 SQL）；
  * parse_failed / empty_sql / undetermined / exec_fail 单列，不并入 U；
  * gate: |U_A - U_B| <= 1/36 才允许把 A-B 差异解释为约束层增量贡献；
  * 该门槛是任务级操作性匹配标准，不是统计学等效性检验（1/36 ≈ 2.78 个百分点）；
  * 无论是否通过，均报告 A/B/C 三臂，并显示 B-C 输出可用性落差。
"""
import json

N_TASKS = 36
TOL = 1 / 36

CATEGORIES = ('valid_sql', 'empty_sql', 'parse_failed', 'undetermined')


def compute_from_predictions(preds):
    """preds: list[dict]，每条含 arm, sample_id, usability, p2_category, exec_error。
    返回逐臂 gate 统计。"""
    by_arm = {}
    for p in preds:
        by_arm.setdefault(p['arm'], {})[p['sample_id']] = p

    out = {}
    for arm, tasks in by_arm.items():
        n = len(tasks)
        cat = {c: 0 for c in CATEGORIES}
        n_usable = 0
        n_exec_fail = 0
        for sid, p in tasks.items():
            c = p.get('p2_category')
            if c in cat:
                cat[c] += 1
            n_usable += 1 if p.get('usability') == 1 else 0
            n_exec_fail += 1 if p.get('exec_error') else 0
        out[arm] = {
            'n_tasks': n,
            'n_usable': n_usable,
            'U': round(n_usable / n, 4) if n else None,
            'category_counts': cat,
            'n_exec_fail': n_exec_fail,
            'exec_fail_rate': round(n_exec_fail / n, 4) if n else None,
        }
    return out


def evaluate_gate(stats):
    """按冻结门槛判定 A/B 输出可用性是否可比；始终并列报告 B/C 落差。"""
    a = stats.get('A_full_constraint', {}).get('U')
    b = stats.get('B_no_constraint_aligned', {}).get('U')
    c = stats.get('C_no_constraint_no_retry', {}).get('U')
    res = {
        'U_A': a, 'U_B': b, 'U_C': c,
        'tolerance': round(TOL, 6),
        'tolerance_note': '1/36 ≈ 2.78 个百分点；任务级操作性匹配标准，不是统计学等效性检验',
        'AB_abs_diff': round(abs(a - b), 4) if (a is not None and b is not None) else None,
        'BC_abs_diff': round(abs(b - c), 4) if (b is not None and c is not None) else None,
    }
    if a is not None and b is not None:
        passed = abs(a - b) <= TOL + 1e-12
        res['gate_pass'] = passed
        res['ab_comparable'] = passed
        res['interpretation'] = (
            '通过：A-B 的 EX 差异可作为当前受控任务集上的约束层增量证据（仍非统计等效、不外推真实项目）'
            if passed else
            '未通过：A-B 差异不得单独归因于约束层，只能报告为「约束层+输出可用性」综合效应，并单列 B-C')
    else:
        res['gate_pass'] = None
        res['ab_comparable'] = None
        res['interpretation'] = '缺少 A 或 B 臂数据，gate 无法判定'
    return res


def write_report(preds, out_path):
    stats = compute_from_predictions(preds)
    gate = evaluate_gate(stats)
    report = {
        'gate_id': 'P2-OUTPUT-USABILITY-GATE',
        'n_tasks_expected': N_TASKS,
        'per_arm': stats,
        'gate': gate,
        'separation_note': (
            '输出可用性 usability 只看是否提取到非空有效 SQL（valid_sql）；'
            '执行成功性 exec_fail 单列，不并入 gate 的测量对象。'
            '若将执行失败纳入 gate，将改变 gate 测量对象，须另行说明——本实现不纳入。'),
    }
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


if __name__ == '__main__':
    # 自检：用探针数据形状验证 gate 判定边界（1/36）
    demo = []
    for arm, n_usable in [('A_full_constraint', 34),
                          ('B_no_constraint_aligned', 33),
                          ('C_no_constraint_no_retry', 25)]:
        for i in range(N_TASKS):
            usable = 1 if i < n_usable else 0
            demo.append({'arm': arm, 'sample_id': f'T{i:02d}',
                         'usability': usable,
                         'p2_category': 'valid_sql' if usable else 'empty_sql',
                         'exec_error': None})
    r = write_report(demo, '/tmp/p2_gate_demo.json')
    print(json.dumps(r['gate'], ensure_ascii=False, indent=2))
