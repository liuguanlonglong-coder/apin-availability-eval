# -*- coding: utf-8 -*-
"""P2 独立运行器（不改 EXP2 run_exp2.py）

职责：把「输入 → P2 提示 → 调用 → 原始响应落盘 → 统一解析 → SQL 执行 → 预测记录」串成一次
      可复核的 P2 消融运行。retry 为 arm 级参数，真正隔离 A/B（有重试）与 C（无重试）。

关键公平性（AM-P2-01 C1/C3、AM-P2-02 C6）：
  * 三臂共用同一 provider 实例、同一 temperature/max_tokens/stream/timeout/DB；
  * 仅 arm 定义的差异：约束层文本（提示词）、retry 策略（执行层）；
  * 重试次数、触发条件、重试提示词、调用预算在 p2_config.json 冻结，运行期不得改；
  * 重试触发条件 = 统一 parser 判非 valid_sql（输出可用性修复），A/B 一致，C 关闭；
  * 逐 attempt 原始响应保留，不覆盖首答（沿用 EXP2 已验证的留痕机制）。
"""
import argparse
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

import p2_prompts as PP
import p2_parser as PAR
from providers import make_provider, ProviderError
from build_inputs import db_path

TIMEOUT = 60


def sha_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with Path(path).open('rb') as fh:
        for b in iter(lambda: fh.read(chunk), b''):
            h.update(b)
    return h.hexdigest()


def execute(path, sql):
    if not sql or not str(sql).strip():
        return {'rows': None, 'error': 'empty_sql', 'n_rows': 0}
    if not path or not Path(path).exists():
        return {'rows': None, 'error': 'db_not_found', 'n_rows': 0}
    con = sqlite3.connect(str(path), timeout=TIMEOUT)
    try:
        cur = con.execute(sql)
        rows = cur.fetchall()
        return {'rows': [list(r) for r in rows[:200]], 'error': None, 'n_rows': len(rows)}
    except Exception as e:
        return {'rows': None, 'error': f'{type(e).__name__}: {e}', 'n_rows': 0}
    finally:
        con.close()


