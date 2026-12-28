"""454/FR06-09: model intake material quotes must come from the exact excerpts sent.

All model/Dify transports are faked and real HTTP is forbidden. Business state is
seeded only through the normal public HTTP API on a temporary Store.
"""
import copy
import json

import httpx
import pytest

from test_api import client, planning_provider
from app import main

USAGE = {'prompt_tokens': 100, 'completion_tokens': 30}

B_NAME = 'public-shared-name-b.txt'
B_LEAD = '公开合成材料B开头。'
A_QUOTE = '公开合成材料A：现行示例期限为 30 天。'
MATERIAL_A = A_QUOTE + '仅用于公开合成测试。'
B_CROSS_QUOTE = '跨12000边界的公开合成引文：十五天已撤回。'
B_TAIL_QUOTE = '材料B尾段唯一引文：旧规则十五天不再适用。'
B_SHARED_QUOTE = '同名另一材料也含有的引文：仅供核对。'
_B_FILL_LEN = 12000 - len(B_LEAD) - 5
MATERIAL_B = (
    B_LEAD + '填' * _B_FILL_LEN + B_CROSS_QUOTE
    + '中段公开填充。' * 800 + B_TAIL_QUOTE + B_SHARED_QUOTE
)
MATERIAL_C = '公开合成同名材料C：' + B_SHARED_QUOTE + '仅用于公开合成测试。'
D_TAIL_QUOTE = '材料D被上下文上限截断的引文：不应被模型引用。'
MATERIAL_D = '公开合成材料D开头。' + '丁' * 13000 + D_TAIL_QUOTE
E_QUOTE = '材料E因共同24000上限完全未发送的引文：仅供核对。'
MATERIAL_E = E_QUOTE + '仅用于公开合成测试。'
REQ = {
    'goal': '根据上传的公开合成资料明确示例期限。',
    'audience': '内部演示用户。',
    'input': '必填文本问题 query。',
    'output': '返回一段示例期限说明。',
    'rules': '以公开合成资料A为准，示例期限为 30 天。',
    'knowledge': '只使用上传的公开合成资料，不访问外部服务。',
    'exceptions': '资料未覆盖时回答「资料未覆盖」。',
    'tests': '提问期限应回答 30 天。',
}
MESSAGE = '\n'.join(REQ.values())
GUESSED_RULES = '模型猜测的未发送规则：十五天。'


