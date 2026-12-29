"""456: model intake evidence must be visible in the sources actually sent.

All transports are faked and real HTTP is forbidden. Business state is created
only through the public HTTP API on a temporary Store.
"""
import copy
import json

import httpx
import pytest

from test_api import client
from test_task_budget import provider
from app import main
from app.intake import topics

GOAL = '把单条文本转成大写，仅处理这一次文本转换。'
USAGE = {'prompt_tokens': 100, 'completion_tokens': 20}
TAIL = '公开合成尾段唯一校验串：四五六号约束。'
LONG = '公开合成先前需求。' + '填' * 6100 + TAIL
PREFIX_QUOTE = LONG[:40]


@pytest.fixture(autouse=True)
def forbid_external(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('456 checks must use only fake model transports and a temporary Store')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main.DifyClient, 'request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


def blank(client):
    t = client.post('/api/tasks', json={'name': '来源发送范围456', 'app_type': 'workflow'}).json()
    assert t['intake_required'] and not any(t['requirements'].values())
    return t


def proposed_with_goal(task):
    proposed = copy.deepcopy(task)
    proposed['requirements']['goal'] = GOAL
    return proposed


def review_value(task, goal_evidence):
    rows = []
    questions = []
    for row in topics(task):
        if row['id'] == 'goal':
            rows.append({'topic': 'goal', 'status': 'complete', 'detail': '用户本轮说明已明确目标。', 'evidence': [goal_evidence]})
        else:
            rows.append({'topic': row['id'], 'status': 'needs_input', 'detail': '尚待明确。', 'evidence': []})
            if len(questions) < 3:
                questions.append({'topic': row['id'], 'question': row['question'], 'recommendation': '请补充明确规则。', 'reason': '避免默认方案替代业务决定。', 'experience': '明确后才能按预期设计。', 'cost': '取决于选择，当前待核对。', 'manual_work': '补充说明或明确不适用。'})
    return {'schema_version': 1, 'checks': rows, 'questions': questions}


def model_payload(current, evidence):
    proposed = proposed_with_goal(current)
    return {'message': '已按用户原始说明整理目标，请复核当前修订。', 'requirements_patch': {'goal': GOAL}, 'intake_review': review_value(proposed, evidence)}


def model_context(messages):
    prompt = messages[1]['content']
    assert prompt.startswith('当前任务资料：')
    return json.loads(prompt.removeprefix('当前任务资料：'))


def assert_rejected_candidate(client, saved, before_task, quote):
    assert saved['requirements'] == before_task['requirements']
    assert saved['revision'] == before_task['revision']
    assert saved.get('intake_review') == before_task.get('intake_review')
    note = saved['messages'][-1]['content']
    for text in ('需求来源引文不存在', '来源未发送', '逐项人工复核', '非模型验证', '不自动重试'):
        assert text in note
    assert quote not in note
    attempt = saved['interview_attempts'][-1]
    assert attempt['applied'] is False and attempt['rejection_code'] == 'source_evidence_not_sent'
    assert attempt['reason'] == note and quote not in attempt['reason']
    entries = main.budgets.get(before_task['id'])['entries']
    assert len(entries) == 1 and entries[0]['status'] == 'settled'
    current = copy.deepcopy(main.get_task(before_task['id']))
    index = len(saved['interview_attempts']) - 1
    base = f"/api/tasks/{before_task['id']}/saved-intake-candidates/{index}"
    preview = client.post(base + '/preview', json={'revision': saved['revision']})
    assert preview.status_code == 422, preview.text
    detail = preview.json()['detail']
    assert '不能通过保存候选预览或恢复绕过' in detail and '逐项人工复核' in detail
    assert quote not in detail and quote not in preview.text
    adopt = client.post(base + '/adopt', json={'revision': saved['revision'], 'review_token': 'a' * 64, 'acknowledge_unconfirmed': True})
    assert adopt.status_code == 422 and quote not in adopt.text
    assert main.get_task(before_task['id']) == current


def long_history(client):
    task = blank(client)
    first = client.post(f"/api/tasks/{task['id']}/messages", json={'content': LONG})
    assert first.status_code == 200, first.text
    task = first.json()
    provider(client)
    old = next(i for i, m in enumerate(task['messages']) if m.get('role') == 'user' and m.get('content') == LONG)
    return task, old


def test_full_history_tail_only_in_history_is_accepted(client, monkeypatch):
    task, old = long_history(client)
    seen = []

    async def model(provider, key, messages, **kwargs):
        current = main.get_task(task['id'])
        context = model_context(messages)
        seen.append((context, copy.deepcopy(messages)))
        source = next(row for row in context['intake_sources'] if row['kind'] == 'message' and row['id'] == str(old))
        assert source['excerpt_truncated'] is True and TAIL not in source['text']
        assert any(TAIL in row['content'] for row in messages[2:])
        return json.dumps(model_payload(current, {'kind': 'message', 'id': str(old), 'quote': TAIL}), ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '请核对先前需求尾段。', 'compact_history': False})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['requirements']['goal'] == GOAL and saved['revision'] == task['revision'] + 1
    assert saved['intake_review']['source'] == 'model'
    goal = next(row for row in saved['intake_review']['review']['checks'] if row['topic'] == 'goal')
    assert goal['evidence'] == [{'kind': 'message', 'id': str(old), 'quote': TAIL}]
    assert len(seen) == 1


