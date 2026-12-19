# -*- coding: utf-8 -*-
"""P2 统一后处理解析器（独立执行层，不改 EXP2 parse_output.py）

核心整改（对应用户 2026-12-14 意见 + preflight Q4）：
  * 单一解析器，与 A/B/C 的提示词/输出契约无关：不按 arm 分支，不用 method 专属键契约；
    parse_ok 不再受"M3 要约束键、M2 不要"的契约差异影响。
  * 四分类（输出可用性，与臂无关）：
      valid_sql     —— JSON 合法、必需核心键齐全、decision 合法、generated_sql 非空字符串
      empty_sql     —— 上述成立但 generated_sql 为空（含 ACCEPT 却空 SQL）
      parse_failed  —— 空响应 / 非 JSON / 非对象 / 缺核心键 / decision 非法 / sql 非字符串
      undetermined  —— 无法归类的异常（解析器自身异常），单列不静默吞掉
  * 严格区分两件事：
      输出可用性 usability = (valid_sql)；只看能否提取到非空 SQL，不看能否执行。
      执行成功性 execution = SQL 在规定 DB 上 execute 的结果，单独计算，不并入 usability。
  * 所有修正（去围栏、取平衡 JSON 子串）留 trace；失败不静默修复成成功。
"""
import json
import re

# 核心必需键：三臂统一，且刻意不含约束层字段——
# 约束层字段属于消融对象，不能进入"输出可用性"判定，否则契约差异污染 gate。
CORE_KEYS = ('requirements', 'evidence_units', 'coverage', 'composition_plan',
             'decision', 'generated_sql')
DECISIONS = {'ACCEPT', 'REJECT', 'UNDECIDABLE'}

CATEGORIES = ('valid_sql', 'empty_sql', 'parse_failed', 'undetermined')


class P2ParseResult:
    def __init__(self):
        self.category = None            # 四分类之一
        self.ok = False                 # == (category == 'valid_sql')
        self.data = None
        self.generated_sql = None
        self.decision = None
        self.errors = []
        self.warnings = []
        self.trace = []

    def to_dict(self):
        return {
            'category': self.category, 'ok': self.ok, 'data': self.data,
            'generated_sql': self.generated_sql, 'decision': self.decision,
            'errors': self.errors, 'warnings': self.warnings, 'trace': self.trace,
        }


def _strip_fence(text, res):
    t = text.strip()
    if t.startswith('```'):
        m = re.match(r'^```[a-zA-Z]*\s*\n(.*?)\n?```\s*$', t, re.S)
        if m:
            res.trace.append('stripped_markdown_fence')
            return m.group(1)
        t2 = re.sub(r'^```[a-zA-Z]*\s*\n', '', t)
        t2 = re.sub(r'\n?```\s*$', '', t2)
        if t2 != t:
            res.trace.append('stripped_unclosed_fence')
        return t2
    return t


def _extract_json(text, res):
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


def parse(raw_text):
    """统一解析：不接收 arm/method 参数，三臂同一规则。"""
    res = P2ParseResult()
    try:
        if raw_text is None or not str(raw_text).strip():
            res.category = 'parse_failed'
            res.errors.append('empty_response')
            return res

        text = _strip_fence(str(raw_text), res)
        obj, ok = _extract_json(text, res)
        if not ok:
            res.category = 'parse_failed'
            res.errors.append('invalid_json')
            return res
        if not isinstance(obj, dict):
            res.category = 'parse_failed'
            res.errors.append('json_not_object')
            return res

        missing = [k for k in CORE_KEYS if k not in obj]
        if missing:
            res.category = 'parse_failed'
            res.errors.append('missing_core_keys:' + ','.join(missing))
            return res

        dec = obj.get('decision')
        if dec not in DECISIONS:
            res.category = 'parse_failed'
            res.errors.append(f'invalid_decision:{dec!r}')
            return res

        sql = obj.get('generated_sql')
        if not isinstance(sql, str):
            res.category = 'parse_failed'
            res.errors.append('generated_sql_not_string')
            return res

        res.data = obj
        res.decision = dec
        res.generated_sql = sql
        if dec == 'ACCEPT' and sql.strip():
            res.category = 'valid_sql'
            res.ok = True
        else:
            res.category = 'empty_sql'
            if dec == 'ACCEPT':
                res.errors.append('accept_with_empty_sql')
            else:
                res.warnings.append(f'non_accept_decision:{dec}')
        return res
    except Exception as e:  # 解析器异常单列 undetermined，不静默吞掉
        res.category = 'undetermined'
        res.errors.append(f'parser_exception:{type(e).__name__}:{e}')
        return res


def usability_of(result):
    """输出可用性：仅当 category == valid_sql。与执行成功性无关。"""
    return 1 if result.category == 'valid_sql' else 0


if __name__ == '__main__':
    cases = [
        ('valid_sql', json.dumps({k: 'x' for k in CORE_KEYS[:-1]} |
                                 {'decision': 'ACCEPT', 'generated_sql': 'SELECT 1'})),
        ('empty_sql', json.dumps({k: 'x' for k in CORE_KEYS[:-1]} |
                                 {'decision': 'ACCEPT', 'generated_sql': ''})),
        ('parse_failed', '这不是 JSON'),
        ('parse_failed', ''),
    ]
    for expect, raw in cases:
        r = parse(raw)
        print(f'{r.category:12} expect={expect:12} ok={r.ok} errors={r.errors}')
