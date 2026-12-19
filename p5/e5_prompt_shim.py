# -*- coding: utf-8 -*-
"""E5 独立提示词 shim：只在本次 experiment run 注入精度提示，不改 p2 冻结文件。"""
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
    '\n## E5 precision rule (experiment only)\n'
    'Prefer concise reporting precision: round percentage-like outputs and average/ratio outputs '
    'to two decimals; round monetary totals to two decimals; avoid long floating-point tails. '
    'Do not change filters, joins, aggregation logic, or any semantic constraint.\n'
)


def _sha(t):
    return hashlib.sha256(t.encode('utf-8')).hexdigest()


fake = types.ModuleType('p2_prompts')
fake.__dict__.update(_real.__dict__)
fake.ARM_INSTRUCTION = {k: v + HINT for k, v in _real.ARM_INSTRUCTION.items()}


def build(arm, record):
    if arm not in _real.ARMS:
        raise ValueError('unknown arm: %s' % arm)
    dialect = record.get('dialect') or 'sqlite'
    system = _EXP2P.BASE_SYSTEM.format(dialect=dialect)
    payload, payload_hash = _EXP2P.build_payload(record)
    user = payload + '\n\n' + fake.ARM_INSTRUCTION[arm] + '\n' + _real.UNIFIED_OUTPUT_SPEC
    full = system + '\n' + user
    return {
        'sample_id': record['sample_id'],
        'arm': arm,
        'system': system,
        'user': user,
        'payload_sha256': payload_hash,
        'instruction_sha256': _sha(fake.ARM_INSTRUCTION[arm]),
        'output_spec_sha256': _sha(_real.UNIFIED_OUTPUT_SPEC),
        'prompt_sha256': _sha(full),
        'prompt_chars': len(full),
        'est_tokens': _EXP2P.est_tokens(full),
    }


fake.build = build
fake.HINT = HINT
sys.modules['p2_prompts'] = fake