def test_compact_history_tail_absent_from_sources_and_history_is_rejected_and_recovery_blocked(client, monkeypatch):
    task, old = long_history(client)
    calls = []

    async def model(provider, key, messages, **kwargs):
        current = main.get_task(task['id'])
        calls.append(1)
        context = model_context(messages)
        source = next(row for row in context['intake_sources'] if row['kind'] == 'message' and row['id'] == str(old))
        assert source['excerpt_truncated'] is True and TAIL not in source['text']
        assert all(TAIL not in row['content'] for row in messages[2:])
        return json.dumps(model_payload(current, {'kind': 'message', 'id': str(old), 'quote': TAIL}), ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    before = copy.deepcopy(main.get_task(task['id']))
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '请核对先前需求尾段。', 'compact_history': True})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert calls == [1]
    assert_rejected_candidate(client, saved, before, TAIL)


def test_compact_history_visible_prefix_is_accepted(client, monkeypatch):
    task, old = long_history(client)

    async def model(provider, key, messages, **kwargs):
        current = main.get_task(task['id'])
        return json.dumps(model_payload(current, {'kind': 'message', 'id': str(old), 'quote': PREFIX_QUOTE}), ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '请核对先前需求开头。', 'compact_history': True})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['requirements']['goal'] == GOAL and saved['intake_review']['source'] == 'model'


def test_message_visible_only_in_intake_sources_is_accepted(client, monkeypatch):
    task = blank(client)
    for turn in range(8):
        response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': f'公开合成第{turn}轮说明。'})
        assert response.status_code == 200, response.text
    task = client.get(f"/api/tasks/{task['id']}").json()
    old = next(i for i, m in enumerate(task['messages']) if m.get('role') == 'user' and m.get('content') == '公开合成第0轮说明。')
    start = max(0, len(task['messages']) + 1 - 12)
    assert old < start
    provider(client)
    seen = []

    async def model(provider, key, messages, **kwargs):
        current = main.get_task(task['id'])
        context = model_context(messages)
        seen.append(messages)
        source = next(row for row in context['intake_sources'] if row['kind'] == 'message' and row['id'] == str(old))
        assert source['text'] == '公开合成第0轮说明。' and source['excerpt_provided'] is True
        assert all('公开合成第0轮说明。' not in row['content'] for row in messages[2:])
        return json.dumps(model_payload(current, {'kind': 'message', 'id': str(old), 'quote': '公开合成第0轮说明。'}), ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '请核对较早说明。', 'compact_history': True})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['requirements']['goal'] == GOAL and saved['intake_review']['source'] == 'model'
    assert len(seen) == 1


def test_wrong_message_source_is_rejected(client, monkeypatch):
    task = blank(client)
    first = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '来源甲公开原话。'})
    assert first.status_code == 200, first.text
    task = first.json()
    provider(client)

    async def model(provider, key, messages, **kwargs):
        current = main.get_task(task['id'])
        wrong = len(current['messages']) - 1
        return json.dumps(model_payload(current, {'kind': 'message', 'id': str(wrong), 'quote': '来源甲公开原话。'}), ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    before = copy.deepcopy(main.get_task(task['id']))
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '来源乙公开原话。'})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['requirements'] == before['requirements'] and saved['revision'] == before['revision']
    assert saved.get('intake_review') is None
    note = saved['messages'][-1]['content']
    assert '需求来源引文不存在' in note and '来源甲公开原话' not in note
    preview = client.post(f"/api/tasks/{task['id']}/saved-intake-candidates/{len(saved['interview_attempts']) - 1}/preview", json={'revision': saved['revision']})
    assert preview.status_code == 422 and '来源甲公开原话' not in preview.text


def test_decision_beyond_latest_16_is_rejected_and_recovery_blocked(client, monkeypatch):
    task = blank(client)
    task['intake_history'] = [{'source': 'user_declared', 'answers': {'goal': f'公开裁定唯一编号{i:02d}'}} for i in range(17)]
    main.save_task(task)
    provider(client)
    quote = '公开裁定唯一编号00'
    calls = []

    async def model(provider, key, messages, **kwargs):
        current = main.get_task(task['id'])
        calls.append(1)
        context = model_context(messages)
        decision_ids = {row['id'] for row in context['intake_sources'] if row['kind'] == 'decision' and row['excerpt_provided']}
        assert '0:goal' not in decision_ids and len(decision_ids) == 16
        return json.dumps(model_payload(current, {'kind': 'decision', 'id': '0:goal', 'quote': quote}), ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    before = copy.deepcopy(main.get_task(task['id']))
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '请核对已保存裁定。'})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert calls == [1]
    assert_rejected_candidate(client, saved, before, quote)


def test_decision_without_body_in_shared_budget_is_rejected_and_recovery_blocked(client, monkeypatch):
    task = blank(client)
    quote = '公开裁定共享限额引文。'
    standard = [row['id'] for row in topics(task)]
    answers = {key: '公' * 3000 for key in standard}
    answers['goal'] = quote + '公' * (3000 - len(quote))
    state = client.get(f"/api/tasks/{task['id']}/intake").json()
    manual = client.post(f"/api/tasks/{task['id']}/intake/manual", json={
        'revision': task['revision'], 'context_token': state['context_token'], 'answers': answers, 'acknowledge_review': True,
    })
    assert manual.status_code == 200, manual.text
    task = manual.json()
    provider(client)
    calls = []

    async def model(provider, key, messages, **kwargs):
        current = main.get_task(task['id'])
        calls.append(1)
        rows = [row for row in model_context(messages)['intake_sources'] if row['kind'] == 'decision']
        assert rows and all(row['text'] == '' and row['excerpt_provided'] is False for row in rows)
        return json.dumps(model_payload(current, {'kind': 'decision', 'id': '0:goal', 'quote': quote}), ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    before = copy.deepcopy(main.get_task(task['id']))
    response = client.post(f"/api/tasks/{task['id']}/messages", json={'content': '请核对已保存裁定。'})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert calls == [1]
    assert_rejected_candidate(client, saved, before, quote)
