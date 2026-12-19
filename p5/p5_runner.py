# -*- coding: utf-8 -*-
"""P5 frame census 运行器（三臂 A/B/C，可并发、可断点续跑）。

与 P2 冻结实现的关系：
  * 提示词、统一 parser、usability 口径、retry 策略、三臂定义全部复用 p2/ 冻结文件；
  * 输出目录独立（runs_p5/），不与 P2/P3 合并；
  * 记录每个 cell 的模型服务端标识、system_fingerprint、token 用量与耗时；
  * 并发只改变调度，不改变任何 cell 的请求参数；并发数写入 manifest。
"""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(PROTO / 'p2'))

import p2_prompts as PP
import p2_parser as PAR
from providers import make_provider, ProviderError
from p2_runner import execute, db_path


def execute_bounded(path, sql, timeout_s=20, row_cap=5000):
    """有界执行，仅用于 runner 记录 n_rows/exec_error 元数据。

    原因：个别生成 SQL（如相关子查询爆炸）会让 sqlite3.fetchall() 长时间挂起，
    卡住整轮 census。这里加 20s 墙钟上限 + 行数上限；U 由解析器决定、EX 由
    p5_eval_fast 独立有界评估，均不依赖本函数的返回。"""
    if not sql or not str(sql).strip():
        return {'rows': None, 'error': 'empty_sql', 'n_rows': 0}
    if not path or not Path(path).exists():
        return {'rows': None, 'error': 'db_not_found', 'n_rows': 0}
    con = sqlite3.connect(str(path), timeout=timeout_s)
    deadline = time.time() + timeout_s

    def _handler():
        return 1 if time.time() > deadline else 0

    con.set_progress_handler(_handler, 200000)
    try:
        cur = con.execute(sql)
        rows = cur.fetchmany(row_cap + 1)
        if len(rows) > row_cap:
            return {'rows': None, 'error': f'__ROW_OVER_CAP_{row_cap}__', 'n_rows': row_cap}
        return {'rows': [list(r) for r in rows[:200]], 'error': None, 'n_rows': len(rows)}
    except sqlite3.OperationalError as e:
        if 'interrupted' in str(e).lower():
            return {'rows': None, 'error': f'__TIMEOUT_{timeout_s}s__', 'n_rows': 0}
        return {'rows': None, 'error': f'{type(e).__name__}: {e}', 'n_rows': 0}
    except Exception as e:
        return {'rows': None, 'error': f'{type(e).__name__}: {e}', 'n_rows': 0}
    finally:
        con.close()


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_env_local():
    p = PROTO / '.env.local'
    if not p.exists():
        return
    for line in p.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line.startswith('export '):
            line = line[7:]
        if '=' in line and not line.startswith('#'):
            k, v = line.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip())


