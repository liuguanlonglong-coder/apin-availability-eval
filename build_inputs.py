# -*- coding: utf-8 -*-
"""
实验二 固定检索输入构建器
作用：把 HARE 样本转成 M0-M3 共用的统一输入记录（JSONL），并派生金标准组合计划。
原则：
  1) M1/M2/M3 读到完全相同的 question / schema / retrieved_sources（含排序）；
  2) 输入中不出现 gold_sql 之外的任何答案性信息（changes / category / reused 全部剔除）；
  3) reused_components 与 source_conditions 由方法自行标注，输入一律置空（防泄漏）；
  4) 干扰源（offered 但未被使用）保留，测量覆盖率门控是否被干扰源误导。
"""
import json
import hashlib
import sqlite3
import csv
from pathlib import Path

ROOT = Path('D:/临科/论文投稿')
HARE = ROOT / 'HARE_raw'
OUT = ROOT / 'exp2_protocol'
SPIDER_DB = ROOT / 'DB_raw/spider_data/database'
BIRD_DB = ROOT / 'DB_raw/bird'

# clause -> family 映射（预注册，用于组合计划比对；不做语义解释以外的扩展）
CLAUSE_FAMILY = {
    'where': 'filter',
    'having': 'filter',
    'group': 'aggregation',
    'group_by': 'aggregation',
    'select': 'projection',
    'join': 'structure',
    'from': 'structure',
    'cte': 'structure',
    'subquery': 'structure',
    'order': 'ordering',
    'limit': 'ordering',
    'window': 'aggregation',
    'question': 'spec',
    'time': 'filter',
    'parameter': 'filter',
}


def db_path(db, benchmark):
    p1 = SPIDER_DB / db / f'{db}.sqlite'
    if p1.exists():
        return p1
    p2 = BIRD_DB / f'{db}.sqlite'
    if p2.exists():
        return p2
    return None


def introspect(path):
    """返回 {tables:{t:{columns:[...],foreign_keys:[...],row_count:n}}}"""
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


def family(clause):
    c = (clause or '').lower().replace(' ', '_')
    return CLAUSE_FAMILY.get(c, 'other')


