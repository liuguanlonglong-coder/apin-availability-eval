# -*- coding: utf-8 -*-
"""P5 全帧分析（有界版）：与 p5_analysis.py 同定义，但对 SQL 执行加墙钟上限，
并在生成 SQL 行数超过 Gold 行数时短路（必为 DIFFERENT，不再拉取/比较海量行）。

原因：全帧 540 格中有个别生成 SQL 返回海量行（如 v2_186d9482d71d A 臂 >5.5 万行），
原 evaluate 会 fetchall 并对百万行做列置换比较，导致分析进程 CPU/内存卡死。
本脚本只做"有界化"，不改变 U / Y / EX 定义：
  - 生成 SQL 超时 → agreement='EXEC_ERROR'，Y=0（与执行报错同处理）；
  - 生成 SQL 行数 > Gold 行数 → agreement='DIFFERENT'，Y=0（等值比较必不成立）；
  - Gold 结果缓存到 p5/gold_cache_p5.json，避免每次重算慢 Gold（82s 那条）。
"""
import argparse
import json
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

import metrics_v2 as M
from build_inputs import db_path
import p5_analysis as A

ARMS = A.ARMS
PAIRS = A.PAIRS


def run_sql(path, sql, limit_s, row_cap=None):
    """执行 SQL；返回 (rows or None, err or None, meta)。row_cap: 超过即短路返回 rows=None, err='__ROW_OVER_CAP__'."""
    if not sql or not str(sql).strip():
        return None, 'empty_sql', {}
    con = sqlite3.connect(str(path), timeout=M.TIMEOUT)
    t0 = time.monotonic()

    def _h():
        return 1 if (time.monotonic() - t0) > limit_s else 0

    con.set_progress_handler(_h, 200000)
    try:
        cur = con.execute(sql)
        if row_cap is None:
            rows = cur.fetchall()
            return rows, None, {'rows': len(rows)}
        rows = []
        while True:
            batch = cur.fetchmany(2000)
            if not batch:
                break
            rows.extend(batch)
            if len(rows) > row_cap:
                return None, '__ROW_OVER_CAP__', {'rows': len(rows), 'capped': True}
        return rows, None, {'rows': len(rows)}
    except Exception as e:
        if 'interrupted' in str(e).lower():
            return None, f'__TIMEOUT_{limit_s}s__', {}
        return None, f'{type(e).__name__}: {e}', {}
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--inputs', default=str(HERE / 'p5_inputs.jsonl'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--gold-timeout', type=int, default=240)
    ap.add_argument('--gen-timeout', type=int, default=20)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--gold-cache', default=str(HERE / 'gold_cache_p5.json'))
    args = ap.parse_args()

    recs = [json.loads(l) for l in open(args.inputs, encoding='utf-8') if l.strip()]
    by_sid = {r['sample_id']: r for r in recs}
    preds = [json.loads(l) for l in open(Path(args.run_dir) / 'predictions.jsonl', encoding='utf-8') if l.strip()]
    n_tasks = len(by_sid)

    # --- 1. Gold 结果（缓存） ---
    cache_path = Path(args.gold_cache)
    gold_cache = json.loads(cache_path.read_text(encoding='utf-8')) if cache_path.exists() else {}
    t0 = time.time()
    done_gold = 0
    for sid, rec in by_sid.items():
        if sid in gold_cache:
            continue
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        tg = time.time()
        rows, err, meta = run_sql(dbp, rec['gold_sql'], args.gold_timeout)
        if err is not None:
            cache_path.write_text(json.dumps(gold_cache, ensure_ascii=False), encoding='utf-8')
            raise RuntimeError(f'gold failed {sid}: {err}')
        gold_cache[sid] = rows
        done_gold += 1
        if time.time() - tg > 2 or done_gold % 20 == 0:
            cache_path.write_text(json.dumps(gold_cache, ensure_ascii=False), encoding='utf-8')
            print(f'  gold {done_gold} {sid} {time.time()-tg:.1f}s', flush=True)
    cache_path.write_text(json.dumps(gold_cache, ensure_ascii=False), encoding='utf-8')
    print(f'gold ready ({len(gold_cache)} tasks) in {time.time()-t0:.1f}s', flush=True)

    # --- 2. 生成 SQL：有界执行 ---
    def eval_pred(p):
        sid, arm = p['sample_id'], p['arm']
        rec = by_sid[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        gold = gold_cache[sid]
        u = int(p['usability'])
        info = {'u': u, 'y': 0, 's': 0, 'agreement': None, 'p2_category': p.get('p2_category'),
                'exec_error': p.get('exec_error'), 'flag': None}
        if u == 1:
            gen_sql = (p.get('output') or {}).get('generated_sql') or ''
            rows, err, meta = run_sql(dbp, gen_sql, args.gen_timeout, row_cap=len(gold))
            if err == '__ROW_OVER_CAP__':
                info['agreement'] = 'DIFFERENT'
                info['flag'] = f'gen_rows_gt_gold({len(gold)})'
            elif err is not None:
                info['agreement'] = 'EXEC_ERROR'
                info['flag'] = err
            else:
                try:
                    agreement, _mode = M.compare(rows, gold)
                except Exception as e:
                    agreement = 'EXEC_ERROR'
                    info['flag'] = f'compare_err:{type(e).__name__}'
                info['agreement'] = agreement
                info['y'] = 1 if agreement == 'EXACT' else 0
                info['s'] = info['u'] * info['y']
        return (sid, arm), info

    t0 = time.time()
    cell = {}
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for k, v in ex.map(eval_pred, preds):
            cell[k] = v
    print(f'generated SQL evaluated in {time.time()-t0:.1f}s', flush=True)

    sids = sorted(by_sid)
    arms = {}
    for arm in ARMS:
        u = sum(cell[(s, arm)]['u'] for s in sids)
        y_cond = sum(cell[(s, arm)]['y'] for s in sids if cell[(s, arm)]['u'] == 1)
        ex_ = sum(cell[(s, arm)]['s'] for s in sids)
        arms[arm] = {'n': n_tasks, 'usable': u, 'U': round(u / n_tasks, 6),
                     'UsableAndCorrect': y_cond, 'EX_tasks': ex_, 'EX': round(ex_ / n_tasks, 6),
                     'p2_category_counts': dict(Counter(cell[(s, arm)]['p2_category'] for s in sids))}
    pairs = {}
    for a, b in PAIRS:
        c = d = e = z = 0
        for s in sids:
            ua, ub = cell[(s, a)]['u'], cell[(s, b)]['u']
            if ua and ub:
                c += 1
            elif ua and not ub:
                d += 1
            elif (not ua) and ub:
                e += 1
            else:
                z += 1
        obs = sum(cell[(s, a)]['s'] for s in sids) - sum(cell[(s, b)]['s'] for s in sids)
        lo_t = obs - (d + z)
        hi_t = obs + (e + z)
        w = d + e + 2 * z
        lo, hi = lo_t / n_tasks, hi_t / n_tasks
        if w == 0:
            verdict = 'POINT-IDENTIFIED'
        elif lo > 0:
            verdict = 'DIRECTION-IDENTIFIED+'
        elif hi < 0:
            verdict = 'DIRECTION-IDENTIFIED-'
        else:
            verdict = 'UNDETERMINED'
        pairs[f'{a}__vs__{b}'] = {'n': n_tasks, 'C_both_usable': c, 'D_only_first_usable': d,
                                  'E_only_second_usable': e, 'Z_neither_usable': z,
                                  'delta_obs_tasks': obs, 'delta_obs_pp': round(obs / n_tasks * 100, 2),
                                  'bounds_tasks': [lo_t, hi_t],
                                  'bounds_pp': [round(lo_t / n_tasks * 100, 2), round(hi_t / n_tasks * 100, 2)],
                                  'width_tasks': w, 'width_pp': round(w / n_tasks * 100, 2), 'verdict': verdict}
    pattern = Counter(''.join('1' if cell[(s, arm)]['u'] else '0' for arm in ARMS) for s in sids)
    any_unusable = sum(1 for s in sids if any(cell[(s, arm)]['u'] == 0 for arm in ARMS))
    groups = {}
    for key in ('benchmark', 'category'):
        g = {}
        vals = sorted({(by_sid[s].get('meta') or {}).get(key) for s in sids}, key=lambda x: str(x))
        for v in vals:
            ss = [s for s in sids if (by_sid[s].get('meta') or {}).get(key) == v]
            if not ss:
                continue
            g[str(v)] = {'n': len(ss), 'U': {arm: round(sum(cell[(s, arm)]['u'] for s in ss) / len(ss), 4) for arm in ARMS}}
        groups[key] = g

    out = {'n': n_tasks, 'arms': arms, 'pairs': pairs, 'availability_patterns_ABC': dict(pattern),
           'n_tasks_any_arm_unusable': any_unusable,
           'share_tasks_any_arm_unusable': round(any_unusable / n_tasks, 4),
           'by_group': groups,
           'flags': {f'{s}|{a}': cell[(s, a)]['flag'] for s in sids for a in ARMS if cell[(s, a)].get('flag')},
           'eval_guards': {'gen_timeout_s': args.gen_timeout, 'gold_timeout_s': args.gold_timeout,
                           'row_cap': 'skip compare when generated rows > gold rows (-> DIFFERENT)'}}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"=== {Path(args.run_dir).name} ===")
    for arm in ARMS:
        a = arms[arm]
        print(f"{arm}: U={a['usable']}/{a['n']} EX={a['EX_tasks']}/{a['n']} ({a['EX']:.4f})")
    for k, v in pairs.items():
        print(k, 'C/D/E/Z=', v['C_both_usable'], v['D_only_first_usable'], v['E_only_second_usable'],
              v['Z_neither_usable'], 'delta_pp=', v['delta_obs_pp'], 'bounds_pp=', v['bounds_pp'],
              'verdict=', v['verdict'])
    print('any unusable:', any_unusable, '/', n_tasks, 'patterns:', dict(pattern))
    fl = out['flags']
    print('flags(total):', len(fl))
    print('timeout flags:', sum(1 for v in fl.values() if 'TIMEOUT' in str(v)))
    print('row-over-gold flags:', sum(1 for v in fl.values() if 'gen_rows_gt_gold' in str(v)))
    print('sample flags:', list(fl.items())[:12])


if __name__ == '__main__':
    main()
