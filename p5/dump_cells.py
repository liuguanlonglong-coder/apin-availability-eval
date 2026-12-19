# -*- coding: utf-8 -*-
"""逐格 dump（与 p5_eval_fast.py 同判定逻辑），供跨重复/跨系统复核用。

用法：
  python p5/dump_cells.py --run-dir runs_p5/<run_id> --out p5/_cells_<tag>.json --workers 8
输出：JSON 数组，每格 {sid, arm, u, y, s, ag, flag}
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

import metrics_v2 as M
from build_inputs import db_path
import p5_analysis as A
from p5_eval_fast import run_sql

ARMS = A.ARMS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--inputs', default='p5/p5_inputs.jsonl')
    ap.add_argument('--gold-cache', default='p5/gold_cache_p5.json')
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--gen-timeout', type=int, default=20)
    args = ap.parse_args()

    recs = [json.loads(l) for l in open(args.inputs, encoding='utf-8') if l.strip()]
    by_sid = {r['sample_id']: r for r in recs}
    gold_cache = json.load(open(args.gold_cache, encoding='utf-8'))
    preds = [json.loads(l) for l in open(Path(args.run_dir) / 'predictions.jsonl', encoding='utf-8') if l.strip()]

    def eval_pred(p):
        sid, arm = p['sample_id'], p['arm']
        rec = by_sid[sid]
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        gold = gold_cache[sid]
        u = int(p['usability'])
        info = {'sid': sid, 'arm': arm, 'u': u, 'y': 0, 's': 0, 'ag': None, 'flag': None,
                'exec_error': p.get('exec_error')}
        if u == 1:
            gen_sql = (p.get('output') or {}).get('generated_sql') or ''
            rows, err, meta = run_sql(dbp, gen_sql, args.gen_timeout, row_cap=len(gold))
            if err == '__ROW_OVER_CAP__':
                info['ag'] = 'DIFFERENT'
                info['flag'] = f'gen_rows_gt_gold({len(gold)})'
            elif err is not None:
                info['ag'] = 'EXEC_ERROR'
                info['flag'] = err
            else:
                try:
                    agreement, _mode = M.compare(rows, gold)
                except Exception as e:
                    agreement = 'EXEC_ERROR'
                    info['flag'] = f'compare_err:{type(e).__name__}'
                info['ag'] = agreement
                info['y'] = 1 if agreement == 'EXACT' else 0
                info['s'] = info['u'] * info['y']
        return info

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        cells = list(ex.map(eval_pred, preds))
    Path(args.out).write_text(json.dumps(cells, ensure_ascii=False), encoding='utf-8')
    print('cells', len(cells), '->', args.out)


if __name__ == '__main__':
    main()
