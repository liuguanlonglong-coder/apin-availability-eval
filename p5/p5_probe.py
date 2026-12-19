# -*- coding: utf-8 -*-
"""P5 probe: 用真实 P2 提示验证两个模型可用性、延迟与 token 规模。仅 1 任务 x A 臂。"""
import json, os, sys, time
from pathlib import Path
ROOT = Path('D:/临科/论文投稿/exp2_protocol')
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT/'p2'))
for line in (ROOT/'.env.local').read_text(encoding='utf-8').splitlines():
    if line.startswith('export '):
        k, v = line[7:].split('=', 1); os.environ[k] = v
import p2_prompts as PP
from providers import make_provider
import p2_parser as PAR
rec = json.loads(open(ROOT/'exp2_inputs.jsonl', encoding='utf-8').readline())
pr = PP.build('A_full_constraint', rec)
out = {}
for model in ('deepseek-flash', 'deepseek-v4-pro'):
    prov = make_provider('openai', base_url=os.environ['EXP2_BASE_URL'],
                         api_key=os.environ['EXP2_API_KEY'], model=model,
                         timeout=300)
    t0 = time.time()
    try:
        rsp = prov.complete(pr['system'], pr['user'], max_output_tokens=16384, temperature=0.0)
        parsed = PAR.parse(rsp['raw_text'])
        out[model] = {
            'ok': True, 'model': rsp['model'], 'latency_ms': rsp['latency_ms'],
            'input_tokens': rsp['actual_input_tokens'], 'output_tokens': rsp['actual_output_tokens'],
            'finish_reason': rsp['finish_reason'], 'p2_category': parsed.category,
            'usability': PAR.usability_of(parsed), 'sql_len': len(parsed.generated_sql or ''),
            'token_param': rsp.get('token_param_used'), 'temperature_sent': rsp.get('temperature_sent'),
            'system_fingerprint': (rsp.get('raw_payload') or {}).get('system_fingerprint'),
            'raw_text_head': (rsp['raw_text'] or '')[:200],
        }
        (ROOT/'p5/p5_probe'/f'{model}.json').write_text(json.dumps({'response': rsp, 'parsed': parsed.to_dict()}, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception as e:
        out[model] = {'ok': False, 'error': f'{type(e).__name__}: {e}', 'elapsed_s': round(time.time()-t0,1)}
    time.sleep(1)
print(json.dumps(out, ensure_ascii=False, indent=2))
(ROOT/'p5/p5_probe/summary.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