def main():
    rows = [json.loads(l) for l in open(HARE / 'full_test.jsonl', encoding='utf-8')]
    byid = {r['id']: r for r in rows}

    # 来源 SQL 注册表
    reg = {}
    for r in rows:
        for s in (r.get('sources') or []):
            reg[s['source_id']] = {'question': s.get('question'), 'sql': s.get('sql')}

    # 核心集与类别标签
    aud = list(csv.DictReader(open(ROOT / 'HARE118_语义审计表.csv', encoding='utf-8-sig')))
    cls = {r['sample_id']: r['audit_class'] for r in aud}
    core = [r['sample_id'] for r in aud if r['audit_class'][:2] in ('A-', 'C-')]
    core.sort()

    # schema 缓存
    schemas = {}
    missing_db = []
    for sid in core:
        r = byid[sid]
        db = r['database_id']
        if db in schemas:
            continue
        p = db_path(db, r['benchmark'])
        if p is None:
            missing_db.append(db)
            continue
        schemas[db] = introspect(p)
    if missing_db:
        raise SystemExit(f'缺少数据库: {sorted(set(missing_db))}')

    records = []
    excluded_log = []
    for sid in core:
        r = byid[sid]
        db = r['database_id']
        offered = r.get('offered_source_ids') or list(r['source_ids'])
        srcs = []
        for rank, oid in enumerate(offered, 1):
            item = reg.get(oid)
            if item is None or not item.get('sql'):
                # 保留排序位置，但明确标注无 SQL 文本；M2/M3 同等情况
                srcs.append({
                    'rank': rank, 'source_id': oid, 'source_question': None,
                    'sql': None, 'availability': 'sql_text_missing',
                    'reused_components': [], 'source_conditions': [],
                })
                excluded_log.append({'sample_id': sid, 'source_id': oid,
                                     'issue': 'offered 但 HARE 分发中无 SQL 文本，按空候选保留'})
                continue
            srcs.append({
                'rank': rank, 'source_id': oid,
                'source_question': item['question'],
                'sql': item['sql'],
                'availability': 'ok',
                # 故意留空：由方法自行识别，输入不提供人工预处理的组件/条件
                'reused_components': [], 'source_conditions': [],
            })

        rec = {
            'sample_id': sid,
            'database_id': db,
            'benchmark': r['benchmark'],
            'dialect': r['dialect'],
            'question': r['question'],
            'schema': schemas[db],
            'retrieved_sources': srcs,
            'gold_sql': r['sql'],
            'meta': {
                'split': 'core_pilot' if cls[sid].startswith('A-') else 'core_control',
                'n_offered': len(offered),
                'n_used_by_hare': len(r['source_ids']),
                'contains_distractor': len(offered) > len(r['source_ids']),
                # 以下仅用于事后评价，模型调用时整体剔除
                'withheld_from_model': ['gold_sql', 'meta', 'changes', 'category', 'reused'],
            },
        }
        records.append(rec)

    # 写 JSONL
    out_jsonl = OUT / 'exp2_inputs.jsonl'
    with open(out_jsonl, 'w', encoding='utf-8') as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    sha = hashlib.sha256(out_jsonl.read_bytes()).hexdigest()

    # 派生金标准组合计划（来自 reused + changes，仅供事后 CPA 比对，不进输入）
    gold_plans = {}
    for sid in core:
        r = byid[sid]
        steps = []
        used = set()
        for ch in (r.get('changes') or []):
            rid = ch.get('reuse_id')
            src_id = None
            for ru in (r.get('reused') or []):
                if ru.get('id') == rid:
                    src_id = ru.get('source_id')
                    break
            steps.append({
                'step_id': ch.get('business_rule'),
                'source_id': src_id,
                'clause': ch.get('clause'),
                'family': family(ch.get('clause')),
                'transform_from': (str(ch.get('from')) or '')[:400],
                'transform_to': (str(ch.get('to')) or '')[:400],
            })
            if src_id:
                used.add(src_id)
        gold_plans[sid] = {
            'sample_id': sid,
            'gold_steps': steps,
            'sources_actually_used': sorted(used),
            'sources_offered': list(r.get('offered_source_ids') or r['source_ids']),
            'distractor_sources': [s for s in (r.get('offered_source_ids') or [])
                                   if s not in set(r['source_ids'])],
        }
    (OUT / 'gold_plans.json').write_text(
        json.dumps(gold_plans, ensure_ascii=False, indent=2), encoding='utf-8')

    # 类别标签（评价用）
    labels = {sid: {'audit_class': cls[sid],
                    'protected_constraint': cls[sid].startswith('A-')}
              for sid in core}
    (OUT / 'labels.json').write_text(json.dumps(labels, ensure_ascii=False, indent=2), encoding='utf-8')

    report = {
        'inputs_file': str(out_jsonl),
        'n_records': len(records),
        'sha256_inputs': sha,
        'databases': {db: {'n_tables': len(v['tables'])} for db, v in schemas.items()},
        'n_A': sum(1 for s in core if cls[s].startswith('A-')),
        'n_C': sum(1 for s in core if cls[s].startswith('C-')),
        'n_with_distractor': sum(1 for rec in records if rec['meta']['contains_distractor']),
        'excluded_or_degraded_sources': excluded_log,
        'leakage_control': {
            'model_sees': ['question', 'schema', 'retrieved_sources(rank,source_id,sql,source_question)'],
            'model_never_sees': ['gold_sql', 'changes', 'reused', 'category', 'audit_class',
                                 'gold_steps', 'distractor_sources'],
            'reused_components_policy': '输入一律置空，由方法自行标注',
        },
    }
    (OUT / 'build_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'excluded_or_degraded_sources'},
                     ensure_ascii=False, indent=2))
    print('降级来源:', report['excluded_or_degraded_sources'])


if __name__ == '__main__':
    main()
