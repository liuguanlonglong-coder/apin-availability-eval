# -*- coding: utf-8 -*-
"""
约束违规检查器（Constraint Violation Rate 的实现核心）
输入：一条 SQL + gold_constraints.json 中该样本的 checks
输出：{violated: bool, failed_checks: [...], tier: 'A'|'B'|'C'}

设计要点：
  * forbidden_shared_scope 用"祖先括号作用域交集"判定共同作用域——
    两个模式若共享任一祖先括号，或同在顶层，则视为同一统计作用域。
    这正是 R4 过滤作用域扩散（tonnage 扩散到 ec_counts、Ben Jones 过滤下推到卡通计数、
    AVG 基准附加子集过滤）的机器可判定形式。
  * 所有检查均为结构代理，不做语义推断；tier B 项需人工裁定，指标同时报告自动值与裁定值。
"""
import json
import re
from pathlib import Path

SPEC_PATH = Path(__file__).parent / 'gold_constraints.json'


def load_specs():
    return json.loads(SPEC_PATH.read_text(encoding='utf-8'))['constraints']


def _norm(sql):
    return re.sub(r'\s+', ' ', sql or '').strip()


def _count(pattern, sql, flags=0):
    return len(re.findall(pattern, sql, flags))


def _scope_chains(sql):
    """返回 [(start,end,chain)]，chain 为该匹配位置所有祖先括号起点集合（含顶层 ROOT）"""
    depth_at = []
    stack = []
    for i, ch in enumerate(sql):
        if ch == '(':
            stack.append(i)
            depth_at.append(tuple(stack))
        elif ch == ')':
            depth_at.append(tuple(stack))
            if stack:
                stack.pop()
        else:
            depth_at.append(tuple(stack))
    return depth_at


def _shared_scope(sql, patterns, flags=0):
    """检测若干模式是否共享作用域

    规则：某个匹配的祖先括号集合与另一个匹配的祖先括号集合有交集，才算同一作用域。
    顶层匹配以 ROOT 标记（仅在 depth==0 时加入），因此"顶层 + 子查询内"不算共享，
    而"同一条语句顶层"或"同一个括号体内"才算共享。
    """
    depth_at = _scope_chains(sql)
    spans = []
    for p in patterns:
        found = False
        for m in re.finditer(p, sql, flags):
            idx = min(m.start(), len(depth_at) - 1)
            chain = set(depth_at[idx]) if depth_at[idx] else {'ROOT'}
            spans.append(chain)
            found = True
        if not found:
            return False, f'模式未出现：{p}'
    for i in range(len(spans)):
        for j in range(i + 1, len(spans)):
            if spans[i] & spans[j]:
                return True, f'模式共享作用域：{patterns}'
    return False, ''


def _cte_body(sql, name):
    """按平衡括号提取 CTE name AS (...) 的括号体内文本；未找到返回 None"""
    m = re.search(r'\b' + re.escape(name) + r'\s+AS\s*\(', sql, re.I)
    if not m:
        return None
    start = m.end() - 1
    depth = 0
    for i in range(start, len(sql)):
        if sql[i] == '(':
            depth += 1
        elif sql[i] == ')':
            depth -= 1
            if depth == 0:
                return sql[start + 1:i]
    return None


def _enclosing_scope(sql, anchor_match):
    """返回包含 anchor_match 的最内层平衡括号体（含括号内的文本）；顶层则返回 None"""
    depth_at = _scope_chains(sql)
    idx = min(anchor_match.start(), len(depth_at) - 1)
    chain = depth_at[idx]
    if not chain:
        return None
    start = chain[-1]          # 最内层括号起点
    depth = 0
    for i in range(start, len(sql)):
        if sql[i] == '(':
            depth += 1
        elif sql[i] == ')':
            depth -= 1
            if depth == 0:
                return sql[start + 1:i]
    return None


def check(sql, spec):
    sql_n = _norm(sql)
    failed = []
    undetermined = []
    for c in spec['checks']:
        k = c['kind']
        flags = re.I if 'i' in (c.get('flags') or '') else 0
        if k == 'required_regex':
            n = _count(c['pattern'], sql_n, flags)
            if n < c.get('min_count', 1):
                failed.append({'kind': k, 'pattern': c['pattern'], 'count': n,
                               'note': c.get('note', '')})
        elif k == 'forbidden_regex':
            n = _count(c['pattern'], sql_n, flags)
            if n > 0:
                failed.append({'kind': k, 'pattern': c['pattern'], 'count': n,
                               'note': c.get('note', '')})
        elif k == 'regex_count':
            n = _count(c['pattern'], sql_n, flags)
            op, v = c['op'], c['value']
            ok = {'>=': n >= v, '<=': n <= v, '==': n == v, '>': n > v, '<': n < v}[op]
            if not ok:
                failed.append({'kind': k, 'pattern': c['pattern'], 'count': n,
                               'expect': f'{op}{v}', 'note': c.get('note', '')})
        elif k in ('required_literal', 'forbidden_literal'):
            lit = c['literal'].strip("'\"")
            n = len(re.findall(r'[\'"]?' + re.escape(lit) + r'[\'"]?', sql_n, re.I))
            if k == 'required_literal' and n < c.get('min_count', 1):
                failed.append({'kind': k, 'literal': lit, 'count': n})
            if k == 'forbidden_literal' and n > 0:
                failed.append({'kind': k, 'literal': lit, 'count': n})
        elif k == 'forbidden_in_scope_of':
            am = re.search(c['anchor'], sql_n, flags)
            if not am:
                undetermined.append({'kind': k, 'anchor': c['anchor'],
                                     'detail': '锚点未出现，无法定位作用域（不判违规）'})
                continue
            body = _enclosing_scope(sql_n, am)
            if body is None:
                undetermined.append({'kind': k, 'anchor': c['anchor'],
                                     'detail': '锚点在顶层，无法界定最小聚合单元'})
                continue
            if _count(c['pattern'], body, flags) > 0:
                failed.append({'kind': k, 'anchor': c['anchor'], 'pattern': c['pattern'],
                               'note': c.get('note', '')})
        elif k == 'forbidden_in_cte':
            body = _cte_body(sql_n, c['cte'])
            if body is None:
                undetermined.append({'kind': k, 'cte': c['cte'],
                                     'detail': 'CTE 未找到或无法解析（改名即不可判）'})
            elif _count(c['pattern'], body, flags) > 0:
                failed.append({'kind': k, 'cte': c['cte'], 'pattern': c['pattern'],
                               'note': c.get('note', '')})
        elif k == 'forbidden_shared_scope':
            hit, why = _shared_scope(sql_n, c['patterns'], flags)
            if hit:
                failed.append({'kind': k, 'patterns': c['patterns'], 'why': why,
                               'note': c.get('note', '')})
        else:
            failed.append({'kind': 'UNKNOWN', 'detail': k})
    return {'violated': len(failed) > 0, 'failed_checks': failed,
            'undetermined': len(undetermined) > 0, 'undetermined_checks': undetermined,
            'tier': spec.get('tier', 'C')}


if __name__ == '__main__':
    import sys
    specs = load_specs()
    sql = sys.stdin.read() if len(sys.argv) == 1 else sys.argv[1]
    sid = sys.argv[2] if len(sys.argv) > 2 else None
    if sid:
        print(json.dumps(check(sql, specs[sid]), ensure_ascii=False, indent=2))
    else:
        print('用法: python constraint_check.py "<sql>" <sample_id>')
