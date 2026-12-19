# -*- coding: utf-8 -*-
"""
输出解析与格式校验器（M0-M3 共用）

设计铁律（AM-03 / 评审要求）：
  * 解析失败不得静默修复成成功——一律返回 ok=False 并记录 reason；
  * 模型声称的来源必须在 offered 集合内，不得臆造；
  * type 只接受协议枚举，非法值记 illegal，不得猜成合法类型；
  * 所有修正性处理（去代码围栏、取 JSON 子串）都必须留下 trace，供人工复核。

用法：
  from parse_output import parse
  r = parse(raw_text, method='M2', offered_source_ids=[...])
  r.ok / r.data / r.errors / r.warnings / r.trace
"""
import json
import re

# 与 metrics_v2.TYPE_ENUM 保持一致
ALLOWED_TYPES = {
    'R0_simple', 'R1_entity_key', 'R2_join_cardinality', 'R3_aggregation_grain',
    'R4_filter_scope', 'R5_time_window', 'R6_metric_definition', 'OTHER',
    'R0', 'R1', 'R2', 'R3', 'R4', 'R5', 'R6',
}
DECISIONS = {'ACCEPT', 'REJECT', 'UNDECIDABLE'}

FULL_KEYS = ['requirements', 'evidence_units', 'coverage', 'composition_plan',
             'decision', 'generated_sql']
CONSTRAINT_KEYS = ['semantic_constraints', 'constraint_dependencies',
                   'compatibility_decisions', 'conflicts']
MIN_KEYS = ['decision', 'generated_sql']

RELATION_ENUM = {'depends_on', 'refines', 'conflicts_with', 'shares_scope'}
ORIGIN_ENUM = {'question', 'source_sql', 'schema', 'inferred', 'manual'}

# 与 metrics_v2.type_key 完全同规：去空格 + 大小写不敏感；四态区分
ALLOWED_TYPES_U = {t.upper() for t in ALLOWED_TYPES}
UNCLASSIFIED_ALIASES = {'OTHER', 'NONE', 'NULL', 'UNKNOWN', ''}


def type_status(t):
    """'ok' / 'unclassified' / 'illegal' / 'malformed'——必须与 metrics_v2.type_key 一致。
    非字符串（数组/对象/数字/布尔）单列 malformed：它是"根本不是字符串"，
    与 illegal（写了但不在枚举内）的研究含义不同，且直接对集合成员判定会抛 TypeError。
    """
    if not isinstance(t, str):
        return 'malformed'
    s = t.strip().upper()
    if s in UNCLASSIFIED_ALIASES:
        return 'unclassified'
    if s in ALLOWED_TYPES_U:
        return 'ok'
    return 'illegal'


def _check_type(res, t, where):
    """统一校验 type 字段，按四态落账；缺失/空串记致命错误。"""
    if t is None or (isinstance(t, str) and not t.strip()):
        res.errors.append(f'{where}_missing_type')
        return 'missing'
    st = type_status(t)
    if st == 'malformed':
        res.malformed_types.append(repr(t)[:60])
        res.errors.append(f'{where}_malformed_type:{type(t).__name__}')
    elif st == 'illegal':
        res.illegal_types.append(t)
        res.errors.append(f'{where}_illegal_type:{t!r}')
    return st


class ParseResult:
    def __init__(self):
        self.ok = False
        self.data = None
        self.errors = []      # 致命：不修就不能用于评价
        self.warnings = []    # 非致命：可评价但需人工复核
        self.trace = []       # 修正动作记录
        self.illegal_types = []
        self.malformed_types = []
        self.unknown_sources = []
        # 字段引用类型计数（仪器诊断，不参与任何指标）：
        # from_source 既可能指向证据单元编号，也可能直接写来源 id，须分别统计，
        # 否则"来源未知"会把合法用法算成臆造。
        self.ref_kinds = {'from_source_unit_id': 0, 'from_source_source_id': 0,
                          'from_source_unknown': 0, 'origin_enum': 0,
                          'origin_source_id': 0, 'origin_unknown': 0,
                          'plan_source_id': 0, 'plan_unit_id': 0,
                          'plan_target': 0, 'plan_unknown': 0,
                          'unit_rank': 0, 'plan_rank': 0, 'unit_bare_source_id': 0}

    def to_dict(self):
        return {
            'ok': self.ok, 'data': self.data,
            'errors': self.errors, 'warnings': self.warnings,
            'trace': self.trace,
            'illegal_types': self.illegal_types,
            'malformed_types': self.malformed_types,
            'unknown_sources': self.unknown_sources,
            'ref_kinds': self.ref_kinds,
        }


