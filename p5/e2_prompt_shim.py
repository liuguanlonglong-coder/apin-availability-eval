# -*- coding: utf-8 -*-
"""E2 独立提示词 shim：弃答可逆性实验。只在本次 experiment run 注入"强制作答"规则，不改 p2 冻结文件。

与 E5 的 shim 结构完全一致，只替换注入的 HINT 文本。
"""
import sys
import types
import hashlib
from pathlib import Path

PROTO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(PROTO / 'p2'))

import p2_prompts as _real
import prompts as _EXP2P

HINT = (
    '\n## E2 forced-answer rule (experiment only)\n'
    'You must always output a complete, executable SQL query for the target question, even when\n'
    'some requirement is uncovered or retrieved sources are incomplete. Set decision to "ACCEPT"\n'
    'and fill generated_sql with your best-effort query built from the given schema and the most\n'
    'relevant retrieved source. Do not set decision to UNDECIDABLE or REJECT; do not leave\n'
    'generated_sql empty. If parts are missing, record them in coverage.uncovered and still\n'
    'provide the best-effort SQL. Keep all other output fields and semantics unchanged.\n'
)


def _sha(t):
    return hashlib.sha256(t.encode('utf-8')).hexdigest()


fake = types.ModuleType('p2_prompts')
fake.__dict__.update(_real.__dict__)
# 不修改臂指令本身；HINT 放在完整 prompt 的最后一行（输出契约之后），避免被契约里
# "证据不足时置 UNDECIDABLE" 的说明覆盖。


def build(arm, record):
    if arm not in _real.ARMS:
        raise ValueError('unknown arm: %s' % arm)
    dialect = record.get('dialect') or 'sqlite'
    system = _EXP2P.BASE_SYSTEM.format(dialect=dialect)
    payload, payload_hash = _EXP2P.build_payload(record)
    user = payload + '\n\n' + _real.ARM_INSTRUCTION[arm] + '\n' + _real.UNIFIED_OUTPUT_SPEC + HINT
    full = system + '\n' + user
    return {
        'sample_id': record['sample_id'],
        'arm': arm,
        'system': system,
        'user': user,
        'payload_sha256': payload_hash,
        'instruction_sha256': _sha(_real.ARM_INSTRUCTION[arm]),
        'output_spec_sha256': _sha(_real.UNIFIED_OUTPUT_SPEC),
        'e2_hint_sha256': _sha(HINT),
        'prompt_sha256': _sha(full),
        'prompt_chars': len(full),
        'est_tokens': _EXP2P.est_tokens(full),
    }


fake.build = build
fake.HINT = HINT
sys.modules['p2_prompts'] = fake
