"""417: strict intake_review top-level diagnostics on the normal messages path.

Public synthetic responses only. No approved/Store business seeds, real models,
HTTP, Dify or private candidates.
"""
import copy
import json
from decimal import Decimal

import httpx
import pytest

from test_api import client
from test_intake import new, review
from test_task_budget import provider
from app import main

LONG_KEY = 'sk-' + 'x' * 400
LONG_VALUE = 'private-' + 'y' * 400


@pytest.fixture(autouse=True)
def forbid_417_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('417 合同检查不得访问真实 HTTP、Dify 或模型')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main.DifyClient, 'request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


def prepared(client):
    t = new(client)
    p = provider(client)
    return client.patch(f"/api/tasks/{t['id']}", json={'configuration': {'assistant_provider_id': p['id']}}).json()


def respond(client, task, value, monkeypatch, patch=None):
    calls = []

    async def model(*args, **kwargs):
        context = json.loads(args[2][1]['content'].split('当前任务资料：', 1)[1])
        outline = context['intake_response_outline']
        assert outline['review_fields'] == ['schema_version', 'checks', 'questions']
        assert isinstance(outline.get('review_rule'), str) and outline['review_rule'].strip()
        calls.append(1)
        body = {'message': '公开合成需求检查回复。', 'requirements_patch': patch or {}, 'intake_review': value}
        return json.dumps(body, ensure_ascii=False), {'prompt_tokens': 11, 'completion_tokens': 7}

    monkeypatch.setattr(main, 'call_model', model)
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '按公开合成合同核对顶层结构。'})
    assert response.status_code == 200, response.text
    assert calls == [1]
    return response.json()


def seeded(client, monkeypatch):
    """Apply one valid needs_input review through the normal path; no business seed."""
    task = prepared(client)
    value = review(task, 'exceptions')
    applied = respond(client, task, value, monkeypatch)
    assert applied['intake_review']['review'] == value
    saved = client.get(f"/api/tasks/{task['id']}").json()
    assert saved['intake_review']['review'] == value
    assert saved['intake_required'] is True and saved['requirements_confirmed'] is False
    return saved


def extra_note(value):
    value['questions_note'] = '解释只应放在根message'
    return value


def malicious_key(value):
    value[LONG_KEY] = LONG_VALUE
    return value


def missing_checks(value):
    value.pop('checks')
    return value


def missing_and_extra(value):
    value.pop('checks')
    value['questions_note'] = '注释不作为缺键的替代'
    return value


def root_list(value):
    return ['schema_version', 'checks', 'questions']


def root_text(value):
    return 'intake_review'


def schema_bool(value):
    value['schema_version'] = True
    return value


def schema_float(value):
    value['schema_version'] = 1.0
    return value


def schema_other_int(value):
    value['schema_version'] = 2
    return value


def assert_rejected(client, baseline, result, expected, absent):
    assert result['requirements'] == baseline['requirements']
    assert result['revision'] == baseline['revision']
    assert result.get('intake_review') == baseline.get('intake_review')
    assert result['requirements_confirmed'] is False and result['intake_required'] is True
    attempts = result['interview_attempts']
    assert len(attempts) == len(baseline.get('interview_attempts') or []) + 1
    assert attempts[-1]['applied'] is False
    note = result['messages'][-1]
    assert note['source'] == 'system' and '未自动重试' in note['content']
    for text in (note['content'], attempts[-1]['reason']):
        assert expected in text
        for item in absent:
            assert item not in text
    after = client.get(f"/api/tasks/{baseline['id']}").json()
    assert after['requirements'] == baseline['requirements']
    assert after['revision'] == baseline['revision']
    assert after['intake_review'] == baseline['intake_review']
    state = client.get(f"/api/tasks/{baseline['id']}/intake").json()
    assert state['record'] == baseline['intake_review'] and state['can_confirm'] is False
    confirm = client.post(f"/api/tasks/{baseline['id']}/confirm", json={'revision': after['revision'], 'kind': 'requirements'})
    assert confirm.status_code == 422, confirm.text


@pytest.mark.parametrize('mutate,expected,absent', [
    (extra_note, '不接受额外字段', ()),
    (malicious_key, '不接受额外字段', (LONG_KEY, LONG_VALUE)),
    (missing_checks, '缺少必需字段：checks', ()),
    (missing_and_extra, '缺少必需字段：checks', ('不接受额外字段',)),
    (root_list, '必须是 JSON 对象', ()),
    (root_text, '必须是 JSON 对象', ()),
    (schema_bool, '必须为整数 1', ()),
    (schema_float, '必须为整数 1', ()),
    (schema_other_int, '必须为整数 1', ()),
])
def test_invalid_top_level_structure_is_rejected_without_apply_or_retry(client, monkeypatch, mutate, expected, absent):
    baseline = seeded(client, monkeypatch)
    ledger_before = client.get(f"/api/tasks/{baseline['id']}/budget").json()
    value = mutate(copy.deepcopy(baseline['intake_review']['review']))
    result = respond(client, baseline, value, monkeypatch, patch={'goal': '错误结果'})
    assert_rejected(client, baseline, result, expected, absent)
    ledger_after = client.get(f"/api/tasks/{baseline['id']}/budget").json()
    assert ledger_after['entries'][:len(ledger_before['entries'])] == ledger_before['entries']
    assert len(ledger_after['entries']) == len(ledger_before['entries']) + 1
    latest = ledger_after['entries'][-1]
    assert latest['status'] == 'settled' and Decimal(str(latest['charged_usd'])) > 0


def test_valid_strict_review_still_applies_and_gate_stays_closed(client, monkeypatch):
    task = prepared(client)
    value = review(task)
    result = respond(client, task, value, monkeypatch)
    saved = client.get(f"/api/tasks/{task['id']}").json()
    assert result['intake_review']['review'] == value
    assert saved['intake_review']['review'] == value
    assert saved['intake_required'] is True and saved['requirements_confirmed'] is False
    assert not saved.get('interview_attempts')
    state = client.get(f"/api/tasks/{task['id']}/intake").json()
    assert state['reviewed'] is True and state['record']['source'] == 'model'
    ledger = client.get(f"/api/tasks/{task['id']}/budget").json()
    assert len(ledger['entries']) == 1 and ledger['entries'][0]['status'] == 'settled'