def _strip_fence(text, res):
    """去掉 markdown 代码围栏；记录 trace"""
    t = text.strip()
    if t.startswith('```'):
        m = re.match(r'^```[a-zA-Z]*\s*\n(.*?)\n?```\s*$', t, re.S)
        if m:
            res.trace.append('stripped_markdown_fence')
            return m.group(1)
        # 围栏不闭合
        t2 = re.sub(r'^```[a-zA-Z]*\s*\n', '', t)
        t2 = re.sub(r'\n?```\s*$', '', t2)
        if t2 != t:
            res.trace.append('stripped_unclosed_fence')
        return t2
    return t


def _extract_json(text, res):
    """若整体不是 JSON，尝试取第一个平衡的 {...}；记录 trace"""
    try:
        return json.loads(text), True
    except Exception:
        pass
    start = text.find('{')
    if start < 0:
        return None, False
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                frag = text[start:i + 1]
                try:
                    obj = json.loads(frag)
                    res.trace.append('extracted_balanced_json_object')
                    return obj, True
                except Exception:
                    return None, False
    return None, False


def parse(raw_text, method, offered_source_ids=None):
    res = ParseResult()
    if raw_text is None or not str(raw_text).strip():
        res.errors.append('empty_response')
        return res

    text = _strip_fence(str(raw_text), res)
    obj, ok = _extract_json(text, res)
    if not ok:
        res.errors.append('invalid_json')
        return res
    if not isinstance(obj, dict):
        res.errors.append('json_not_object')
        return res

    # 必需键必须与该方法实际被要求的契约一致：
    # M0/M1 的提示词只要求 decision + generated_sql（M1 另请提供 evidence_units，非必需），
    # M2/M3 才要求全字段。用全字段契约要求 M0/M1，等于用没下达过的要求判它失败。
    req = FULL_KEYS if method in ('M2', 'M3') else MIN_KEYS
    missing = [k for k in req if k not in obj]
    if missing:
        res.errors.append('missing_keys:' + ','.join(missing))
        return res

    # M2/M3 的约束层字段：M3 必需；M2 允许缺省或空数组（消融设计：M2 无约束层）
    if method == 'M3':
        miss_c = [k for k in CONSTRAINT_KEYS if k not in obj]
        if miss_c:
            res.errors.append('missing_constraint_keys:' + ','.join(miss_c))
            return res

    # ---- decision ----
    dec = obj.get('decision')
    if dec not in DECISIONS:
        res.errors.append(f'invalid_decision:{dec!r}')

    # ---- generated_sql ----
    sql = obj.get('generated_sql')
    if not isinstance(sql, str):
        res.errors.append('generated_sql_not_string')
    if dec == 'ACCEPT' and isinstance(sql, str) and not sql.strip():
        res.warnings.append('accept_with_empty_sql')

    if method == 'M0':
        res.ok = not res.errors
        res.data = obj
        return res

    # 契约外的字段：M0/M1 的提示词只要求 decision + generated_sql，其余"可为空数组"。
    # 真实输出里 M1 把它们填成 null / 空串。字段未被要求就不能据此判死，
    # 否则 M1 的 EX=0 会是契约不匹配的产物而非方法表现。降级为 warning 并强制归零，
    # 同时留痕，使"模型越界输出"仍可被统计，只是不阻断该格。
    if method in ('M0', 'M1'):
        # coverage 是对象，其余是列表：类型必须按字段本身给，不能统一填空数组
        defaults = {'coverage': {}}
        for k in ('requirements', 'coverage', 'composition_plan',
                  'evidence_units', 'semantic_constraints',
                  'constraint_dependencies', 'compatibility_decisions', 'conflicts'):
            v = obj.get(k)
            empty = defaults.get(k, [])
            if v is None or (isinstance(v, str) and not v.strip()):
                obj[k] = empty
                res.warnings.append(f'noncontract_field_null:{k}')
            elif not isinstance(v, type(empty)):
                obj[k] = empty
                res.warnings.append(f'noncontract_field_coerced:{k}:{type(v).__name__}')

    # ---- requirements（S1 需求分解）----
    req_ids = []
    for i, r in enumerate(obj.get('requirements') or []):
        if not isinstance(r, dict):
            res.errors.append(f'requirements[{i}]_not_object')
            continue
        rid = r.get('req_id')
        if not rid or not isinstance(rid, str):
            res.errors.append(f'requirements[{i}]_missing_req_id')
            continue
        if rid in req_ids:
            res.warnings.append(f'duplicate_req_id:{rid}')
        req_ids.append(rid)
        if not isinstance(r.get('blocking'), bool):
            res.warnings.append(f'requirements[{i}]_blocking_not_bool')

    # ---- coverage（S3 覆盖门控）：必须是 requirements 的划分 ----
    cov = obj.get('coverage')
    # 只有 M0/M1（契约未要求覆盖判定）允许缺省；M2/M3 缺 coverage 仍是错误
    if method in ('M0', 'M1') and not cov:
        pass
    elif not isinstance(cov, dict):
        res.errors.append('coverage_not_object')
    else:
        for f in ('requirements', 'covered', 'uncovered'):
            if not isinstance(cov.get(f), list):
                res.errors.append(f'coverage.{f}_not_list')
        if not res.errors:
            c_req = cov.get('requirements') or []
            c_cov = cov.get('covered') or []
            c_unc = cov.get('uncovered') or []
            if set(c_req) != set(req_ids):
                res.errors.append('coverage.requirements_mismatch_requirements_list')
            if set(c_cov) & set(c_unc):
                res.errors.append('coverage.overlap_covered_uncovered')
            if set(c_cov) | set(c_unc) != set(c_req):
                res.errors.append('coverage.not_a_partition')

    # ---- 数组字段类型 ----
    for k in ['evidence_units', 'composition_plan'] + (
            CONSTRAINT_KEYS if method == 'M3' else []):
        if not isinstance(obj.get(k), list):
            res.errors.append(f'{k}_not_list')

    # ---- evidence_units：来源必须来自 offered 集合；片段与服务需求须自洽 ----
    offered_list = list(offered_source_ids or [])
    offered = set(offered_list)
    seen_unit = set()
    # 提示词把来源标为 [1]..[n]，真实输出里模型常用这些序号指代来源。
    # 序号必须按提示词中的呈现顺序解析 —— 不能用 set（无序），否则序号会映射到错的来源。
    rank_map = {i + 1: sid for i, sid in enumerate(offered_list)}
    for i, u in enumerate(obj.get('evidence_units') or []):
        if isinstance(u, int) or (isinstance(u, str) and u.strip().isdigit()):
            n = int(u)
            if n in rank_map:
                res.ref_kinds['unit_rank'] += 1
                res.trace.append(f'evidence_units[{i}]_rank_resolved:#{n}->{rank_map[n]}')
                u = {'unit_id': f'#{n}', 'source_id': rank_map[n]}
            else:
                res.errors.append(f'evidence_units[{i}]_rank_out_of_range:{n}')
                continue
        elif isinstance(u, str) and u in offered:
            # 直接用 source_id 字符串列出所用来源：同样是合法指代，规范化为证据单元
            res.ref_kinds['unit_bare_source_id'] += 1
            u = {'unit_id': f'S{i + 1}', 'source_id': u}
        if not isinstance(u, dict):
            res.errors.append(f'evidence_units[{i}]_not_object')
            continue
        sid = u.get('source_id')
        uid = u.get('unit_id')
        if not sid:
            res.errors.append(f'evidence_units[{i}]_missing_source_id')
            continue
        if offered and sid not in offered:
            res.unknown_sources.append(sid)
            res.errors.append(f'evidence_units[{i}]_source_not_offered:{sid}')
        if uid:
            if uid in seen_unit:
                res.warnings.append(f'duplicate_unit_id:{uid}')
            seen_unit.add(uid)
        frag = u.get('fragment')
        if not isinstance(frag, str) or not frag.strip():
            res.warnings.append(f'evidence_units[{i}]_empty_fragment')
        covers = u.get('covers')
        if covers is None:
            # 证据链关键字段：缺失则"需求↔证据"对应关系无法核验（不阻断，但必须留痕）
            res.warnings.append(f'evidence_units[{i}]_missing_covers')
        elif not isinstance(covers, list):
            res.errors.append(f'evidence_units[{i}]_covers_not_list')
        elif req_ids and not set(covers) <= set(req_ids):
            res.errors.append(f'evidence_units[{i}]_covers_unknown_req')

    # ---- semantic_constraints：type 白名单 ----
    # M2 按消融设计不应输出约束层；若输出，记 warning（不致命，但作为协议遵从度单独统计）
    if method == 'M2':
        for k in CONSTRAINT_KEYS:
            v = obj.get(k)
            if isinstance(v, list) and v:
                res.warnings.append(f'm2_scope_violation:{k}')
    for i, c in enumerate(obj.get('semantic_constraints') or []):
        if not isinstance(c, dict):
            res.errors.append(f'semantic_constraints[{i}]_not_object')
            continue
        for f in ('constraint_id', 'type', 'statement'):
            if not c.get(f):
                res.errors.append(f'semantic_constraints[{i}]_missing_{f}')
        t = c.get('type')
        _check_type(res, t, f'semantic_constraints[{i}]')
        # 字段语义（真实输出实测后修正）：
        # 首次真实 M3 输出把 from_source 填成证据单元编号（U1）、把 origin 填成来源 id，
        # 而原解析器假定 from_source=source_id、origin=枚举，于是把 5 个真实来源
        # 全判成"臆造来源"。模型没有臆造，是仪器把合法用法读错了。
        # 现按"两种合法用法都接受、并记录实际用的是哪种"处理，不再虚构不存在的违规。
        o = c.get('origin')
        if o:
            if o in ORIGIN_ENUM:
                res.ref_kinds['origin_enum'] += 1
            elif offered and o in offered:
                res.ref_kinds['origin_source_id'] += 1
            else:
                res.ref_kinds['origin_unknown'] += 1
                res.warnings.append(f'semantic_constraints[{i}]_unknown_origin:{o!r}')
        fs = c.get('from_source')
        if fs:
            if fs in seen_unit:
                res.ref_kinds['from_source_unit_id'] += 1
            elif offered and fs in offered:
                res.ref_kinds['from_source_source_id'] += 1
            elif offered:
                res.ref_kinds['from_source_unknown'] += 1
                res.unknown_sources.append(fs)
                res.warnings.append(f'semantic_constraints[{i}]_from_source_unknown:{fs}')

    # ---- constraint_dependencies ----
    for i, d in enumerate(obj.get('constraint_dependencies') or []):
        if not isinstance(d, dict):
            res.errors.append(f'constraint_dependencies[{i}]_not_object')
            continue
        for f in ('from', 'to'):
            if not d.get(f):
                res.errors.append(f'constraint_dependencies[{i}]_missing_{f}')
        r = d.get('relation')
        if r and r not in RELATION_ENUM:
            res.warnings.append(f'constraint_dependencies[{i}]_unknown_relation:{r!r}')

    # ---- compatibility_decisions ----
    for i, d in enumerate(obj.get('compatibility_decisions') or []):
        if not isinstance(d, dict):
            res.errors.append(f'compatibility_decisions[{i}]_not_object')
            continue
        if not isinstance(d.get('constraint_ids'), list):
            res.errors.append(f'compatibility_decisions[{i}]_constraint_ids_not_list')
        if not isinstance(d.get('compatible'), bool):
            res.errors.append(f'compatibility_decisions[{i}]_compatible_not_bool')

    # ---- composition_plan ----
    for i, s in enumerate(obj.get('composition_plan') or []):
        if not isinstance(s, dict):
            res.errors.append(f'composition_plan[{i}]_not_object')
            continue
        if not isinstance(s.get('step'), int):
            res.errors.append(f'composition_plan[{i}]_step_not_int')
        sid = s.get('source_id')
        if isinstance(sid, int) or (isinstance(sid, str) and sid.strip().isdigit()):
            n = int(sid)
            if n in rank_map:
                res.ref_kinds['plan_rank'] += 1
                s['source_id'] = rank_map[n]
                sid = s['source_id']
            else:
                res.errors.append(f'composition_plan[{i}]_rank_out_of_range:{n}')
                continue
        if not sid:
            res.errors.append(f'composition_plan[{i}]_missing_source_id')
        elif offered and sid in offered:
            res.ref_kinds['plan_source_id'] += 1
        elif sid in seen_unit:
            # 真实输出实测：模型用证据单元编号（U1..）指代"谁提供这一段"，
            # 可经 evidence_units 解析回来源，属合法指代，不是臆造来源。
            res.ref_kinds['plan_unit_id'] += 1
        elif sid == 'target':
            # "target" = 该步来自目标查询本身，而非历史来源；语义确定，不记臆造
            res.ref_kinds['plan_target'] += 1
        else:
            res.ref_kinds['plan_unknown'] += 1
            res.unknown_sources.append(sid)
            res.errors.append(f'composition_plan[{i}]_source_unresolved:{sid}')

    # ---- conflicts：type 白名单 ----
    for i, c in enumerate(obj.get('conflicts') or []):
        if not isinstance(c, dict):
            res.errors.append(f'conflicts[{i}]_not_object')
            continue
        if not c.get('conflict_id'):
            res.errors.append(f'conflicts[{i}]_missing_conflict_id')
        t = c.get('type')
        _check_type(res, t, f'conflicts[{i}]')

    res.ok = not res.errors
    res.data = obj
    return res


