# -*- coding: utf-8 -*-
"""P5 frame census 分析：U/Y/S、四格、识别界与三态判决（每个系统单独报告）。

  * Y 与 EX 复用冻结 metrics_v2.execute / compare 口径（不改公式）；
  * U = usability（p2_category == valid_sql，P2 冻结口径）；
  * S = U * Y；不可用记 0，不补值；
  * 全帧 180 任务为有限总体：报告精确比例，不做抽样置信区间。
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
import metrics_v2 as M
from build_inputs import db_path

ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
PAIRS = [(ARMS[0], ARMS[1]), (ARMS[0], ARMS[2]), (ARMS[1], ARMS[2])]


def evaluate(preds, recs):
    by_sid = {r['sample_id']: r for r in recs}
    cell = {}
    gold_cache = {}
    for p in preds:
        sid, arm = p['sample_id'], p['arm']
        rec = by_sid[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        if sid not in gold_cache:
            g_rows, g_err = M.execute(dbp, rec['gold_sql'])
            gold_cache[sid] = (g_rows, g_err)
        g_rows, g_err = gold_cache[sid]
        u = int(p['usability'])
        y, agreement = 0, None
        if u == 1:
            gen_sql = (p.get('output') or {}).get('generated_sql') or ''
            g, gerr = M.execute(dbp, gen_sql)
            if gerr is None and g is not None and g_err is None:
                agreement, _mode = M.compare(g, g_rows)
                y = 1 if agreement == 'EXACT' else 0
            else:
                agreement = 'EXEC_ERROR'
        cell[(sid, arm)] = {'u': u, 'y': y, 's': u * y, 'agreement': agreement,
                            'p2_category': p.get('p2_category'), 'exec_error': p.get('exec_error')}
    sids = sorted({p['sample_id'] for p in preds})
    n = len(sids)
    arms = {}
    for arm in ARMS:
        u = sum(cell[(s, arm)]['u'] for s in sids)
        y_cond = sum(cell[(s, arm)]['y'] for s in sids if cell[(s, arm)]['u'] == 1)
        ex = sum(cell[(s, arm)]['s'] for s in sids)
        arms[arm] = {
            'n': n, 'usable': u, 'U': round(u / n, 6),
            'UsableAndCorrect': y_cond,
            'EX_tasks': ex, 'EX': round(ex / n, 6),
            'p2_category_counts': dict(Counter(cell[(s, arm)]['p2_category'] for s in sids)),
        }
    pairs = {}
    for a, b in PAIRS:
        c = d = e = z = 0
        s_a_d = s_b_d = s_a_e = s_b_e = 0
        for s in sids:
            ua, ub = cell[(s, a)]['u'], cell[(s, b)]['u']
            if ua and ub:
                c += 1
            elif ua and not ub:
                d += 1; s_a_d += cell[(s, a)]['s']
            elif (not ua) and ub:
                e += 1; s_b_e += cell[(s, b)]['s']
            else:
                z += 1
        obs_tasks = sum(cell[(s, a)]['s'] for s in sids) - sum(cell[(s, b)]['s'] for s in sids)
        lo_tasks = obs_tasks - (d + z)
        hi_tasks = obs_tasks + (e + z)
        width_tasks = d + e + 2 * z
        lo, hi = lo_tasks / n, hi_tasks / n
        if width_tasks == 0:
            verdict = 'POINT-IDENTIFIED'
        elif lo > 0:
            verdict = 'DIRECTION-IDENTIFIED+'
        elif hi < 0:
            verdict = 'DIRECTION-IDENTIFIED-'
        else:
            verdict = 'UNDETERMINED'
        pairs[f'{a}__vs__{b}'] = {
            'n': n, 'C_both_usable': c, 'D_only_first_usable': d,
            'E_only_second_usable': e, 'Z_neither_usable': z,
            'first_correct_in_D': s_a_d, 'second_correct_in_E': s_b_e,
            'delta_obs_tasks': obs_tasks,
            'delta_obs_pp': round(obs_tasks / n * 100, 2),
            'bounds_tasks': [lo_tasks, hi_tasks],
            'bounds_pp': [round(lo_tasks / n * 100, 2), round(hi_tasks / n * 100, 2)],
            'width_tasks': width_tasks, 'width_pp': round(width_tasks / n * 100, 2),
            'verdict': verdict,
        }
    # 三臂可用性联合模式
    pattern = Counter(''.join('1' if cell[(s, arm)]['u'] else '0' for arm in ARMS) for s in sids)
    # 至少一个臂不可用的任务数
    any_unusable = sum(1 for s in sids if any(cell[(s, arm)]['u'] == 0 for arm in ARMS))
    res = {
        'n': n,
        'arms': arms,
        'pairs': pairs,
        'availability_patterns_ABC': dict(pattern),
        'n_tasks_any_arm_unusable': any_unusable,
        'share_tasks_any_arm_unusable': round(any_unusable / n, 4),
    }
    # 分组（benchmark / category）：仅描述性
    groups = {}
    for key in ('benchmark', 'category'):
        g = {}
        vals = sorted({(by_sid[s].get('meta') or {}).get(key if key == 'category' else 'benchmark')
                       for s in sids}, key=lambda x: str(x))
        for v in vals:
            ss = [s for s in sids if (by_sid[s].get('meta') or {}).get(key if key == 'category' else 'benchmark') == v]
            if not ss:
                continue
            gu = {arm: round(sum(cell[(s, arm)]['u'] for s in ss) / len(ss), 4) for arm in ARMS}
            g[str(v)] = {'n': len(ss), 'U': gu}
        groups[key] = g
    res['by_group'] = groups
    res['cells'] = {f'{s}|{a}': cell[(s, a)] for s in sids for a in ARMS}
    return res


def to_md(run_id, model, results, inputs_note):
    L = []
    L.append(f'# P5 frame census 结果：{run_id}（{model}）\n')
    L.append(f'- 帧：{inputs_note}')
    L.append(f'- n = {results["n"]}（全帧 census）\n')
    L.append('## 1. 各臂可用性与 EX\n')
    L.append('| 臂 | U（可用/任务） | U 比例 | 可用且正确 | EX | 分类计数 |')
    L.append('|---|---:|---:|---:|---:|---|')
    for arm in ARMS:
        a = results['arms'][arm]
        L.append(f'| {arm} | {a["usable"]}/{a["n"]} | {a["U"]:.4f} | {a["UsableAndCorrect"]} | '
                 f'{a["EX_tasks"]}/{a["n"]} = {a["EX"]:.4f} | {a["p2_category_counts"]} |')
    L.append('\n## 2. 两两比较：四格与识别界\n')
    L.append('| 比较 | C 双可用 | D 仅前者 | E 仅后者 | Z 双不可用 | Δobs（任务/pp） | 识别界（任务/pp） | 宽度（pp） | 三态 |')
    L.append('|---|---:|---:|---:|---:|---|---|---|---|')
    for k, v in results['pairs'].items():
        a, b = k.split('__vs__')
        L.append(f'| {a[0]}−{b[0]} | {v["C_both_usable"]} | {v["D_only_first_usable"]} | '
                 f'{v["E_only_second_usable"]} | {v["Z_neither_usable"]} | '
                 f'{v["delta_obs_tasks"]:+d} / {v["delta_obs_pp"]:+.2f} | '
                 f'[{v["bounds_tasks"][0]:+d},{v["bounds_tasks"][1]:+d}] / '
                 f'[{v["bounds_pp"][0]:+.2f},{v["bounds_pp"][1]:+.2f}] | {v["width_pp"]:.2f} | {v["verdict"]} |')
    L.append('\n## 3. 可用性模式（A,B,C 三位：1=可用）\n')
    L.append('| 模式 | 任务数 | 占比 |')
    L.append('|---|---:|---:|')
    for k, v in sorted(results['availability_patterns_ABC'].items(), key=lambda x: -x[1]):
        L.append(f'| {k} | {v} | {v/results["n"]:.4f} |')
    L.append(f'\n至少一个臂不可用的任务：{results["n_tasks_any_arm_unusable"]}/{results["n"]} = '
             f'{results["share_tasks_any_arm_unusable"]:.4f}\n')
    L.append('## 4. 分组（描述性）\n')
    for key, g in results['by_group'].items():
        L.append(f'### by {key}\n')
        L.append('| 组 | n | U_A | U_B | U_C |')
        L.append('|---|---:|---:|---:|---:|')
        for v, d in g.items():
            L.append(f'| {v} | {d["n"]} | {d["U"][ARMS[0]]:.4f} | {d["U"][ARMS[1]]:.4f} | {d["U"][ARMS[2]]:.4f} |')
        L.append('')
    L.append('\n*注：全帧 census，无抽样；不对组间差异做显著性检验；不声称可外推到 HARE 之外。*')
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', nargs='+', required=True)
    ap.add_argument('--inputs', default=str(HERE / 'p5_inputs.jsonl'))
    ap.add_argument('--out', default=None)
    args = ap.parse_args()
    recs = [json.loads(l) for l in open(args.inputs, encoding='utf-8') if l.strip()]
    out = {}
    for rd in args.run_dir:
        rd = Path(rd)
        man = json.loads((rd / 'run_manifest.json').read_text(encoding='utf-8'))
        preds = [json.loads(l) for l in open(rd / 'predictions.jsonl', encoding='utf-8') if l.strip()]
        res = evaluate(preds, recs)
        out[man['run_id']] = {'model': man['model'], 'run_dir': str(rd), **res}
        md = to_md(man['run_id'], man['model'], res,
                   f'HARE full_test 多源 SQLite 帧（n={len(recs)}；全帧）')
        (rd / 'p5_analysis.md').write_text(md, encoding='utf-8')
        slim = {k: v for k, v in out[man['run_id']].items() if k != 'cells'}
        (rd / 'p5_analysis.json').write_text(json.dumps(slim, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\n=== {man["run_id"]} ({man["model"]}) ===')
        for arm in ARMS:
            a = res['arms'][arm]
            print(f'{arm}: U={a["usable"]}/{a["n"]} EX={a["EX_tasks"]}/{a["n"]}')
        for k, v in res['pairs'].items():
            print(k, 'C/D/E/Z=', v['C_both_usable'], v['D_only_first_usable'],
                  v['E_only_second_usable'], v['Z_neither_usable'],
                  'bounds_pp=', v['bounds_pp'], 'verdict=', v['verdict'])
        print('any unusable:', res['n_tasks_any_arm_unusable'], '/', res['n'])
        print('patterns:', res['availability_patterns_ABC'])
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