def run_one(provider, arm, rec, cfg, run_dir, fixture=None):
    """单臂单样本。fixture 提供时用它逐 attempt 返回原始响应（mock 验证，不调用模型）。"""
    pr = PP.build(arm, rec)
    retry_cfg = cfg['retry_policy'][arm]
    max_retry = int(retry_cfg['max_retry'])
    budget = int(retry_cfg['max_calls_per_task'])

    prompt = pr['user']  # 重试提示词：同一 prompt 原样重发（冻结，不引入修复指令）
    attempts, attempt_responses = [], []
    parsed = None
    n_calls = 0
    t0 = time.time()

    for attempt in range(max_retry + 1):
        if n_calls >= budget:
            attempts.append({'attempt': attempt, 'error': 'call_budget_exhausted'})
            break
        if fixture is not None:
            raw_rsp = fixture.next_response(arm, rec['sample_id'], attempt)
        else:
            try:
                raw_rsp = provider.complete(
                    pr['system'], prompt,
                    max_output_tokens=cfg['execution']['max_tokens'],
                    temperature=cfg['execution']['temperature'])
            except ProviderError as e:
                attempts.append({'attempt': attempt, 'error': f'provider: {e}'})
                continue
        n_calls += 1
        attempt_responses.append({
            'attempt': attempt,
            'raw_text': raw_rsp.get('raw_text'),
            'finish_reason': raw_rsp.get('finish_reason'),
            'actual_input_tokens': raw_rsp.get('actual_input_tokens'),
            'actual_output_tokens': raw_rsp.get('actual_output_tokens'),
            'model': raw_rsp.get('model'),
            'raw_payload': raw_rsp.get('raw_payload'),
        })
        parsed = PAR.parse(raw_rsp.get('raw_text'))
        attempts.append({'attempt': attempt, 'category': parsed.category,
                         'errors': parsed.errors})
        if parsed.ok:  # 输出可用性达成（valid_sql），停止重试
            break
        # 触发条件由 arm 级 retry 策略决定：C 臂 max_retry=0，循环自然只走一次
        if attempt >= max_retry:
            break

    if parsed is None:
        parsed = PAR.P2ParseResult()
        parsed.category = 'parse_failed'
        parsed.errors.append('no_response')

    stem = f'{arm}__{rec["sample_id"]}'
    raw_dir, par_dir, exec_dir = run_dir / 'raw', run_dir / 'parsed', run_dir / 'exec'
    for d in (raw_dir, par_dir, exec_dir):
        d.mkdir(parents=True, exist_ok=True)
    (raw_dir / f'{stem}.json').write_text(json.dumps(
        {'prompt': pr, 'attempts': attempts, 'attempt_responses': attempt_responses},
        ensure_ascii=False, indent=2), encoding='utf-8')
    (par_dir / f'{stem}.json').write_text(
        json.dumps(parsed.to_dict(), ensure_ascii=False, indent=2), encoding='utf-8')

    sql = parsed.generated_sql or ''
    dbp = db_path(rec['database_id'], rec.get('benchmark'))
    ex_res = execute(dbp, sql) if parsed.ok else {'rows': None,
                                                 'error': 'no_valid_sql', 'n_rows': 0}
    (exec_dir / f'{stem}.json').write_text(
        json.dumps(ex_res, ensure_ascii=False, indent=2), encoding='utf-8')

    pred = {
        'sample_id': rec['sample_id'],
        'arm': arm,
        'output': parsed.data,
        'p2_category': parsed.category,
        'usability': PAR.usability_of(parsed),
        'parse_errors': parsed.errors,
        'parse_warnings': parsed.warnings,
        'parse_trace': parsed.trace,
        'n_calls': n_calls,
        'n_attempts': len(attempt_responses),
        'retried': len(attempt_responses) > 1,
        'retry_policy': retry_cfg['policy_id'],
        'exec_error': ex_res['error'],
        'n_rows': ex_res['n_rows'],
        'prompt_sha256': pr['prompt_sha256'],
        'payload_sha256': pr['payload_sha256'],
    }
    log = {
        'sample_id': rec['sample_id'], 'arm': arm,
        'prompt_sha256': pr['prompt_sha256'],
        'payload_sha256': pr['payload_sha256'],
        'temperature': cfg['execution']['temperature'],
        'max_output_tokens': cfg['execution']['max_tokens'],
        'stream': cfg['execution']['stream'],
        'max_retry': max_retry, 'max_calls_per_task': budget,
        'n_calls': n_calls, 'retry_count': max(0, len(attempt_responses) - 1),
        'wall_ms': int((time.time() - t0) * 1000),
    }
    return pred, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', default=str(HERE / 'p2_config.json'))
    ap.add_argument('--provider', default='mock', choices=['mock', 'openai'])
    ap.add_argument('--run-id', default=None)
    ap.add_argument('--mock-fixture', default=None,
                    help='mock 验证用的响应脚本路径（可选）；提供时不调用模型')
    ap.add_argument('--out-root', default=str(PROTO / 'runs_p2'))
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))
    recs = [json.loads(l) for l in open(PROTO / 'exp2_inputs.jsonl', encoding='utf-8')]

    fixture = None
    if args.mock_fixture:
        import importlib.util
        spec = importlib.util.spec_from_file_location('mock_fixture', args.mock_fixture)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fixture = mod.Fixture()
        provider = None
    elif args.provider == 'mock':
        provider = make_provider('mock')
    else:
        provider = make_provider(
            'openai',
            base_url=__import__('os').environ.get('EXP2_BASE_URL', ''),
            api_key=__import__('os').environ.get('EXP2_API_KEY', ''),
            model=cfg['execution']['model'],
            model_version=cfg['execution'].get('model_version_label'),
            timeout=cfg['execution']['timeout_seconds'],
        )

    run_id = args.run_id or time.strftime('p2_run_%Y%m%d_%H%M%S')
    run_dir = Path(args.out_root) / run_id
    for sub in ('raw', 'parsed', 'exec'):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)

    manifest = {
        'run_id': run_id,
        'config_sha256': sha_file(args.config),
        'arms': list(cfg['arms'].keys()),
        'n_samples': len(recs),
        'provider': 'mock_fixture' if fixture else (provider.name if provider else None),
        'execution': cfg['execution'],
        'retry_policy': cfg['retry_policy'],
        'is_dry_run': bool(fixture) or args.provider == 'mock',
        'inputs_sha256': sha_file(PROTO / 'exp2_inputs.jsonl'),
    }
    (run_dir / 'run_manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    preds, logs = [], []
    fp_pred = open(run_dir / 'predictions.jsonl', 'w', encoding='utf-8')
    fp_log = open(run_dir / 'run_log.jsonl', 'w', encoding='utf-8')
    try:
        for rec in recs:
            for arm in cfg['arms']:
                pred, log = run_one(provider, arm, rec, cfg, run_dir, fixture)
                preds.append(pred)
                logs.append(log)
                fp_pred.write(json.dumps(pred, ensure_ascii=False) + '\n')
                fp_log.write(json.dumps(log, ensure_ascii=False) + '\n')
                fp_pred.flush()
                fp_log.flush()
    finally:
        fp_pred.close()
        fp_log.close()

    from p2_gate import write_report
    write_report(preds, str(run_dir / 'gate_report.json'))

    summary = {
        'run_id': run_id, 'n_predictions': len(preds),
        'is_dry_run': manifest['is_dry_run'],
        'note': ('mock/占位输出，不得用于任何效果性结论'
                 if manifest['is_dry_run'] else None),
    }
    (run_dir / 'run_summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f'输出目录：{run_dir}')


if __name__ == '__main__':
    main()
