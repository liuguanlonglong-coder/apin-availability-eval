# -*- coding: utf-8 -*-
"""
实验二 提示构造器（M0-M3）
公平性设计：
  * M1/M2/M3 的"载荷"（question + schema + retrieved_sources）由同一函数生成，
    并计算 payload_sha256；三者必须逐字节相同（fairness_check.py 校验）。
  * 三者共用同一输出 JSON 骨架；差异只在 method instruction 段落。
  * 记录 est_tokens，并检查 M2 vs M3 的 Δtokens / 全长 <= 10%。
"""
import json
import hashlib
import math

CHARS_PER_TOKEN = 3.5


def est_tokens(text):
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


BASE_SYSTEM = """你是严格的 SQL 生成器。禁止输出任何解释性文字。
只输出一个 JSON 对象，不要 markdown 代码块，不要前后缀。
数据库方言：{dialect}。只允许使用给定 schema 中出现的表和列，不得臆造。
"""

# S1-S4 骨架字段：M2 与 M3 共有，逐字节同构。差异只在 S5-C 约束层（M3 独有）。
OUTPUT_SPEC_CORE = (
    '  "requirements": [{"req_id": "Q1", "description": "", "blocking": true}],\n'
    '  "evidence_units": [{"unit_id": "", "source_id": "", "fragment": "", "covers": ["Q1"], "reuse_reason": ""}],\n'
    '  "coverage": {"requirements": ["Q1"], "covered": ["Q1"], "uncovered": []},\n'
    '  "composition_plan": [{"step": 1, "source_id": "", "clause": "", "action": ""}],\n'
    '  "decision": "ACCEPT",\n'
    '  "generated_sql": ""'
)

OUTPUT_SPEC_CONSTRAINT = (
    '  "semantic_constraints": [{"constraint_id": "", "type": "", "statement": "", "from_source": "", "origin": ""}],\n'
    '  "constraint_dependencies": [{"from": "", "to": "", "relation": ""}],\n'
    '  "compatibility_decisions": [{"constraint_ids": [], "compatible": true, "reason": ""}],\n'
    '  "conflicts": [{"conflict_id": "", "type": "", "sources": [], "description": ""}]'
)

OUTPUT_SPEC_NOTES = """说明：
- requirements：把目标问题拆成可独立验证的原子需求；blocking=true 表示不满足就无法完成查询。
- evidence_units：每条只描述"某个来源中的一段可复用 SQL 片段（fragment 抄写原文）"，covers 填写它服务哪些 req_id。
- coverage：requirements 列出全部 req_id；covered 与 uncovered 必须是 requirements 的划分（每个 req_id 只在一边出现）。
- composition_plan：组合步骤，clause 取 select / from / join / where / group / order 之一。
- decision：ACCEPT / REJECT / UNDECIDABLE。证据不足以完成目标时置 UNDECIDABLE 并不输出 SQL。
- type 取值限定：R0_simple / R1_entity_key / R2_join_cardinality / R3_aggregation_grain /
  R4_filter_scope / R5_time_window / R6_metric_definition / OTHER。
"""

OUTPUT_SPEC_MIN = """输出 JSON 必须包含以下键：
{"decision": "ACCEPT", "generated_sql": ""}
decision 取值限定：ACCEPT / REJECT / UNDECIDABLE。
"""


def render_schema(schema):
    lines = []
    for t, info in schema['tables'].items():
        cols = ', '.join(f"{c['name']} {c['type']}{' PK' if c.get('pk') else ''}"
                         for c in info['columns'])
        lines.append(f'- {t}({cols})')
        for fk in (info.get('foreign_keys') or []):
            lines.append(f'    FK {t}.{fk["from"]} -> {fk["to_table"]}.{fk["to_column"]}')
    return '\n'.join(lines)


def render_sources(sources):
    lines = []
    for s in sources:
        head = f"[{s['rank']}] source_id={s['source_id']}"
        if s.get('availability') != 'ok' or not s.get('sql'):
            lines.append(head + '  -- 该候选在检索结果中无 SQL 文本')
            continue
        lines.append(head)
        if s.get('source_question'):
            lines.append(f'  question: {s["source_question"]}')
        lines.append('  sql: ' + ' '.join((s['sql'] or '').split()))
    return '\n'.join(lines)


def build_payload(record):
    """M1/M2/M3 共用的载荷（不含任何方法指令）"""
    parts = [
        '## 数据库 schema',
        render_schema(record['schema']),
        '',
        '## 目标问题',
        record['question'].strip(),
    ]
    if record.get('retrieved_sources'):
        parts += ['', '## 检索到的历史 SQL 来源（按检索排序，可能包含与本题无关的来源）',
                  render_sources(record['retrieved_sources'])]
    payload = '\n'.join(parts)
    return payload, sha(payload)


# --- S1-S4：M2 与 M3 逐字相同的骨架（MEM-SQL-style 共同能力）---
SHARED_STEPS = """## 步骤（必须按序完成，并把每步结果写进 JSON）
S1 需求分解：把目标问题拆成可独立验证的原子需求，填入 requirements。
   若目标问题含多个统计对象、多个条件或多个计算口径，必须拆成多个 req_id。
S2 来源筛选：从上面的候选来源中判断哪些真正可用，逐条给出可复用片段 fragment（抄写该来源 SQL 的原文子串），
   填入 evidence_units，并用 covers 标明该片段服务哪些 req_id。无关来源不要列入。
S3 覆盖判定：逐 req_id 判断是否已被 S2 的证据覆盖，填入 coverage（covered 与 uncovered 二者必须构成全部 req_id 的划分）。
S4 证据组合：把选中片段整理成一份内部一致的证据集，给出 composition_plan（谁提供哪一段、按什么顺序拼）。
   若 blocking 需求存在 uncovered，或片段之间存在无法调和的差异，decision 置 UNDECIDABLE 或 REJECT，
   generated_sql 留空，不要强行拼接。"""