@pytest.fixture(autouse=True)
def forbid_transport(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('454 must use only fake model/Dify transports and a temporary Store')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main.DifyClient, 'request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


def _ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def _upload(client, task, name, text):
    before = {row['id'] for row in task['materials']}
    response = client.post(
        f"/api/tasks/{task['id']}/materials",
        files={'file': (name, text.encode('utf-8'), 'text/plain')},
        data={'expected_revision': str(task['revision'])},
    )
    task = _ok(response)
    material = next(row for row in task['materials'] if row['id'] not in before)
    assert material['name'] == name
    assert material['status'] == 'parsed' and material['text'] == text
    return task, material


def _reference(client, task, material):
    response = client.patch(
        f"/api/tasks/{task['id']}/materials/{material['id']}",
        json={'revision': task['revision'], 'reference_mode': 'borrow'},
    )
    return _ok(response)


def _setup(client):
    planning_provider(client)
    created = client.post('/api/tasks', json={'name': '454公开合成材料发送范围', 'app_type': 'workflow'})
    assert created.status_code == 201, created.text
    task = created.json()
    task, a = _upload(client, task, 'public-a.txt', MATERIAL_A)
    task, b = _upload(client, task, B_NAME, MATERIAL_B)
    task, c = _upload(client, task, B_NAME, MATERIAL_C)
    task, d = _upload(client, task, 'public-d.txt', MATERIAL_D)
    task, e = _upload(client, task, 'public-e.txt', MATERIAL_E)
    for material in (a, b, c, d, e):
        task = _reference(client, task, material)
    return task, {'a': a, 'b': b, 'c': c, 'd': d, 'e': e}


def _review(context, material_refs=()):
    topics = [row['id'] for row in context['intake_standard']]
    message = next(
        row for row in context['intake_sources']
        if row['kind'] == 'message' and row['text'] == MESSAGE
    )
    checks = []
    for topic in topics:
        evidence = [{'kind': 'message', 'id': message['id'], 'quote': REQ[topic]}]
        if topic == 'rules':
            evidence.extend({'kind': 'material', 'id': material_id, 'quote': quote}
                            for material_id, quote in material_refs)
        checks.append({
            'topic': topic,
            'status': 'complete',
            'detail': '公开合成材料核对说明。',
            'evidence': evidence,
        })
    return {'schema_version': 1, 'checks': checks, 'questions': []}


def _model_context(messages):
    prompt = messages[1]['content']
    assert prompt.startswith('当前任务资料：')
    return json.loads(prompt.removeprefix('当前任务资料：'))


def test_sent_material_quotes_succeed_through_normal_http(client, monkeypatch):
    task, materials = _setup(client)
    url = f"/api/tasks/{task['id']}"
    contexts, calls = [], []

    async def model(provider, key, messages, **kwargs):
        context = _model_context(messages)
        contexts.append(copy.deepcopy(context))
        calls.append('interview')
        review = _review(context, [
            (materials['a']['id'], A_QUOTE),
            (materials['b']['id'], B_LEAD),
        ])
        return json.dumps({
            'message': '已按本次实际发送的材料片段核对。',
            'requirements_patch': dict(REQ),
            'intake_review': review,
        }, ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    response = client.post(f'{url}/messages', json={'revision': task['revision'], 'content': MESSAGE})
    saved = _ok(response)
    assert saved['requirements'] == REQ
    assert calls == ['interview']
    rows = {row['id']: row for row in contexts[0]['materials']}
    assert A_QUOTE in rows[materials['a']['id']]['text']
    assert rows[materials['b']['id']]['text'] == MATERIAL_B[:12000]
    assert rows[materials['b']['id']]['excerpt_truncated'] is True and B_LEAD in rows[materials['b']['id']]['text']
    intake = _ok(client.get(f'{url}/intake'))
    assert intake['can_confirm'] is True and intake['stale'] is False
    rules_check = next(row for row in intake['record']['review']['checks'] if row['topic'] == 'rules')
    assert any(ref['kind'] == 'material' and ref['id'] == materials['a']['id'] and ref['quote'] == A_QUOTE
               for ref in rules_check['evidence'])
    entries = _ok(client.get(f'{url}/budget'))['entries']
    assert len(entries) == 1 and entries[0]['status'] == 'settled' and entries[0]['usage'] == USAGE


REJECT_CASES = [
    ('tail_truncated', 'b', B_TAIL_QUOTE),
    ('cross_12000_boundary', 'b', B_CROSS_QUOTE),
    ('shared_24000_omitted', 'e', E_QUOTE),
    ('same_name_other_id', 'b', B_SHARED_QUOTE),
]


@pytest.mark.parametrize('case,material_key,quote', REJECT_CASES)
def test_unsent_material_quote_rejected_and_preserves_records(client, monkeypatch, case, material_key, quote):
    task, materials = _setup(client)
    url = f"/api/tasks/{task['id']}"
    contexts, calls = [], []

    async def model(provider, key, messages, **kwargs):
        context = _model_context(messages)
        contexts.append(copy.deepcopy(context))
        calls.append('interview')
        if len(calls) == 1:
            review = _review(context, [
                (materials['a']['id'], A_QUOTE),
                (materials['b']['id'], B_LEAD),
            ])
            return json.dumps({
                'message': '先建立已保存的核对记录。',
                'requirements_patch': dict(REQ),
                'intake_review': review,
            }, ensure_ascii=False), USAGE
        if len(calls) == 2:
            review = _review(context, [(materials[material_key]['id'], quote)])
            return json.dumps({
                'message': '试图引用未发送的材料正文。',
                'requirements_patch': {'rules': GUESSED_RULES},
                'intake_review': review,
            }, ensure_ascii=False), USAGE
        pytest.fail('拒绝后不得自动重试')

    monkeypatch.setattr(main, 'call_model', model)
    first = client.post(f'{url}/messages', json={'revision': task['revision'], 'content': MESSAGE})
    assert _ok(first)['requirements'] == REQ
    before_task = _ok(client.get(url))
    before_intake = _ok(client.get(f'{url}/intake'))
    assert before_intake['can_confirm'] is True and before_intake['record']
    before_budget = _ok(client.get(f'{url}/budget'))
    before_entries = copy.deepcopy(before_budget['entries'])
    before_attempts = copy.deepcopy(before_task.get('interview_attempts', []))
    assert len(before_entries) == 1

    response = client.post(f'{url}/messages', json={
        'revision': before_task['revision'],
        'content': '请根据实际发送的材料重新核对规则。',
    })
    failed = _ok(response)
    assert calls == ['interview', 'interview']

    rows = {row['id']: row for row in contexts[0]['materials']}
    assert rows[materials['b']['id']]['text'] == MATERIAL_B[:12000]
    assert B_CROSS_QUOTE not in rows[materials['b']['id']]['text']
    assert B_TAIL_QUOTE not in rows[materials['b']['id']]['text']
    assert rows[materials['c']['id']]['name'] == B_NAME
    assert B_SHARED_QUOTE in rows[materials['c']['id']]['text']
    assert rows[materials['e']['id']]['text'] == ''
    assert rows[materials['e']['id']]['excerpt_truncated'] is True

    attempt = failed['interview_attempts'][-1]
    note = failed['messages'][-1]['content']
    assert attempt['applied'] is False and attempt['revision'] == before_task['revision']
    assert attempt['reason'] == note
    assert '模型需求检查未通过' in attempt['reason'] and 'rules' in attempt['reason']
    assert '拆分材料' in attempt['reason'] and '人工核对' in attempt['reason']
    assert '未自动重试' in attempt['reason'] or '不会自动重试' in attempt['reason']
    assert quote not in attempt['reason'] and quote not in note
    assert GUESSED_RULES not in attempt['reason']
    assert failed['interview_attempts'][:-1] == before_attempts
    assert failed['requirements'] == REQ
    assert failed['configuration'] == before_task['configuration']
    assert failed['requirements_confirmed'] == before_task['requirements_confirmed']
    after_intake = _ok(client.get(f'{url}/intake'))
    assert after_intake['record'] == before_intake['record']
    after_entries = _ok(client.get(f'{url}/budget'))['entries']
    assert after_entries[:len(before_entries)] == before_entries
    assert len(after_entries) == len(before_entries) + 1
    assert after_entries[-1]['status'] == 'settled' and after_entries[-1]['usage'] == USAGE
