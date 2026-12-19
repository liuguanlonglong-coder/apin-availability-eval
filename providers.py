# -*- coding: utf-8 -*-
"""
模型调用抽象层

  MockProvider          —— 无需凭证，返回结构合法的占位输出，用于验证管线（dry-run）
  OpenAICompatProvider  —— 调用兼容 /chat/completions 的任意服务（需 base_url + api_key）

统一返回 dict：
  {raw_text, model, model_version, finish_reason,
   actual_input_tokens, actual_output_tokens, latency_ms, cost_usd}

公平性要求（AM-01.4 / AM-02.6）：
  * M2 与 M3 必须使用同一 provider、同一 model、同一 max_output_tokens、同一调用次数上限；
  * 原始响应必须由调用方原样落盘，不得只保存解析结果。
"""
import json
import time
import urllib.request
import urllib.error


class ProviderError(RuntimeError):
    pass


class MockProvider:
    """dry-run 专用：不调用真实模型，返回最小合法结构。

    注意：MockProvider 的输出不得用于任何效果性结论（EX/ACSR/M5 一律不可解释）。
    """

    name = 'mock'
    model = 'mock-0'
    model_version = 'mock-0'

    def __init__(self, method_spec=None):
        self.method_spec = method_spec or {}

    def complete(self, system, user, max_output_tokens=2048, temperature=0.0):
        t0 = time.time()
        out = {
            'requirements': [{'req_id': 'Q1', 'description': 'mock', 'blocking': True}],
            'evidence_units': [],
            'coverage': {'requirements': ['Q1'], 'covered': [], 'uncovered': ['Q1']},
            'composition_plan': [],
            'semantic_constraints': [],
            'constraint_dependencies': [],
            'compatibility_decisions': [],
            'conflicts': [],
            'decision': 'ACCEPT',
            'generated_sql': 'SELECT 1 AS probe',
        }
        raw = json.dumps(out, ensure_ascii=False)
        return {
            'raw_text': raw,
            'model': self.model,
            'model_version': self.model_version,
            'finish_reason': 'mock',
            'actual_input_tokens': max(1, len(system + user) // 3),
            'actual_output_tokens': max(1, len(raw) // 4),
            'latency_ms': int((time.time() - t0) * 1000),
            'cost_usd': None,
            'pricing_configured': False,
        }


class OpenAICompatProvider:
    """/chat/completions 兼容接口。调用方负责把 api_key 放在环境变量里，不写入代码。"""

    name = 'openai_compat'

    def __init__(self, base_url, api_key, model, model_version=None,
                 price_in_per_mtok=None, price_out_per_mtok=None, timeout=120,
                 extra_body=None):
        if not base_url or not api_key or not model:
            raise ProviderError('base_url / api_key / model 均必需；缺失时不发起任何调用')
        self.base_url = base_url.rstrip('/')
        self.api_key = api_key
        self.model = model
        self.model_version = model_version or model
        self.price_in = price_in_per_mtok
        self.price_out = price_out_per_mtok
        self.timeout = timeout
        # 额外请求字段（如 GLM/Qwen 的 thinking、reasoning_effort），按原样并入请求体。
        # 只影响显式传入的系统；默认 None，不改变 DeepSeek 路径。
        self.extra_body = dict(extra_body) if extra_body else None
        # 参数形态缓存（实例级）：null 表示尚未与真实服务协商过
        self.token_param = None
        self.drop_temperature = False

    def complete(self, system, user, max_output_tokens=2048, temperature=0.0):
        url = self.base_url + '/chat/completions'
        # 参数兼容性：不同服务对输出长度参数与 temperature 的接受度不同
        # （部分模型只接受 max_completion_tokens，部分推理模型拒绝 temperature）。
        # 这类 400 若不处理，会让 16 个格全部失败而不是记录一次失败。
        # 兼容选择在 provider 实例级缓存 —— 同一 run 内 M0-M3 共用同一实例，
        # 因此所有方法使用完全相同的参数形态，公平性不被破坏；每次调用仍记录实际形态。
        t0 = time.time()
        internal_attempts = 0
        last_err = None
        while True:
            internal_attempts += 1
            body = {
                'model': self.model,
                'messages': [{'role': 'system', 'content': system},
                             {'role': 'user', 'content': user}],
                'stream': False,
            }
            if temperature is not None and not self.drop_temperature:
                body['temperature'] = temperature
            if not self.token_param:
                self.token_param = 'max_tokens'
            body[self.token_param] = max_output_tokens
            if self.extra_body:
                body.update(self.extra_body)
            req = urllib.request.Request(
                url, data=json.dumps(body).encode('utf-8'),
                headers={'Content-Type': 'application/json',
                         'Authorization': f'Bearer {self.api_key}'})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw_body = resp.read().decode('utf-8', 'ignore')
                    payload = json.loads(raw_body)
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode('utf-8', 'ignore')[:500]
                last_err = f'HTTP {e.code}: {detail}'
                low = detail.lower()
                # 仅对明确的"参数不被接受"做一次形态切换；其余 HTTP 错误照实抛出
                if e.code in (400, 422) and internal_attempts <= 3:
                    if 'temperature' in low and not self.drop_temperature:
                        self.drop_temperature = True
                        continue
                    if 'max_tokens' in low and self.token_param == 'max_tokens':
                        self.token_param = 'max_completion_tokens'
                        continue
                    if ('max_completion_tokens' in low
                            and self.token_param == 'max_completion_tokens'):
                        self.token_param = 'max_tokens'
                        continue
                raise ProviderError(last_err)
            except Exception as e:
                raise ProviderError(f'{type(e).__name__}: {e}')
        latency = int((time.time() - t0) * 1000)

        try:
            choice = payload['choices'][0]
            text = choice['message']['content']
            finish = choice.get('finish_reason')
        except Exception:
            raise ProviderError('响应结构不符合 /chat/completions 约定')
        usage = payload.get('usage') or {}
        tin = usage.get('prompt_tokens') or usage.get('input_tokens') or 0
        tout = usage.get('completion_tokens') or usage.get('output_tokens') or 0
        # 思考型模型（GLM-5.3/5.3-Flash 等）的 reasoning tokens 计入 output，
        # 单列记录以便审计截断风险；非思考模型通常为 0 或缺失。
        details = usage.get('completion_tokens_details') or {}
        reasoning_tok = details.get('reasoning_tokens')
        if reasoning_tok is None:
            reasoning_tok = 0
        # 价格未配置时必须记 None，不能记 0.0：
        # 0.0 意味着"这次调用的边际成本确实是零"，而缺价格意味着"不知道"。
        # 用 0.0 兜底会让成本表恒为零并且看起来像实测值，属静默伪造。
        priced = self.price_in is not None and self.price_out is not None
        cost = round((tin * self.price_in + tout * self.price_out) / 1e6, 6) \
            if priced else None
        # 服务端实际返回的模型标识：协议要求"实际版本以 API 响应为准"，
        # 只记录请求侧 EXP2_MODEL 等于用自己的声明替代观测，无法发现被路由到别的版本。
        served = payload.get('model')
        return {
            'raw_text': text,
            'model': served or self.model,
            'model_declared': self.model,
            'model_version': self.model_version,
            'finish_reason': finish,
            'actual_input_tokens': tin,
            'actual_output_tokens': tout,
            'reasoning_tokens': reasoning_tok,
            'latency_ms': latency,
            'cost_usd': cost,
            'pricing_configured': priced,
            # 审计字段：本次调用实际使用的参数形态与内部重试次数
            'token_param_used': self.token_param,
            'temperature_sent': (None if self.drop_temperature else temperature),
            'internal_attempts': internal_attempts,
            'extra_body_sent': self.extra_body,
            'raw_payload': payload,
        }


def make_provider(kind, **kw):
    if kind == 'mock':
        return MockProvider()
    if kind in ('openai', 'openai_compat'):
        return OpenAICompatProvider(**kw)
    raise ProviderError(f'未知 provider: {kind}')
