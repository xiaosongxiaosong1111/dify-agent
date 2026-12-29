"""Bounded previous-source comparison for same-ID conflict rechecks.

Uses only public HTTP APIs against the temporary Store fixture; model calls are
replaced locally and all real HTTP/model access is forbidden.
"""
import copy
import json

import httpx
import pytest

from test_api import approved, client
from app import main


@pytest.fixture(autouse=True)
def forbid_recheck_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('来源变动对比检查不得访问真实 HTTP 或调用真实模型')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


RULES = '退款期限为 7 天；其他规则保留。'
UPDATED_RULES = '退款期限为 10 天；其他规则保留。'
KNOWLEDGE = '资料说退款期限为 30 天。'
POLICY = '退款政策：退款期限为 45 天；其他规则保留。逾期按日收取费用。'
POLICY_QUOTES = ('退款期限为 45 天；其他规则保留。', '逾期按日收取费用。')
REASON = '资料已移除，我已复核其余现行来源并明确撤销这一失效条目。'


def prepared(client):
    task = approved(client)
    response = client.patch(f"/api/tasks/{task['id']}", json={'requirements': {'rules': RULES, 'knowledge': KNOWLEDGE}})
    assert response.status_code == 200, response.text
    task = response.json()
    response = client.post(f"/api/tasks/{task['id']}/materials", files={'file': ('policy.md', POLICY.encode('utf-8'), 'text/markdown')})
    assert response.status_code == 200, response.text
    task = response.json()
    material = task['materials'][-1]
    assert material['status'] == 'parsed' and material['text'] == POLICY
    return task, material


def row(conflict_id, sources):
    return {'id': conflict_id, 'title': '退款期限分歧', 'sources': sources, 'question': '本次按什么规则处理退款？',
            'recommended_option_id': 'A', 'recommendation_reason': '请用户决定，不自动判真。',
            'options': [
                {'id': 'A', 'label': '采用 10 天规则', 'requirements_patch': {'rules': UPDATED_RULES}, 'experience': '调整窗口', 'cost': '无', 'manual_work': '需要核对资料'},
                {'id': 'B', 'label': '保留 7 天规则', 'requirements_patch': {'rules': RULES}, 'experience': '采用 7 天窗口', 'cost': '无', 'manual_work': '需要核对资料'},
            ]}


def review(rows, notes='只核对本次给出的固定退款规则，事实由用户处理。'):
    return {'schema_version': 1, 'conflicts': rows, 'notes': notes}


def material_sources(material):
    return [{'kind': 'material', 'id': material['id'], 'quote': quote} for quote in POLICY_QUOTES]


def requirement_sources(task):
    return [{'kind': 'requirement', 'id': 'rules', 'quote': task['requirements']['rules']},
            {'kind': 'requirement', 'id': 'knowledge', 'quote': task['requirements']['knowledge']}]


def save(client, task, value):
    return client.post(f"/api/tasks/{task['id']}/conflicts", json={'revision': task['revision'], 'review': value})


def conflict_state(client, task):
    response = client.get(f"/api/tasks/{task['id']}/conflicts")
    assert response.status_code == 200, response.text
    return response.json()


def remove(client, task, material):
    response = client.delete(f"/api/tasks/{task['id']}/materials/{material['id']}", params={'revision': task['revision']})
    assert response.status_code == 200, response.text
    return response.json()


def test_manual_resave_keeps_previous_quotes_as_bounded_history(client):
    task, material = prepared(client)
    initial = save(client, task, review([row('C1', material_sources(material))]))
    assert initial.status_code == 200, initial.text
    saved = initial.json()
    assert conflict_state(client, saved)['source_changes'] is None

    changed = remove(client, saved, material)
    replacement = review([row('C1', requirement_sources(changed))])
    response = save(client, changed, replacement)
    assert response.status_code == 200, response.text
    updated = response.json()

    ref = updated['conflict_review']['source_changes_ref']
    assert set(ref) == {'schema_version', 'kind', 'previous_version_id', 'previous_revision', 'previous_check_revision',
                        'previous_check_source', 'current_check_revision', 'current_check_source', 'carried_by'}
    assert ref['kind'] == 'conflict_source_changes' and ref['carried_by'] is None
    assert ref['previous_check_source'] == 'manual' and ref['current_check_source'] == 'manual'
    assert ref['previous_check_revision'] == saved['conflict_review']['origin_revision']
    assert ref['current_check_revision'] == updated['revision'] == updated['conflict_review']['origin_revision']
    assert ref['previous_revision'] == changed['revision']
    assert not any(quote in json.dumps(ref, ensure_ascii=False) for quote in POLICY_QUOTES)
    assert updated['conflict_review']['review'] == replacement

    current = conflict_state(client, updated)
    changes = current['source_changes']
    assert changes['available'] is True and changes['carried_by'] is None
    assert changes['previous_check'] == {'revision': saved['conflict_review']['origin_revision'], 'source': 'manual'}
    assert changes['current_check'] == {'revision': updated['revision'], 'source': 'manual'}
    assert len(changes['rows']) == 1
    diff = changes['rows'][0]
    assert diff['conflict_id'] == 'C1' and diff['no_common_source'] is True
    assert [source['quote'] for source in diff['removed']] == list(POLICY_QUOTES)
    assert all(set(source) == {'kind', 'id', 'quote'} and source['kind'] == 'material' and source['id'] == material['id'] for source in diff['removed'])
    assert [source['quote'] for source in diff['added']] == [task['requirements']['rules'], task['requirements']['knowledge']]
    assert diff['quote_changes'] == []
    assert current['task_id'] == updated['id'] and current['revision'] == updated['revision']


