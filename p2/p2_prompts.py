# -*- coding: utf-8 -*-
"""P2 约束层消融——专用提示词构造器（独立执行层，不改 EXP2 prompts.py）

设计铁律（P2-ABLATION-PROTO-01 / AM-P2-01 C3 / AM-P2-02 C6）：
  * 三臂共用逐字相同的 payload（schema / 问题 / 来源集）与基础任务说明；
  * A/B 唯一可差异项是「约束层段落」；B 不保留任何 M2 专属边界说明；
  * C 与 B 提示词逐字相同（C 的差异只在执行层 retry 策略，不在提示词）；
  * 输出契约三臂逐字相同（含约束层字段骨架，B/C 允许填空数组）；
  * 单因素性由 diff 证明：A vs B 的 diff 只能含约束层文本。

arm 名称（与冻结配置一致）：
  A_full_constraint         完整：约束层 + 约束输出字段 + retry
  B_no_constraint_aligned   去约束层 + 保留输出契约 + retry（输出与 A 对齐）
  C_no_constraint_no_retry  去约束层 + 保留输出契约 + 无 retry（机制对照）
"""
import hashlib

# 复用 EXP2 的 payload 渲染，保证 schema/问题/来源逐字一致（只读引用，不改源文件）
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import prompts as EXP2P

ARMS = ('A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry')

# ---- 统一输出契约：三臂逐字相同。约束层字段骨架保留，B/C 由提示词允许填空数组 ----
# 这样 output 解析键在三臂一致，解析器可以用同一套必需键判定，不因臂而异。
UNIFIED_OUTPUT_SPEC = (
    '输出 JSON 必须包含以下全部键（缺一不可；数组无内容时填空数组 []）：\n'
    '{\n'
    '  "requirements": [{"req_id": "Q1", "description": "", "blocking": true}],\n'
    '  "evidence_units": [{"unit_id": "", "source_id": "", "fragment": "", '
    '"covers": ["Q1"], "reuse_reason": ""}],\n'
    '  "coverage": {"requirements": ["Q1"], "covered": ["Q1"], "uncovered": []},\n'
    '  "composition_plan": [{"step": 1, "source_id": "", "clause": "", "action": ""}],\n'
    '  "semantic_constraints": [],\n'
    '  "constraint_dependencies": [],\n'
    '  "compatibility_decisions": [],\n'
    '  "conflicts": [],\n'
    '  "decision": "ACCEPT",\n'
    '  "generated_sql": ""\n'
    '}\n'
    + EXP2P.OUTPUT_SPEC_NOTES
)

# ---- 基础任务说明：三臂逐字相同 = EXP2 的 S1-S4 骨架（MEM-SQL 共同能力）----
# 不含任何"本方法不含语义约束层"之类的边界说明（相对 M2 的关键修正）。
BASE_TASK = '## 任务\n' + EXP2P.SHARED_STEPS

# ---- 约束层段落：仅 A 臂追加。逐字取自 EXP2 的 CONSTRAINT_LAYER（S5）----
CONSTRAINT_LAYER = EXP2P.CONSTRAINT_LAYER

# B/C 不追加任何段落；B 的提示词 = BASE_TASK，C 的提示词 = BASE_TASK（逐字相同）。
# 注意：B 不再带 EXP2 M2 的"## 边界 / 本方法不含语义约束层..."文字。
ARM_INSTRUCTION = {
    'A_full_constraint': BASE_TASK + '\n' + CONSTRAINT_LAYER + '\n',
    'B_no_constraint_aligned': BASE_TASK + '\n',
    'C_no_constraint_no_retry': BASE_TASK + '\n',
}


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def build(arm, record):
    """构造单臂单样本提示。payload 三臂逐字相同，唯一差异来自 ARM_INSTRUCTION。"""
    if arm not in ARMS:
        raise ValueError(f'unknown arm: {arm}')
    dialect = record.get('dialect') or 'sqlite'
    system = EXP2P.BASE_SYSTEM.format(dialect=dialect)
    payload, payload_hash = EXP2P.build_payload(record)
    user = payload + '\n\n' + ARM_INSTRUCTION[arm] + '\n' + UNIFIED_OUTPUT_SPEC
    full = system + '\n' + user
    return {
        'sample_id': record['sample_id'],
        'arm': arm,
        'system': system,
        'user': user,
        'payload_sha256': payload_hash,
        'instruction_sha256': sha(ARM_INSTRUCTION[arm]),
        'output_spec_sha256': sha(UNIFIED_OUTPUT_SPEC),
        'prompt_sha256': sha(full),
        'prompt_chars': len(full),
        'est_tokens': EXP2P.est_tokens(full),
    }


def arm_diff():
    """返回 A vs B / B vs C 的指令层 diff 证据（逐行）。"""
    import difflib
    a = ARM_INSTRUCTION['A_full_constraint'].splitlines(keepends=True)
    b = ARM_INSTRUCTION['B_no_constraint_aligned'].splitlines(keepends=True)
    c = ARM_INSTRUCTION['C_no_constraint_no_retry'].splitlines(keepends=True)
    return {
        'A_vs_B': ''.join(difflib.unified_diff(a, b, fromfile='A', tofile='B')),
        'B_vs_C': ''.join(difflib.unified_diff(b, c, fromfile='B', tofile='C')),
        'B_has_M2_boundary_text': '本方法不含语义约束层' in ''.join(b),
        'instruction_sha': {arm: sha(t) for arm, t in ARM_INSTRUCTION.items()},
        'output_spec_shared_sha': sha(UNIFIED_OUTPUT_SPEC),
    }


if __name__ == '__main__':
    import json
    print(json.dumps(arm_diff(), ensure_ascii=False, indent=2))
