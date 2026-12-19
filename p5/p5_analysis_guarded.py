# -*- coding: utf-8 -*-
"""带 SQL 执行时间上限的 P5 分析包装器。

背景：metrics_v2.execute 只设了 SQLite 锁等待 timeout，没有语句执行上限；
全帧 540 格中个别生成 SQL 可能产生病态笛卡尔积，使分析进程长时间不返回。
本包装器给每条 SQL 加 progress handler 墙钟上限（默认 30s），超时按
execution_error 处理（Y=0），并单独列出超时格，不改变 U/EX 的定义。
"""
import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

import metrics_v2 as M
import p5_analysis as A

_ORIG_EXECUTE = M.execute


def make_guarded(limit_s):
    def guarded(path, sql):
        if not sql or not str(sql).strip():
            return None, 'empty_sql'
        con = sqlite3.connect(str(path), timeout=M.TIMEOUT)
        t0 = time.monotonic()

        def _handler():
            return 1 if (time.monotonic() - t0) > limit_s else 0

        con.set_progress_handler(_handler, 200000)
        try:
            cur = con.execute(sql)
            rows = cur.fetchall()
            return rows, None
        except Exception as e:
            if 'interrupted' in str(e).lower():
                return None, f'TIMEOUT_EXEC_{limit_s}s'
            return None, f'{type(e).__name__}: {e}'
        finally:
            con.close()
    return guarded


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--inputs', default=str(HERE / 'p5_inputs.jsonl'))
    ap.add_argument('--out', default=None)
    ap.add_argument('--sql-timeout', type=int, default=30)
    args = ap.parse_args()

    recs = [json.loads(l) for l in open(args.inputs, encoding='utf-8') if l.strip()]
    rd = Path(args.run_dir)
    man = json.loads((rd / 'run_manifest.json').read_text(encoding='utf-8'))
    preds = [json.loads(l) for l in open(rd / 'predictions.jsonl', encoding='utf-8') if l.strip()]

    M.execute = make_guarded(args.sql_timeout)

    t0 = time.time()
    res = A.evaluate(preds, recs)
    elapsed = round(time.time() - t0, 1)

    # 单独找出执行超时的格
    by_sid = {r['sample_id']: r for r in recs}
    from build_inputs import db_path
    timeouts = []
    for p in preds:
        if int(p['usability']) != 1:
            continue
        sid, arm = p['sample_id'], p['arm']
        rec = by_sid[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        gen_sql = (p.get('output') or {}).get('generated_sql') or ''
        rows, err = M.execute(dbp, gen_sql)
        if err and err.startswith('TIMEOUT_EXEC'):
            timeouts.append({'sample_id': sid, 'arm': arm, 'error': err})
    # 金标 SQL 也复核一遍是否被超时截断
    gold_timeouts = []
    for sid, rec in by_sid.items():
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        rows, err = M.execute(dbp, rec['gold_sql'])
        if err and err.startswith('TIMEOUT_EXEC'):
            gold_timeouts.append({'sample_id': sid, 'error': err})

    out = {'model': man['model'], 'run_dir': str(rd), **{k: v for k, v in res.items() if k != 'cells'},
           'sql_timeout_seconds': args.sql_timeout,
           'analysis_elapsed_s': elapsed,
           'generated_sql_timeouts': timeouts,
           'gold_sql_timeouts': gold_timeouts}
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"=== {man['run_id']} ({man['model']}) elapsed={elapsed}s timeout={args.sql_timeout}s ===")
    for arm in A.ARMS:
        a = res['arms'][arm]
        print(f"{arm}: U={a['usable']}/{a['n']} EX={a['EX_tasks']}/{a['n']} ({a['EX']:.4f})")
    for k, v in res['pairs'].items():
        print(k, 'C/D/E/Z=', v['C_both_usable'], v['D_only_first_usable'], v['E_only_second_usable'],
              v['Z_neither_usable'], 'delta_pp=', v['delta_obs_pp'], 'bounds_pp=', v['bounds_pp'],
              'width_pp=', v['width_pp'], 'verdict=', v['verdict'])
    print('any unusable:', res['n_tasks_any_arm_unusable'], '/', res['n'],
          'patterns:', res['availability_patterns_ABC'])
    print('generated SQL timeouts:', len(timeouts), timeouts)
    print('gold SQL timeouts:', len(gold_timeouts), gold_timeouts)


if __name__ == '__main__':
    main()