def test_model_recheck_records_previous_and_model_results_without_network(client, monkeypatch):
    task, material = prepared(client)
    saved = save(client, task, review([row('C1', material_sources(material))]))
    assert saved.status_code == 200, saved.text
    saved = saved.json()
    changed = remove(client, saved, material)

    provider = client.post('/api/providers', json={'name': '隔离来源变动模型', 'provider': 'openai-compatible', 'base_url': 'https://model.invalid/v1', 'model': 'fixture-model', 'api_key': 'fixture-only', 'pricing': {'input_per_million_usd': 1, 'output_per_million_usd': 1}})
    assert provider.status_code == 201, provider.text
    response = client.patch(f"/api/tasks/{changed['id']}", json={'configuration': {'assistant_provider_id': provider.json()['id']}})
    assert response.status_code == 200, response.text
    changed = response.json()
    candidate = review([row('C1', requirement_sources(changed))])
    calls = []

    async def model(*args, **kwargs):
        calls.append(copy.deepcopy(args[2]))
        return json.dumps(candidate, ensure_ascii=False), {'prompt_tokens': 50, 'completion_tokens': 80}

    monkeypatch.setattr(main, 'call_model', model)
    response = client.post(f"/api/tasks/{changed['id']}/conflicts/generate", json={'revision': changed['revision']})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert len(calls) == 1 and updated['conflict_review']['source'] == 'model'

    changes = conflict_state(client, updated)['source_changes']
    assert changes['available'] is True
    assert changes['previous_check'] == {'revision': saved['conflict_review']['origin_revision'], 'source': 'manual'}
    assert changes['current_check'] == {'revision': updated['revision'], 'source': 'model'}
    diff = changes['rows'][0]
    assert diff['conflict_id'] == 'C1' and diff['no_common_source'] is True
    assert [source['quote'] for source in diff['removed']] == list(POLICY_QUOTES)
    assert [source['quote'] for source in diff['added']] == [changed['requirements']['rules'], changed['requirements']['knowledge']]
    assert updated['requirements'] == changed['requirements'] and not updated.get('conflict_decisions')


def test_unchanged_or_reordered_sources_do_not_create_diff(client):
    task, material = prepared(client)
    sources = [{'kind': 'requirement', 'id': 'rules', 'quote': task['requirements']['rules']},
               {'kind': 'requirement', 'id': 'knowledge', 'quote': task['requirements']['knowledge']},
               {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[0]}]
    saved = save(client, task, review([row('C1', sources)]))
    assert saved.status_code == 200, saved.text
    saved = saved.json()
    response = save(client, saved, review([row('C1', list(reversed(sources)))]))
    assert response.status_code == 200, response.text
    updated = response.json()
    assert 'source_changes_ref' not in updated['conflict_review']
    assert conflict_state(client, updated)['source_changes'] is None