CONSTRAINT_LAYER = """S5 约束层（仅本方法要求）：
   在上述 S1-S4 之后，为每个证据单元写出必须被保持的语义约束（semantic_constraints），标明 from_source 与 origin；
   裁决这些约束能否共同成立（compatibility_decisions、constraint_dependencies）；
   若两来源的过滤取值、统计总体、聚合粒度、时间窗口或指标口径不能同时满足，记入 conflicts。
   最终 SQL 必须在保持这些约束的前提下组合；无法保持则 REJECT 或 UNDECIDABLE。"""

INSTRUCTION = {
    'M0': """## 任务
不使用任何历史 SQL 来源，直接根据目标问题与 schema 写出可执行 SQL。
若无法确定，decision 置为 UNDECIDABLE 且 generated_sql 置空。
""",
    'M1': """## 任务
复用上面检索到的历史 SQL 来源，写出可执行 SQL。
要求：说明你实际使用了哪些来源（evidence_units），其余字段可为空数组。
""",
    'M2': '## 任务\n' + SHARED_STEPS + """
## 边界
本方法不含语义约束层：semantic_constraints、constraint_dependencies、
compatibility_decisions、conflicts 一律填空数组 []。
""",
    'M3': '## 任务\n' + SHARED_STEPS + '\n' + CONSTRAINT_LAYER + '\n',
}


def out_spec(method):
    """M2/M3 共有 S1-S4 字段；M3 额外要求约束层字段。M0/M1 用最小规范。"""
    if method in ('M0', 'M1'):
        return OUTPUT_SPEC_MIN
    body = OUTPUT_SPEC_CORE + (',\n' + OUTPUT_SPEC_CONSTRAINT if method == 'M3' else '')
    return ('输出 JSON 必须包含以下全部键（缺一不可；数组无内容时填空数组 []）：\n{\n'
            + body + '\n}\n' + OUTPUT_SPEC_NOTES)


def build(method, record):
    dialect = record.get('dialect') or 'sqlite'
    system = BASE_SYSTEM.format(dialect=dialect)

    if method == 'M0':
        payload, payload_hash = build_payload({**record, 'retrieved_sources': []})
    else:
        payload, payload_hash = build_payload(record)

    user = payload + '\n\n' + INSTRUCTION[method] + '\n' + out_spec(method)
    return {
        'sample_id': record['sample_id'],
        'method': method,
        'system': system,
        'user': user,
        'payload_sha256': payload_hash,
        'prompt_sha256': sha(system + '\n' + user),
        'prompt_chars': len(system) + len(user),
        'est_tokens': est_tokens(system + '\n' + user),
    }


def build_all(records, methods=('M0', 'M1', 'M2', 'M3')):
    out = []
    for rec in records:
        for m in methods:
            out.append(build(m, rec))
    return out


if __name__ == '__main__':
    import sys
    from pathlib import Path
    root = Path('D:/临科/论文投稿/exp2_protocol')
    recs = [json.loads(l) for l in open(root / 'exp2_inputs.jsonl', encoding='utf-8')]
    prompts = build_all(recs)
    (root / 'prompts_preview.json').write_text(
        json.dumps(prompts, ensure_ascii=False, indent=2), encoding='utf-8')

    # 长度控制检查
    by = {}
    for p in prompts:
        by.setdefault(p['sample_id'], {})[p['method']] = p

    diffs, exceed = [], []
    for sid, d in by.items():
        delta = d['M3']['est_tokens'] - d['M2']['est_tokens']
        total = d['M3']['est_tokens']
        ratio = delta / total if total else 0
        diffs.append({'sample_id': sid, 'M2': d['M2']['est_tokens'],
                      'M3': d['M3']['est_tokens'], 'delta': delta, 'ratio': round(ratio, 4)})
        if ratio > 0.10:
            exceed.append(sid)

    pay_ok = all(by[s]['M1']['payload_sha256'] == by[s]['M2']['payload_sha256'] ==
                 by[s]['M3']['payload_sha256'] for s in by)

    rep = {
        'n_samples': len(by),
        'payload_identical_M1_M2_M3': pay_ok,
        'token_compare': diffs,
        'delta_ratio_max': max(x['ratio'] for x in diffs),
        'delta_ratio_mean': round(sum(x['ratio'] for x in diffs) / len(diffs), 4),
        'tolerance': 0.10,
        'tolerance_role': (
            '仅工程观察项，不作公平性判据。M3 必然比 M2 多一个约束层，长度差是方法差异'
            '的直接体现，不是不公平的证据；公平性由「同一 provider / 同一模型 / 同一 '
            'max_output_tokens / 同一 temperature / 同一调用次数上限 / 同一数据库环境」保证，'
            '并须在 run_manifest 与 run_log 中留痕。'),
        'reported_only': True,
        'exceed_tolerance_observation': [x for x in diffs if x['ratio'] > 0.10],
    }
    (root / 'prompts_report.json').write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    print('payload 三方法一致:', pay_ok)
    print('M2/M3 Δtokens 比例 max:', rep['delta_ratio_max'], '超限样本:', exceed)
    print('示例（首条 M3 提示，前 600 字）:')
    print(by[recs[0]['sample_id']]['M3']['user'][:600])
    print('...')
    print('est_tokens:', {m: by[recs[0]['sample_id']][m]['est_tokens'] for m in ('M0','M1','M2','M3')})