def _mk(method, **over):
    """构造一份合法输出，再用 over 覆盖字段，用于正反向测试"""
    base = {
        'requirements': [{'req_id': 'Q1', 'description': 'r', 'blocking': True}],
        'evidence_units': [{'unit_id': 'U1', 'source_id': 's1', 'fragment': 'WHERE a=1',
                            'covers': ['Q1'], 'reuse_reason': 'r'}],
        'coverage': {'requirements': ['Q1'], 'covered': ['Q1'], 'uncovered': []},
        'composition_plan': [{'step': 1, 'source_id': 's1', 'clause': 'join', 'action': 'x'}],
        'decision': 'ACCEPT',
        'generated_sql': 'SELECT 1',
    }
    if method == 'M3':
        base.update({
            'semantic_constraints': [{'constraint_id': 'C1', 'type': 'R4_filter_scope',
                                      'statement': 'x', 'from_source': 's1',
                                      'origin': 'source_sql'}],
            'constraint_dependencies': [], 'compatibility_decisions': [],
            'conflicts': [],
        })
    base.update(over)
    return json.dumps(base, ensure_ascii=False)


if __name__ == '__main__':
    # (名称, 原始文本, method, offered, 期望 ok)
    cases = [
        ('M2-GOOD', _mk('M2'), 'M2', ['s1'], True),
        ('M2-EMPTY-REQ', _mk('M2', requirements=[], coverage={'requirements': [], 'covered': [], 'uncovered': []}),
         'M2', ['s1'], True),
        ('M2-FENCE', '```json\n' + _mk('M2') + '\n```', 'M2', ['s1'], True),
        ('M2-NO-COVERAGE', _mk('M2', coverage=None), 'M2', ['s1'], False),
        ('M2-COV-OVERLAP', _mk('M2', coverage={'requirements': ['Q1'], 'covered': ['Q1'],
                                               'uncovered': ['Q1']}), 'M2', ['s1'], False),
        ('M2-COV-NOT-PART', _mk('M2', coverage={'requirements': ['Q1'], 'covered': [], 'uncovered': []}),
         'M2', ['s1'], False),
        ('M2-COV-REQ-MISMATCH', _mk('M2', coverage={'requirements': ['Q9'], 'covered': ['Q9'],
                                                    'uncovered': []}), 'M2', ['s1'], False),
        ('M2-COVERS-UNKNOWN', _mk('M2', evidence_units=[{'unit_id': 'U1', 'source_id': 's1',
                                                         'fragment': 'x', 'covers': ['Q7']}]),
         'M2', ['s1'], False),
        ('M2-FAKE-SRC', _mk('M2', evidence_units=[{'unit_id': 'U1', 'source_id': 'NOPE',
                                                   'fragment': 'x', 'covers': ['Q1']}]),
         'M2', ['s1'], False),
        ('M3-GOOD', _mk('M3'), 'M3', ['s1'], True),
        ('M3-NO-CONSTRAINT-KEYS', json.dumps({k: v for k, v in json.loads(_mk('M3')).items()
                                              if k not in CONSTRAINT_KEYS}), 'M3', ['s1'], False),
        ('M3-ILLEGAL-TYPE', _mk('M3', semantic_constraints=[{'constraint_id': 'C1', 'type': 'R9_unknown',
                                                            'statement': 'x'}]), 'M3', ['s1'], False),
        ('M2-SCOPE-VIOLATION', _mk('M2', semantic_constraints=[{'constraint_id': 'C1',
                                                                'type': 'R4_filter_scope',
                                                                'statement': 'x'}]), 'M2', ['s1'], True),
        ('M2-BAD-JSON', '这不是 JSON', 'M2', [], False),
        ('M2-MISSING-KEY', '{"decision":"ACCEPT","generated_sql":"SELECT 1"}', 'M2', ['s1'], False),
        # ---- AM-05 新增：非字符串 type 必须被拦下且不得崩溃（旧实现抛 TypeError 中断全run）----
        ('M3-CONFLICT-TYPE-ARRAY', _mk('M3', conflicts=[{'conflict_id': 'C1',
                                                         'type': ['R4_filter_scope'],
                                                         'sources': []}]), 'M3', ['s1'], False),
        ('M3-CONFLICT-TYPE-OBJ', _mk('M3', conflicts=[{'conflict_id': 'C1',
                                                       'type': {'code': 'R4'},
                                                       'sources': []}]), 'M3', ['s1'], False),
        ('M3-CONFLICT-TYPE-NUM', _mk('M3', conflicts=[{'conflict_id': 'C1',
                                                       'type': 4, 'sources': []}]), 'M3', ['s1'], False),
        ('M3-CONFLICT-TYPE-NULL', _mk('M3', conflicts=[{'conflict_id': 'C1',
                                                        'type': None, 'sources': []}]), 'M3', ['s1'], False),
        # 大小写与空白：与 metrics_v2 同规，必须判 ok（否则解析器与指标口径打架）
        ('M3-TYPE-LOWER', _mk('M3', conflicts=[{'conflict_id': 'C1', 'type': 'r4_filter_scope',
                                                'sources': []}]), 'M3', ['s1'], True),
        ('M3-TYPE-SPACE', _mk('M3', conflicts=[{'conflict_id': 'C1', 'type': '  R4\t',
                                                'sources': []}]), 'M3', ['s1'], True),
        # OTHER 属 unclassified（不计正确识别，但不是错误）
        ('M3-TYPE-OTHER', _mk('M3', conflicts=[{'conflict_id': 'C1', 'type': 'OTHER',
                                                'sources': []}]), 'M3', ['s1'], True),
    ]
    ok_n = 0
    for name, raw, method, offered, expect in cases:
        try:
            r = parse(raw, method, offered)
        except Exception as e:  # 任何未捕获异常都是鲁棒性缺陷，直接判 FAIL
            print(f'FAIL  {name:26s} 未捕获异常 {type(e).__name__}: {e}')
            continue
        good = (r.ok == expect)
        ok_n += good
        extra = ''
        if r.malformed_types:
            extra += f' malformed={r.malformed_types}'
        if r.illegal_types:
            extra += f' illegal={r.illegal_types}'
        print(f'{"PASS" if good else "FAIL"}  {name:26s} ok={r.ok!s:5s} expect={expect!s:5s} '
              f'errors={r.errors}{extra}')
    print(f'\n{ok_n}/{len(cases)} 通过')
