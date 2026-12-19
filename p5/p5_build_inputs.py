# -*- coding: utf-8 -*-
"""P5 frame census 输入构建：HARE 多源 SQLite 全帧（N=180）。

规则（事前冻结）：
  * 来源：HARE_raw/full_test.jsonl（1600）；
  * 帧条件：dialect=sqlite、source_ids>=2、DB 在 DB_raw 中存在、
    gold SQL 可在该 SQLite 上无错执行且返回 >=1 行；
  * 不做抽样：满足条件的全部任务进入 census；
  * 输入字段与 P2 完全同构（question/schema/retrieved_sources），
    逐字复用 build_inputs 的 schema introspection 与来源注册逻辑；
  * 不按任何模型表现选择；输出 manifest 冻结 sha256。
"""
import json
import hashlib
import sqlite3
import datetime
from pathlib import Path
from collections import Counter

ROOT = Path('D:/临科/论文投稿')
PROTO = ROOT / 'exp2_protocol'
HARE = ROOT / 'HARE_raw'
OUT = PROTO / 'p5'
SPIDER_DB = ROOT / 'DB_raw/spider_data/database'
BIRD_DB = ROOT / 'DB_raw/bird'


def db_path(db):
    p1 = SPIDER_DB / db / f'{db}.sqlite'
    if p1.exists():
        return p1
    p2 = BIRD_DB / f'{db}.sqlite'
    if p2.exists():
        return p2
    return None


def introspect(path):
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    tables = {}
    names = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for t in names:
        cols = []
        for c in con.execute(f'PRAGMA table_info("{t}")'):
            cols.append({'name': c['name'], 'type': (c['type'] or '').upper(), 'pk': bool(c['pk'])})
        fks = []
        for f in con.execute(f'PRAGMA foreign_key_list("{t}")'):
            fks.append({'from': f['from'], 'to_table': f['table'], 'to_column': f['to']})
        try:
            n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        except Exception:
            n = None
        tables[t] = {'columns': cols, 'foreign_keys': fks, 'row_count': n}
    con.close()
    return {'tables': tables}


def main():
    rows = [json.loads(l) for l in open(HARE / 'full_test.jsonl', encoding='utf-8')]
    byid = {r['id']: r for r in rows}
    reg = {}
    for r in rows:
        for s in (r.get('sources') or []):
            reg[s['source_id']] = {'question': s.get('question'), 'sql': s.get('sql')}

    main_ids = {json.loads(l)['sample_id']
                for l in open(PROTO / 'exp2_inputs.jsonl', encoding='utf-8')}

    ms = [r for r in rows if (r.get('dialect') or '').lower() == 'sqlite'
          and len(r.get('source_ids') or []) >= 2]
    frame, excluded = [], []
    for r in ms:
        sid = r['id']
        p = db_path(r.get('database_id'))
        if p is None:
            excluded.append({'sample_id': sid, 'reason': 'db_not_in_DB_raw',
                             'database_id': r.get('database_id')})
            continue
        sql = (r.get('sql') or '').strip()
        if not sql:
            excluded.append({'sample_id': sid, 'reason': 'empty_gold_sql'})
            continue
        try:
            con = sqlite3.connect(str(p), timeout=60)
            cur = con.execute(sql)
            rows_ = cur.fetchmany(1)
            con.close()
        except Exception as e:
            excluded.append({'sample_id': sid, 'reason': f'gold_sql_error: {type(e).__name__}: {str(e)[:120]}'})
            continue
        if not rows_:
            excluded.append({'sample_id': sid, 'reason': 'gold_sql_zero_rows'})
            continue
        frame.append(r)

    schemas = {}
    records = []
    degraded = []
    for r in frame:
        db = r['database_id']
        if db not in schemas:
            schemas[db] = introspect(db_path(db))
        offered = r.get('offered_source_ids') or list(r['source_ids'])
        srcs = []
        for rank, oid in enumerate(offered, 1):
            item = reg.get(oid)
            if item is None or not item.get('sql'):
                srcs.append({
                    'rank': rank, 'source_id': oid, 'source_question': None,
                    'sql': None, 'availability': 'sql_text_missing',
                    'reused_components': [], 'source_conditions': [],
                })
                degraded.append({'sample_id': r['id'], 'source_id': oid})
                continue
            srcs.append({
                'rank': rank, 'source_id': oid,
                'source_question': item['question'],
                'sql': item['sql'],
                'availability': 'ok',
                'reused_components': [], 'source_conditions': [],
            })
        records.append({
            'sample_id': r['id'],
            'database_id': db,
            'benchmark': r['benchmark'],
            'dialect': r['dialect'],
            'question': r['question'],
            'schema': schemas[db],
            'retrieved_sources': srcs,
            'gold_sql': r['sql'],
            'meta': {
                'split': 'frame_census',
                'in_p2_36': r['id'] in main_ids,
                'category': r.get('category'),
                'benchmark': r.get('benchmark'),
                'database_id': db,
                'n_offered': len(offered),
                'n_used_by_hare': len(r['source_ids']),
                'contains_distractor': len(offered) > len(r['source_ids']),
                'withheld_from_model': ['gold_sql', 'meta', 'changes', 'category', 'reused'],
            },
        })

    records.sort(key=lambda x: hashlib.sha256(x['sample_id'].encode()).hexdigest())
    out_jsonl = OUT / 'p5_inputs.jsonl'
    with open(out_jsonl, 'w', encoding='utf-8') as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')

    manifest = {
        'build_id': 'P5-FRAME-CENSUS-01',
        'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
        'source_pool': 'HARE_raw/full_test.jsonl (1600)',
        'frame_definition': [
            'dialect == sqlite',
            'len(source_ids) >= 2 (multi-source)',
            'database present in DB_raw',
            'gold SQL executes without error and returns >= 1 row',
        ],
        'n_pool': len(rows),
        'n_multi_source_sqlite': len(ms),
        'n_frame': len(records),
        'n_excluded': len(excluded),
        'excluded_reason_counts': dict(Counter(e['reason'].split(':')[0] for e in excluded)),
        'n_in_p2_36': sum(1 for r in records if r['meta']['in_p2_36']),
        'n_new_vs_p2': sum(1 for r in records if not r['meta']['in_p2_36']),
        'benchmark_counts': dict(Counter(r['benchmark'] for r in records)),
        'category_counts': dict(Counter(r['meta']['category'] for r in records)),
        'database_counts': dict(Counter(r['database_id'] for r in records)),
        'n_with_distractor': sum(1 for r in records if r['meta']['contains_distractor']),
        'n_degraded_sources': len(degraded),
        'sha256_inputs': hashlib.sha256(out_jsonl.read_bytes()).hexdigest(),
        'sha256_full_test': hashlib.sha256((HARE / 'full_test.jsonl').read_bytes()).hexdigest(),
        'sha256_exp2_inputs': hashlib.sha256((PROTO / 'exp2_inputs.jsonl').read_bytes()).hexdigest(),
        'note': '全帧 census，无抽样；比例是有限帧精确比例，不做抽样推断。',
    }
    (OUT / 'p5_frame_manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (OUT / 'p5_frame_excluded.json').write_text(
        json.dumps(excluded, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in manifest.items() if k not in ('category_counts', 'database_counts')},
                     ensure_ascii=False, indent=2))
    print('categories:', manifest['category_counts'])
    print('databases:', manifest['database_counts'])
    print('written:', out_jsonl)


if __name__ == '__main__':
    main()
