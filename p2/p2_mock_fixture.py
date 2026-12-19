# -*- coding: utf-8 -*-
"""P2-VERIFY-01 用的确定性响应夹具（不调用任何模型）。

为 7 类场景提供逐 attempt 的原始响应；runner 通过 fixture.next_response() 取值。
每个场景明确：首次/重试响应、期望类别、期望 attempt 数（按 arm retry 策略）。
"""
import json

CORE = ['requirements', 'evidence_units', 'coverage', 'composition_plan',
        'decision', 'generated_sql']


def _valid_obj(sql='SELECT 1'):
    return {k: [] for k in CORE} | {
        'coverage': {'requirements': [], 'covered': [], 'uncovered': []},
        'decision': 'ACCEPT', 'generated_sql': sql}


def _empty_sql_obj():
    o = _valid_obj('')
    return o


def _json_blob(obj):
    return json.dumps(obj, ensure_ascii=False)


# 场景定义：name -> 逐 attempt 原始文本列表（索引 0 = 首答，1 = 重试）
SCENARIOS = {
    'S1_valid_sql': {
        'responses': [_json_blob(_valid_obj('SELECT id FROM t'))],
        'expect_category': 'valid_sql', 'expect_usability': 1,
        'expect_calls_A': 1, 'expect_calls_C': 1,
        'desc': '正常：首答即有效 SQL，A/B/C 都 1 次调用',
    },
    'S2_empty_sql': {
        'responses': [_json_blob(_empty_sql_obj())],
        'expect_category': 'empty_sql', 'expect_usability': 0,
        'expect_calls_A': 2, 'expect_calls_C': 1,
        'desc': '空 SQL：A/B 判 empty 触发重试（2 次），C 不重试（1 次），重试响应缺省回退为空',
    },
    'S3_json_error': {
        'responses': ['这不是 JSON'],
        'expect_category': 'parse_failed', 'expect_usability': 0,
        'expect_calls_A': 2, 'expect_calls_C': 1,
        'desc': 'JSON 格式错误：A/B 重试，C 不重试',
    },
    'S4_sql_parse_fail': {
        'responses': ['```json\n{bad json\n```'],
        'expect_category': 'parse_failed', 'expect_usability': 0,
        'expect_calls_A': 2, 'expect_calls_C': 1,
        'desc': '去围栏后仍解析失败：A/B 重试，C 不重试',
    },
    'S5_exec_fail': {
        'responses': [_json_blob(_valid_obj('SELECT * FROM no_such_table_xyz'))],
        'expect_category': 'valid_sql', 'expect_usability': 1,
        'expect_calls_A': 1, 'expect_calls_C': 1,
        'desc': 'SQL 有效但执行失败：usability 仍=1（输出可用），exec_fail 单列，不触发重试',
    },
    'S6_retry_recovers': {
        'responses': ['这不是 JSON', _json_blob(_valid_obj('SELECT 1'))],
        'expect_category': 'valid_sql', 'expect_usability': 1,
        'expect_calls_A': 2, 'expect_calls_C': 1,
        'desc': '首次失败→重试成功：A/B 第 2 次拿到有效 SQL，C 只走首次（失败）',
    },
    'S7_retry_still_fails': {
        'responses': ['bad', 'also bad'],
        'expect_category': 'parse_failed', 'expect_usability': 0,
        'expect_calls_A': 2, 'expect_calls_C': 1,
        'desc': '重试后仍失败：A/B 两次均失败并保留原始响应，C 一次失败',
    },
}


class ScenarioFixture:
    """按 (arm, sample_id) 映射到场景；逐 attempt 返回响应，超出列表回退到最后一条。"""

    def __init__(self, scenario_name):
        self.sc = SCENARIOS[scenario_name]
        self.name = scenario_name
        self.cursor = {}  # (arm, sid) -> attempt index

    def next_response(self, arm, sample_id, attempt):
        responses = self.sc['responses']
        idx = min(attempt, len(responses) - 1)
        return {
            'raw_text': responses[idx],
            'finish_reason': 'mock',
            'actual_input_tokens': 1,
            'actual_output_tokens': max(1, len(responses[idx]) // 4),
            'model': 'mock-fixture',
            'raw_payload': {'scenario': self.name, 'attempt': attempt},
        }
