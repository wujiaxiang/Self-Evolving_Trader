"""LLM 免费源优先：先走内置免费池，失败后再付费接口并明确提示。"""
import json

import pytest

from sim import llm


class Resp:
    def __init__(self, content='{"ok": true}', status=200):
        self.status_code = status
        self._content = content

    def json(self):
        return {'choices': [{'message': {'content': self._content}, 'finish_reason': 'stop'}],
                'usage': {'total_tokens': 3}}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(llm, 'FREE_POOL_ENABLED', True)
    monkeypatch.setattr(llm, 'OVERRIDE_KEY', '')
    monkeypatch.delenv('AI_API_KEY', raising=False)
    monkeypatch.setattr(llm.request_policy, 'matches', lambda base: False)
    llm.reset_free_pool_state()
    yield
    llm.reset_free_pool_state()


def free_ok(monkeypatch, calls):
    def fake(payload, send=None, validate=None, **kwargs):
        calls.append(kwargs.get('order'))
        return '{"ok": true}', {'total_tokens': 1}, 'stop'
    monkeypatch.setattr(llm.free_pool, 'try_free_pool', fake)


def free_none(monkeypatch, calls):
    def fake(payload, send=None, validate=None, **kwargs):
        calls.append(kwargs.get('order'))
        return None
    monkeypatch.setattr(llm.free_pool, 'try_free_pool', fake)


def test_free_pool_tried_first(monkeypatch):
    calls = []
    free_ok(monkeypatch, calls)
    monkeypatch.setattr(llm.httpx, 'post', lambda *a, **k: (_ for _ in ()).throw(AssertionError('不应走付费')))
    text, usage = llm.chat('s', 'u', max_tokens=64)
    assert text == '{"ok": true}' and usage == {'total_tokens': 1}
    assert len(calls) == 1
    assert llm.free_pool_status()['available'] is True


def test_free_pool_before_paid_custom_key(monkeypatch):
    calls = []
    free_none(monkeypatch, calls)
    monkeypatch.setattr(llm, '_key_default', lambda base: 'sk-test')
    monkeypatch.setattr(llm.httpx, 'post', lambda *a, **k: Resp())
    text, _ = llm.chat('s', 'u', max_tokens=64)
    assert text == '{"ok": true}'
    assert len(calls) == 1
    status = llm.free_pool_status()
    assert status['available'] is False and status['enabled'] is True


def test_no_free_source_and_no_key_prompts_paid_key(monkeypatch):
    calls = []
    free_none(monkeypatch, calls)
    monkeypatch.setattr(llm, '_key_default', lambda base: '')
    with pytest.raises(RuntimeError) as exc:
        llm.chat('s', 'u', max_tokens=8)
    message = str(exc.value)
    assert '免费模型池' in message and '付费 API Key' in message


def test_free_disabled_mentions_switch(monkeypatch):
    calls = []
    free_ok(monkeypatch, calls)
    monkeypatch.setattr(llm, 'FREE_POOL_ENABLED', False)
    monkeypatch.setattr(llm, '_key_default', lambda base: '')
    with pytest.raises(RuntimeError) as exc:
        llm.chat('s', 'u', max_tokens=8)
    assert 'TRADER_FREE_POOL=0' in str(exc.value) and '付费 API Key' in str(exc.value)
    assert calls == []


def test_free_pool_cooldown_skips_repeat_attempts(monkeypatch):
    calls = []
    free_none(monkeypatch, calls)
    monkeypatch.setattr(llm, '_key_default', lambda base: 'sk-test')
    monkeypatch.setattr(llm.httpx, 'post', lambda *a, **k: Resp())
    llm.chat('s', 'u', max_tokens=8)
    assert len(calls) == 1
    calls.clear()
    llm.chat('s', 'u', max_tokens=8)
    assert calls == []                       # 冷却期内不再反复试免费池


def test_stream_uses_free_pool_first(monkeypatch):
    monkeypatch.setattr(llm.free_pool, 'try_free_pool_stream',
                        lambda payload, **kw: ('{"ok": true}', {}, 'stop'))
    monkeypatch.setattr(llm.httpx, 'stream',
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError('不应走付费')))
    pieces = []
    text, _ = llm.chat_stream('s', 'u', max_tokens=64, on_piece=lambda p, k: pieces.append(p))
    assert text == '{"ok": true}'
    assert pieces                                 # 至少有心跳/思考提示


def test_model_config_exposes_free_status_without_secrets(monkeypatch):
    free_ok(monkeypatch, [])
    cfg = llm.model_config()
    free = cfg['free_pool']
    assert set(free) == {'enabled', 'lanes', 'candidates', 'available', 'last_error'}
    assert 'https' not in json.dumps(free).lower()
    assert 'lanes' in free and 'candidates' in free