class Runner:
    def __init__(self, cfg, model, endpoint, api_key, timeout, workers, extra_body=None):
        self.cfg = cfg
        self.model = model
        self.endpoint = endpoint
        self.api_key = api_key
        self.timeout = timeout
        self.workers = workers
        self.extra_body = extra_body
        self.tls = threading.local()

    def provider(self):
        p = getattr(self.tls, 'provider', None)
        if p is None:
            p = make_provider('openai', base_url=self.endpoint, api_key=self.api_key,
                              model=self.model, model_version=None, timeout=self.timeout,
                              extra_body=self.extra_body)
            self.tls.provider = p
        return p

    def run_one(self, arm, rec, run_dir):
        pr = PP.build(arm, rec)
        retry_cfg = self.cfg['retry_policy'][arm]
        max_retry = int(retry_cfg['max_retry'])
        budget = int(retry_cfg['max_calls_per_task'])
        prompt = pr['user']
        attempts, attempt_responses = [], []
        parsed = None
        n_calls = 0
        t0 = time.time()
        prov = self.provider()
        for attempt in range(max_retry + 1):
            if n_calls >= budget:
                attempts.append({'attempt': attempt, 'error': 'call_budget_exhausted'})
                break
            try:
                raw_rsp = prov.complete(
                    pr['system'], prompt,
                    max_output_tokens=self.cfg['execution']['max_tokens'],
                    temperature=self.cfg['execution']['temperature'])
            except ProviderError as e:
                attempts.append({'attempt': attempt, 'error': f'provider: {e}'})
                continue
            n_calls += 1
            payload = raw_rsp.get('raw_payload') or {}
            attempt_responses.append({
                'attempt': attempt,
                'raw_text': raw_rsp.get('raw_text'),
                'finish_reason': raw_rsp.get('finish_reason'),
                'actual_input_tokens': raw_rsp.get('actual_input_tokens'),
                'actual_output_tokens': raw_rsp.get('actual_output_tokens'),
                'reasoning_tokens': raw_rsp.get('reasoning_tokens'),
                'model': raw_rsp.get('model'),
                'model_declared': raw_rsp.get('model_declared'),
                'system_fingerprint': payload.get('system_fingerprint'),
                'token_param_used': raw_rsp.get('token_param_used'),
                'temperature_sent': raw_rsp.get('temperature_sent'),
                'latency_ms': raw_rsp.get('latency_ms'),
                'raw_payload': payload,
            })
            parsed = PAR.parse(raw_rsp.get('raw_text'))
            attempts.append({'attempt': attempt, 'category': parsed.category,
                             'errors': parsed.errors})
            if parsed.ok:
                break
            if attempt >= max_retry:
                break
        if parsed is None:
            parsed = PAR.P2ParseResult()
            parsed.category = 'parse_failed'
            parsed.errors.append('no_response')
        stem = f'{arm}__{rec["sample_id"]}'
        for d in ('raw', 'parsed', 'exec'):
            (run_dir / d).mkdir(parents=True, exist_ok=True)
        (run_dir / 'raw' / f'{stem}.json').write_text(json.dumps(
            {'prompt': pr, 'attempts': attempts, 'attempt_responses': attempt_responses},
            ensure_ascii=False, indent=2), encoding='utf-8')
        (run_dir / 'parsed' / f'{stem}.json').write_text(
            json.dumps(parsed.to_dict(), ensure_ascii=False, indent=2), encoding='utf-8')

        sql = parsed.generated_sql or ''
        dbp = db_path(rec['database_id'], rec.get('benchmark'))
        ex_res = execute_bounded(dbp, sql) if parsed.ok else {
            'rows': None, 'error': 'no_valid_sql', 'n_rows': 0}
        (run_dir / 'exec' / f'{stem}.json').write_text(
            json.dumps(ex_res, ensure_ascii=False, indent=2), encoding='utf-8')

        last = attempt_responses[-1] if attempt_responses else {}
        pred = {
            'sample_id': rec['sample_id'], 'arm': arm,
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
            'model_requested': self.model,
            'model_served': last.get('model'),
            'system_fingerprint': last.get('system_fingerprint'),
            'prompt_sha256': pr['prompt_sha256'],
            'payload_sha256': pr['payload_sha256'],
            'temperature_sent': last.get('temperature_sent'),
            'token_param_used': last.get('token_param_used'),
            'temperature': self.cfg['execution']['temperature'],
            'max_output_tokens': self.cfg['execution']['max_tokens'],
            'max_retry': max_retry, 'max_calls_per_task': budget,
            'n_calls': n_calls, 'retry_count': max(0, len(attempt_responses) - 1),
            'input_tokens': sum(a.get('actual_input_tokens') or 0 for a in attempt_responses),
            'output_tokens': sum(a.get('actual_output_tokens') or 0 for a in attempt_responses),
            'reasoning_tokens': sum(a.get('reasoning_tokens') or 0 for a in attempt_responses),
            'extra_body_requested': self.extra_body,
            'latency_ms': last.get('latency_ms'),
            'finish_reason': last.get('finish_reason'),
            'wall_ms': int((time.time() - t0) * 1000),
        }
        return pred, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inputs', default=str(HERE / 'p5_inputs.jsonl'))
    ap.add_argument('--config', default=str(PROTO / 'p2/p2_config.json'))
    ap.add_argument('--model', default='deepseek-flash')
    ap.add_argument('--run-id', required=True)
    ap.add_argument('--out-root', default=str(PROTO / 'runs_p5'))
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0, help='仅取前 N 个任务（调试/pilot），0=全部')
    ap.add_argument('--arms', nargs='+', default=None, help='只跑指定臂（默认三臂全跑）')
    ap.add_argument('--exclude-in-p2', action='store_true',
                    help='排除 P2 主实验已有的 36 条（复用 P2 结果时用）')
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--base-url', default='', help='覆盖端点（默认 EXP2_BASE_URL / DeepSeek）')
    ap.add_argument('--api-key-env', default='EXP2_API_KEY', help='读取 API key 的环境变量名')
    ap.add_argument('--extra-body', default='', help='额外请求字段 JSON，如 {"thinking":{"type":"enabled"},"reasoning_effort":"low"}')
    ap.add_argument('--timeout', type=int, default=0, help='覆盖配置中的 timeout_seconds（0=沿用配置）')
    args = ap.parse_args()
    load_env_local()
    endpoint = args.base_url or os.environ.get('EXP2_BASE_URL', 'https://api.deepseek.com')
    api_key = os.environ.get(args.api_key_env, '')
    extra_body = json.loads(args.extra_body) if args.extra_body.strip() else None
    if not api_key:
        raise SystemExit('缺少 EXP2_API_KEY（可用 exp2_protocol/.env.local）')

    cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))
    recs = [json.loads(l) for l in open(args.inputs, encoding='utf-8') if l.strip()]
    if args.exclude_in_p2:
        recs = [r for r in recs if not (r.get('meta') or {}).get('in_p2_36')]
    if args.limit:
        recs = recs[:args.limit]
    all_arms = list(cfg['arms'].keys())
    arms = list(args.arms) if args.arms else all_arms
    bad = [a for a in arms if a not in all_arms]
    if bad:
        raise SystemExit(f'未知 arm: {bad}; 可选 {all_arms}')
    cells = [(rec, arm) for rec in recs for arm in arms]

    run_dir = Path(args.out_root) / args.run_id
    for d in ('raw', 'parsed', 'exec'):
        (run_dir / d).mkdir(parents=True, exist_ok=True)
    pred_path = run_dir / 'predictions.jsonl'
    log_path = run_dir / 'run_log.jsonl'
    done = set()
    if pred_path.exists():
        if not args.resume:
            raise SystemExit(f'{pred_path} 已存在；如续跑请加 --resume，换 run-id 开新 run')
        for l in open(pred_path, encoding='utf-8'):
            if l.strip():
                d = json.loads(l)
                done.add((d['sample_id'], d['arm']))
    todo = [(r, a) for r, a in cells if (r['sample_id'], a) not in done]

    manifest = {
        'run_id': args.run_id,
        'created_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'model': args.model,
        'endpoint_host': (urlparse(endpoint).hostname or ''),
        'arms': arms,
        'n_tasks': len(recs),
        'n_cells': len(cells),
        'workers': args.workers,
        'config_sha256': sha_file(args.config),
        'inputs_sha256': sha_file(args.inputs),
        'execution': {k: cfg['execution'].get(k) for k in
                      ('max_tokens', 'temperature', 'stream', 'timeout_seconds')},
        'timeout_used': args.timeout or cfg['execution'].get('timeout_seconds', 300),
        'extra_body': extra_body,
        'base_url': endpoint,
        'retry_policy': cfg['retry_policy'],
        'is_dry_run': False,
        'note': 'P5 frame census；与 P2/P3 分开报告，不合并。',
    }
    (run_dir / 'run_manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    runner = Runner(cfg, args.model, endpoint, api_key,
                    args.timeout or cfg['execution'].get('timeout_seconds', 300),
                    args.workers, extra_body=extra_body)
    lock = threading.Lock()
    fp_pred = open(pred_path, 'a', encoding='utf-8')
    fp_log = open(log_path, 'a', encoding='utf-8')
    n_done = len(done)
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(runner.run_one, arm, rec, run_dir): (rec['sample_id'], arm)
                    for rec, arm in todo}
            for fut in as_completed(futs):
                sid, arm = futs[fut]
                try:
                    pred, log = fut.result()
                except Exception as e:
                    pred = {'sample_id': sid, 'arm': arm, 'output': {}, 'p2_category': 'parse_failed',
                            'usability': 0, 'parse_errors': [f'runner_exception: {type(e).__name__}: {e}'],
                            'parse_warnings': [], 'parse_trace': [], 'n_calls': 0, 'n_attempts': 0,
                            'retried': False, 'retry_policy': cfg['retry_policy'][arm]['policy_id'],
                            'exec_error': 'runner_exception', 'n_rows': 0}
                    log = {'sample_id': sid, 'arm': arm, 'model_requested': args.model, 'error': str(e)}
                with lock:
                    fp_pred.write(json.dumps(pred, ensure_ascii=False) + '\n')
                    fp_log.write(json.dumps(log, ensure_ascii=False) + '\n')
                    fp_pred.flush(); fp_log.flush()
                    n_done += 1
                    print(f'[{n_done}/{len(cells)}] {sid} {arm} {pred["p2_category"]} '
                          f'usability={pred["usability"]} tokens={log.get("output_tokens")}', flush=True)
    finally:
        fp_pred.close(); fp_log.close()

    # post-run 指纹与 token 聚合
    preds = [json.loads(l) for l in open(pred_path, encoding='utf-8') if l.strip()]
    logs = [json.loads(l) for l in open(log_path, encoding='utf-8') if l.strip()]
    from collections import Counter
    fps = Counter(l.get('system_fingerprint') for l in logs if l.get('system_fingerprint'))
    served = Counter(l.get('model_served') for l in logs if l.get('model_served'))
    summary = {
        'run_id': args.run_id, 'n_predictions': len(preds),
        'n_expected': len(cells),
        'p2_category': dict(Counter(p['p2_category'] for p in preds)),
        'usability': {a: sum(p['usability'] for p in preds if p['arm'] == a) for a in arms},
        'served_models': dict(served),
        'system_fingerprints': dict(fps),
        'input_tokens': sum(l.get('input_tokens') or 0 for l in logs),
        'output_tokens': sum(l.get('output_tokens') or 0 for l in logs),
        'n_calls': sum(l.get('n_calls') or 0 for l in logs),
        'wall_ms_sum_h': round(sum(l.get('wall_ms') or 0 for l in logs) / 3600000, 2),
    }
    manifest['post_run'] = summary
    (run_dir / 'run_manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (run_dir / 'run_summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print('输出目录：', run_dir)


if __name__ == '__main__':
    main()