def test_quote_change_is_reported_and_survives_deciding_one_of_two_rows(client):
    task, material = prepared(client)
    initial = [row('C1', [{'kind': 'requirement', 'id': 'rules', 'quote': RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[0]}]),
               row('C2', [{'kind': 'requirement', 'id': 'rules', 'quote': RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[1]}])]
    saved = save(client, task, review(initial))
    assert saved.status_code == 200, saved.text
    saved = saved.json()
    response = client.patch(f"/api/tasks/{task['id']}", json={'requirements': {'rules': UPDATED_RULES}})
    assert response.status_code == 200, response.text
    changed = response.json()
    replacement = [row('C1', [{'kind': 'requirement', 'id': 'rules', 'quote': UPDATED_RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[0]}]),
                   row('C2', [{'kind': 'requirement', 'id': 'rules', 'quote': UPDATED_RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[1]}])]
    response = save(client, changed, review(replacement))
    assert response.status_code == 200, response.text
    checked = response.json()
    changes = conflict_state(client, checked)['source_changes']
    assert [item['conflict_id'] for item in changes['rows']] == ['C1', 'C2']
    first = changes['rows'][0]
    assert first['no_common_source'] is False
    assert [source['quote'] for source in first['removed']] == [RULES]
    assert [source['quote'] for source in first['added']] == [UPDATED_RULES]
    assert first['quote_changes'] == [{'kind': 'requirement', 'id': 'rules', 'previous_quotes': [RULES], 'current_quotes': [UPDATED_RULES]}]

    state = conflict_state(client, checked)
    response = client.post(f"/api/tasks/{task['id']}/conflicts/decide", json={'revision': checked['revision'], 'review_token': state['review_token'], 'conflict_id': 'C1', 'option_id': 'A', 'acknowledge_review': True, 'acknowledge_replacement': True})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated['conflict_review']['source'] == 'user_decision'
    remaining = conflict_state(client, updated)['source_changes']
    assert remaining['available'] is True and remaining['carried_by'] == 'user_decision'
    assert remaining['previous_check'] == changes['previous_check'] and remaining['current_check'] == changes['current_check']
    assert [item['conflict_id'] for item in remaining['rows']] == ['C2']
    assert [source['quote'] for source in remaining['rows'][0]['removed']] == [RULES]
    assert remaining['rows'][0]['quote_changes'][0]['current_quotes'] == [UPDATED_RULES]


def test_dismissing_one_changed_row_keeps_remaining_history_and_is_distinct(client):
    task, material = prepared(client)
    saved = save(client, task, review([row('C1', [{'kind': 'requirement', 'id': 'rules', 'quote': RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[0]}]),
                                       row('C2', [{'kind': 'requirement', 'id': 'rules', 'quote': RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[1]}])]))
    assert saved.status_code == 200, saved.text
    saved = saved.json()
    response = client.patch(f"/api/tasks/{task['id']}", json={'requirements': {'rules': UPDATED_RULES}})
    assert response.status_code == 200, response.text
    changed = response.json()
    replacement = [row('C1', [{'kind': 'requirement', 'id': 'rules', 'quote': UPDATED_RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[0]}]),
                   row('C2', [{'kind': 'requirement', 'id': 'rules', 'quote': UPDATED_RULES}, {'kind': 'material', 'id': material['id'], 'quote': POLICY_QUOTES[1]}])]
    response = save(client, changed, review(replacement))
    assert response.status_code == 200, response.text
    checked = response.json()
    assert len(conflict_state(client, checked)['source_changes']['rows']) == 2

    removed = remove(client, checked, material)
    state = conflict_state(client, removed)
    response = client.post(f"/api/tasks/{task['id']}/conflicts/dismiss", json={'revision': removed['revision'], 'review_token': state['review_token'], 'conflict_id': 'C1', 'reason': REASON, 'acknowledge_review': True, 'acknowledge_dismissal': True})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated['conflict_review']['source'] == 'explicit_source_dismissal'
    changes = conflict_state(client, updated)['source_changes']
    assert changes['available'] is True and changes['carried_by'] == 'explicit_source_dismissal'
    assert [item['conflict_id'] for item in changes['rows']] == ['C2']
    assert [source['quote'] for source in changes['rows'][0]['removed']] == [RULES]
    assert changes['rows'][0]['quote_changes'][0]['previous_quotes'] == [RULES]


def test_unverifiable_version_reference_is_not_guessed(client):
    task, material = prepared(client)
    saved = save(client, task, review([row('C1', material_sources(material))]))
    assert saved.status_code == 200, saved.text
    saved = saved.json()
    changed = remove(client, saved, material)
    response = save(client, changed, review([row('C1', requirement_sources(changed))]))
    assert response.status_code == 200, response.text
    updated = response.json()
    assert conflict_state(client, updated)['source_changes']['available'] is True

    stored = copy.deepcopy(main.store.get('task', updated['id']))
    stored['conflict_review']['source_changes_ref']['previous_version_id'] = 'missing-version'
    main.store.put('task', updated['id'], stored)
    body = conflict_state(client, updated)
    changes = body['source_changes']
    assert changes['available'] is False and changes['rows'] == []
    assert '历史版本' in changes['reason']
    assert not any(quote in json.dumps(changes, ensure_ascii=False) for quote in POLICY_QUOTES)
    assert body['revision'] == updated['revision']
