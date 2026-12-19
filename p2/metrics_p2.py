# -*- coding: utf-8 -*-
"""P2 predictions -> metrics 转换层（不改任何冻结文件）

职责：把 p2_runner 产出的 predictions.jsonl（字段 arm）转成 metrics_v2.py 可直接
消费的格式（字段 method），然后复用【冻结的】 metrics_v2.py 主程序计算 EX/ACSR/
coverage/CVR 等全部指标；结果补齐 arm 字段后供 analysis_p2.py 消费。

口径来源：完全复用 metrics_v2.py。本脚本不复制、不重实现任何指标公式。
arm -> method 映射：
  A_full_constraint       -> M3（约束层适用，M5-A/B 门控开启）
  B_no_constraint_aligned -> M2（无约束层，M5 门控关闭）
  C_no_constraint_no_retry-> M2（无约束层，M5 门控关闭）
保留 arm 字段：analysis_p2.load_metrics_by_arm 优先读 r['arm']。
"""
import argparse
import collections
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))

ARM_TO_METHOD = {
    'A_full_constraint': 'M3',
    'B_no_constraint_aligned': 'M2',
    'C_no_constraint_no_retry': 'M2',
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--predictions', required=True, help='P2 predictions.jsonl')
    ap.add_argument('--out', required=True, help='输出 metrics json（供 analysis_p2）')
    args = ap.parse_args()

    preds = [json.loads(l) for l in Path(args.predictions).read_text(
        encoding='utf-8').splitlines() if l.strip()]
    def _as_dict_list(v):
        """把冻结 metrics_v2 期望的 dict-list 字段规范化：
        去约束层臂(B/C)可能把 compatibility_decisions / semantic_constraints
        输出为字符串列表。这里仅把元素包成 dict，使冻结代码的 .get() 不抛异常；
        不改变字符串内容，也不影响 EX/ACSR 依赖的核心字段。
        该处理只用于让诊断代码跑完，M5 指标对 B/C 仍由 method 门控关闭。
        """
        if not isinstance(v, list):
            return v
        out = []
        for x in v:
            if isinstance(x, dict):
                out.append(x)
            elif isinstance(x, str):
                out.append({'raw': x})
            else:
                out.append({'raw': str(x)})
        return out

    conv = []
    norm_count = 0
    for p in preds:
        arm = p['arm']
        if arm not in ARM_TO_METHOD:
            raise SystemExit(f'未知 arm: {arm}')
        q = dict(p)
        q['method'] = ARM_TO_METHOD[arm]   # 供冻结 metrics_v2 使用
        q['arm'] = arm                      # 供 analysis_p2 分组
        o = q.get('output')
        if isinstance(o, dict):
            o = dict(o)
            for key in ('compatibility_decisions', 'semantic_constraints'):
                orig = o.get(key)
                new = _as_dict_list(orig)
                if new != orig:
                    norm_count += 1
                o[key] = new
            q['output'] = o
        conv.append(q)

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        pfile = td / 'predictions.jsonl'
        pfile.write_text('\n'.join(json.dumps(q, ensure_ascii=False)
                                   for q in conv), encoding='utf-8')
        mfile = td / 'metrics_v2.json'
        cmd = [sys.executable, str(PROTO / 'metrics_v2.py'),
               '--predictions', str(pfile), '--out', str(mfile)]
        r = subprocess.run(cmd, cwd=str(PROTO), capture_output=True, text=True)
        if r.returncode != 0:
            sys.stderr.write(r.stdout + '\n' + r.stderr + '\n')
            raise SystemExit(f'metrics_v2.py 失败 rc={r.returncode}')
        metrics = json.loads(mfile.read_text(encoding='utf-8'))

    # 把 arm 回填到 per_sample（metrics_v2 只输出 method）
    # 同一样本在三臂各有一条；A=M3，B/C=M2 会同 method 撞车。
    # 按 predictions 顺序建立 (sample_id, method) -> arm 队列，并逐行消费：
    # metrics_v2 保序，故第 1 条 M2 对应 B、第 2 条 M2 对应 C。
    # 注意：必须在循环外建队列；循环内重建会导致两条 M2 都被标成 B。
    arm_queues = {}
    for p in preds:
        key = (p['sample_id'], ARM_TO_METHOD[p['arm']])
        arm_queues.setdefault(key, []).append(p['arm'])
    consumed = collections.Counter()
    for row in metrics['per_sample']:
        key = (row['sample_id'], row['method'])
        q = arm_queues.get(key, [])
        idx = consumed[key]
        if idx < len(q):
            row['arm'] = q[idx]
            consumed[key] += 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({
        'n_predictions': len(preds),
        'n_metric_rows': len(metrics['per_sample']),
        'arms': sorted({p['arm'] for p in preds}),
        'formula_source': 'metrics_v2.py (frozen, imported via subprocess)',
        'normalized_diagnostic_fields': norm_count,
        'normalization_note': (
            '仅把 B/C 臂非约束层诊断字段(compatibility_decisions/semantic_constraints)'
            '的字符串元素包成 dict 以兼容冻结代码；内容不变，不影响 EX/ACSR/coverage/CVR，'
            'M5 指标对非约束层臂仍由 method 门控关闭。'),
        'out': str(out),
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
