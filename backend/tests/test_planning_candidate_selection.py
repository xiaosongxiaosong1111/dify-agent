import copy
import json
import pytest
from test_api import client, forbid_api_external_calls
from test_replanning_changes import prepared
from app import main
from app.storage import Store
from app.planning_candidate_selection import changes


def setup(client, mode='workflow'):
    task, old = prepared(client)
    if mode == 'agent':
        old = {'schema_version': 1, 'system_prompt': 'original agent prompt', 'mode': 'text', 'model': {'name': 'original-model'}}
        task['agent_plan'] = copy.deepcopy(old); task['workflow_plan'] = None
    task['app_type'] = mode
    candidate = copy.deepcopy(old)
    if mode == 'agent':
        candidate['system_prompt'] = 'new agent prompt'; candidate['model']['name'] = 'unwanted-model'
    else:
        candidate['nodes'][1]['config']['system_prompt'] = 'the only requested prompt'
        candidate['nodes'][0]['config']['variables'][0]['type'] = 'paragraph'
        candidate['nodes'][1]['title'] = 'unwanted title'
    task['status'] = 'paused'; task['planning_runs'].append({'id': 'selection-run', 'revision': task['revision'], 'status': 'paused', 'kind': 'plan', 'last_candidate': candidate, 'attempts': [], 'stop_reason': 'replanning_review'})
    main.store.put('task', task['id'], task)
    return task, old, candidate


def read(client, task): return client.get(f"/api/tasks/{task['id']}/planning/selection-run/candidate-selection", params={'revision': task['revision']})


def compose(client, task, review, selected, **extra):
    return client.post(f"/api/tasks/{task['id']}/planning/selection-run/candidate-selection/compose", json={'revision': task['revision'], 'review_token': review['review_token'], 'selected_ids': selected} | extra)


def snapshot():
    with main.store.connect() as db: return list(db.execute('SELECT * FROM objects')), list(db.execute('SELECT * FROM secrets'))


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat', 'agent'])
def test_only_selected_prompt_composed_without_mutating_anything(client, mode):
    t, old, full = setup(client, mode); before = snapshot()
    r = read(client, t); assert r.status_code == 200, r.text
    review = r.json(); assert review['verification'] == 'explicit_candidate_difference_review' and not review['truncated']
    chosen = next(c for c in review['changes'] if c['path'][-1] == ('system_prompt'))
    assert chosen['before']['text'] != chosen['after']['text'] and chosen['operation'] == 'replace'
    r = compose(client, t, review, [chosen['id']]); assert r.status_code == 200, r.text
    result = r.json(); draft = json.loads(result['plan_text']); expected = copy.deepcopy(old)
    if mode == 'agent': expected['system_prompt'] = full['system_prompt']
    else: expected['nodes'][1]['config']['system_prompt'] = full['nodes'][1]['config']['system_prompt']
    assert draft == expected and draft != full
    assert result['selected_count'] == 1 and result['unselected_count'] >= 1
    assert not result['formal_plan_changed'] and not result['static_validated'] and not result['network_requested'] and not result['business_verified']
    assert result['app_type'] == mode and snapshot() == before
    assert Store(main.store.root).get('task', t['id'])['planning_runs'][-1]['last_candidate'] == full


@pytest.mark.parametrize('change', ['revision', 'baseline', 'candidate', 'requirements', 'config', 'pause_generation', 'run_active', 'run_kind', 'run_revision'])
def test_stale_sources_cannot_reuse_field_selection(client, change):
    t, old, full = setup(client); review = read(client, t).json(); chosen = review['changes'][0]['id']; current = main.store.get('task', t['id'])
    if change == 'revision': current['revision'] += 1
    elif change == 'baseline': current['workflow_plan']['nodes'][1]['title'] = 'edited'
    elif change == 'candidate': current['planning_runs'][-1]['last_candidate']['nodes'][1]['title'] = 'other candidate'
    elif change == 'requirements': current['requirements']['rules'] = 'changed rule'
    elif change == 'config': current['configuration']['temperature'] = 0.9
    elif change == 'pause_generation': current['pause_generation'] = 2
    elif change == 'run_active': current['planning_runs'][-1]['status'] = 'running'
    elif change == 'run_kind': current['planning_runs'][-1]['kind'] = 'repair'
    else: current['planning_runs'][-1]['revision'] -= 1
    main.store.put('task', t['id'], current); before = snapshot()
    r = compose(client, t, review, [chosen]); assert r.status_code in {409, 422}, r.text
    assert snapshot() == before


@pytest.mark.parametrize('bad', ['empty', 'duplicate', 'unknown', 'extra', 'bool_revision', 'bad_token'])
def test_invalid_selection_never_mutates_or_echoes(client, bad):
    t, _, _ = setup(client); review = read(client, t).json(); chosen = review['changes'][0]['id']; selected = [chosen]; extra = {}
    if bad == 'empty': selected = []
    elif bad == 'duplicate': selected = [chosen, chosen]
    elif bad == 'unknown': selected = ['NOT-A-FIELD']
    elif bad == 'extra': extra['secret'] = 'DO-NOT-ECHO'
    elif bad == 'bool_revision': extra['revision'] = True
    else: extra['review_token'] = 'DO-NOT-ECHO'
    before = snapshot(); r = compose(client, t, review, selected, **extra)
    assert r.status_code in {409, 422} and 'DO-NOT-ECHO' not in r.text and snapshot() == before


def test_type_exactness_add_remove_and_lists_are_explicit_groups(client):
    t, old, full = setup(client); current = main.store.get('task', t['id'])
    old = {'nodes': [{'id': 'node', 'config': {'precise': 900719925474099312345, 'flag': True, 'items': [1, 2], 'removed': 'original'}}]}
    full = copy.deepcopy(old); cfg = full['nodes'][0]['config']; cfg.update(precise=900719925474099312346, flag=1, items=[2, 1], added=None); del cfg['removed']
    current['workflow_plan'] = old; current['planning_runs'][-1]['last_candidate'] = full; main.store.put('task', t['id'], current)
    review = read(client, t).json(); assert len(review['changes']) == 5
    precise = next(c for c in review['changes'] if c['path'][-1] == 'precise'); assert '900719925474099312346' in precise['after']['text']
    assert next(c for c in review['changes'] if c['path'][-1] == 'items')['whole_list']
    result = compose(client, t, review, [c['id'] for c in review['changes']]).json()
    assert json.loads(result['plan_text']) == full and '900719925474099312346' in result['plan_text'] and result['unselected_count'] == 0


def test_node_reorder_is_whole_list_never_positional_mix():
    old = {'nodes': [{'id': 'a', 'config': {'x': 1}}, {'id': 'b', 'config': {'x': 2}}]}
    candidate = {'nodes': list(reversed(old['nodes']))}
    rows = changes(old, candidate); assert len(rows) == 1 and rows[0]['path'] == ['nodes'] and rows[0]['whole_list']


@pytest.mark.parametrize('bad', ['too_many', 'credential', 'deep', 'missing_baseline'])
def test_unreadable_or_sensitive_source_stops_without_partial_review(client, bad):
    t, old, full = setup(client); current = main.store.get('task', t['id'])
    if bad == 'too_many':
        current['workflow_plan'] = {'fields': {str(i): 0 for i in range(401)}}
        current['planning_runs'][-1]['last_candidate'] = {'fields': {str(i): 1 for i in range(401)}}
    elif bad == 'credential': current['planning_runs'][-1]['last_candidate']['private_key'] = 'DO-NOT-ECHO'
    elif bad == 'deep':
        value = {}; cursor = value
        for _ in range(65): cursor['nested'] = {}; cursor = cursor['nested']
        current['planning_runs'][-1]['last_candidate'] = value
    else: current['workflow_plan'] = None
    main.store.put('task', t['id'], current); before = snapshot(); r = read(client, t)
    assert r.status_code in {409, 422} and 'DO-NOT-ECHO' not in r.text and snapshot() == before


def test_preview_truncation_does_not_truncate_composed_draft(client):
    t, old, full = setup(client); current = main.store.get('task', t['id']); text = '中' * 2400
    current['planning_runs'][-1]['last_candidate']['nodes'][1]['config']['system_prompt'] = text; main.store.put('task', t['id'], current)
    review = read(client, t).json(); chosen = next(c for c in review['changes'] if c['path'][-1] == 'system_prompt')
    assert chosen['after']['truncated'] and len(chosen['after']['text']) == 1200
    result = compose(client, t, review, [chosen['id']]).json(); assert json.loads(result['plan_text'])['nodes'][1]['config']['system_prompt'] == text


def test_short_replacement_keeps_legacy_shape_without_diff_window():
    rows = changes({'a': 'old'}, {'a': 'new'})
    assert set(rows[0]) == {'path', 'operation', 'before', 'after', 'whole_list', '_after', '_has_after', 'id'}
    added = changes({'a': 'x' * 1500}, {'a': 'x' * 1500, 'b': 'y' * 1500})
    assert added[0]['operation'] == 'add' and added[0]['after']['truncated'] and 'diff_window' not in added[0]


def test_truncated_replace_diff_window_handles_chinese_emoji_tail_and_exact_compose(client):
    t, old, full = setup(client); current = main.store.get('task', t['id'])
    base = '中😀' * 800; old_text = base + '旧尾'; new_text = base + '新尾'
    current['workflow_plan']['nodes'][1]['config']['system_prompt'] = old_text
    current['planning_runs'][-1]['last_candidate']['nodes'][1]['config']['system_prompt'] = new_text
    main.store.put('task', t['id'], current); before = snapshot()
    r = read(client, t); assert r.status_code == 200, r.text
    review = r.json(); chosen = next(c for c in review['changes'] if c['path'][-1] == 'system_prompt')
    assert chosen['before']['truncated'] and chosen['after']['truncated']
    assert len(chosen['before']['text']) == 1200 and len(chosen['after']['text']) == 1200
    old_json = json.dumps(old_text, ensure_ascii=False, separators=(',', ':'))
    new_json = json.dumps(new_text, ensure_ascii=False, separators=(',', ':'))
    w = chosen['diff_window']; assert w['before_length'] == len(old_json) and w['after_length'] == len(new_json)
    assert w['first_difference'] == w['common_prefix'] == 1 + len(base)
    assert w['common_suffix'] == len('尾"')
    assert w['before']['middle_length'] == w['after']['middle_length'] == 1
    assert w['before']['different'] == '旧' and w['after']['different'] == '新'
    assert w['before']['prefix_omitted'] and not w['before']['suffix_omitted'] and not w['before']['different_omitted']
    assert len(w['before']['prefix']) == 80 and w['before']['prefix'] == base[-80:]
    assert w['before']['suffix'] == w['after']['suffix'] == '尾"'
    assert '完整原文' in w['note'] and '逐项' in w['note'] and '相同内容' in w['note']
    assert base not in r.text and old_text not in r.text and new_text not in r.text and len(r.text) < 20000
    result = compose(client, t, review, [chosen['id']]); assert result.status_code == 200, result.text
    assert json.loads(result.json()['plan_text'])['nodes'][1]['config']['system_prompt'] == new_text
    assert snapshot() == before


def test_truncated_diff_window_marks_pure_add_and_remove(client):
    t, old, full = setup(client); current = main.store.get('task', t['id'])
    base = '中😀' * 800
    current['workflow_plan']['nodes'][1]['config']['system_prompt'] = base
    current['planning_runs'][-1]['last_candidate']['nodes'][1]['config']['system_prompt'] = base + '加'
    main.store.put('task', t['id'], current)
    review = read(client, t).json(); chosen = next(c for c in review['changes'] if c['path'][-1] == 'system_prompt')
    w = chosen['diff_window']
    assert w['before']['middle_length'] == 0 and w['before']['different'] == ''
    assert w['after']['middle_length'] == 1 and w['after']['different'] == '加'
    assert w['common_prefix'] == len(json.dumps(base, ensure_ascii=False, separators=(',', ':'))) - 1
    current = main.store.get('task', t['id'])
    current['workflow_plan']['nodes'][1]['config']['system_prompt'] = base + '删'
    current['planning_runs'][-1]['last_candidate']['nodes'][1]['config']['system_prompt'] = base
    main.store.put('task', t['id'], current)
    review = read(client, t).json(); chosen = next(c for c in review['changes'] if c['path'][-1] == 'system_prompt')
    w = chosen['diff_window']
    assert w['after']['middle_length'] == 0 and w['after']['different'] == ''
    assert w['before']['middle_length'] == 1 and w['before']['different'] == '删'
    result = compose(client, t, review, [chosen['id']]).json()
    assert json.loads(result['plan_text'])['nodes'][1]['config']['system_prompt'] == base


def test_truncated_diff_window_bounds_long_span_and_reports_omission(client):
    t, old, full = setup(client); current = main.store.get('task', t['id'])
    old_text = '前' + '甲' * 3000 + '后'; new_text = '前' + '乙' * 3000 + '后'
    current['workflow_plan']['nodes'][1]['config']['system_prompt'] = old_text
    current['planning_runs'][-1]['last_candidate']['nodes'][1]['config']['system_prompt'] = new_text
    main.store.put('task', t['id'], current)
    r = read(client, t); assert r.status_code == 200, r.text
    review = r.json(); chosen = next(c for c in review['changes'] if c['path'][-1] == 'system_prompt'); w = chosen['diff_window']
    assert w['common_prefix'] == 2 and w['common_suffix'] == 2
    assert w['before']['middle_length'] == w['after']['middle_length'] == 3000
    assert w['before']['different_omitted'] and w['after']['different_omitted']
    assert len(w['before']['different']) == len(w['after']['different']) == 160
    assert w['before']['different'] == '甲' * 160 and w['after']['different'] == '乙' * 160
    for side in ('before', 'after'):
        assert len(w[side]['prefix']) <= 80 and len(w[side]['suffix']) <= 80
        assert not w[side]['prefix_omitted'] and w[side]['prefix'] == '"前'
        assert not w[side]['suffix_omitted'] and w[side]['suffix'] == '后"'
    assert len(r.text) < 20000 and '甲' * 1300 not in r.text and '乙' * 1300 not in r.text
    result = compose(client, t, review, [chosen['id']]).json()
    assert json.loads(result['plan_text'])['nodes'][1]['config']['system_prompt'] == new_text


def test_truncated_whole_list_keeps_group_and_diff_window(client):
    t, old, full = setup(client); current = main.store.get('task', t['id'])
    base = '中😀' * 800
    current['workflow_plan']['nodes'][0]['config']['variables'][0]['label'] = base + '旧'
    current['planning_runs'][-1]['last_candidate']['nodes'][0]['config']['variables'] = copy.deepcopy(current['workflow_plan']['nodes'][0]['config']['variables'])
    current['planning_runs'][-1]['last_candidate']['nodes'][0]['config']['variables'][0]['label'] = base + '新'
    main.store.put('task', t['id'], current)
    review = read(client, t).json(); chosen = next(c for c in review['changes'] if c['path'][-2:] == ['config', 'variables'])
    assert chosen['whole_list'] and chosen['operation'] == 'replace'
    assert chosen['path'][-1] == 'variables' and chosen['before']['truncated'] and chosen['after']['truncated']
    w = chosen['diff_window']; assert w['before']['different'] == '旧' and w['after']['different'] == '新'
    result = compose(client, t, review, [chosen['id']]).json()
    assert json.loads(result['plan_text'])['nodes'][0]['config']['variables'][0]['label'] == base + '新'


def test_diff_window_uses_sorted_object_keys_without_changing_values_order_or_id():
    from app.dsl_roundtrip import digest
    old = {'values': [{'a': 1, 'b': 'x' * 1500 + 'ok'}]}
    new = {'values': [{'b': 'x' * 1500 + 'changed', 'a': 1}]}
    rows = changes(old, new); assert len(rows) == 1
    row = rows[0]
    assert row['path'] == ['values'] and row['whole_list'] and row['operation'] == 'replace'
    assert row['before']['truncated'] and row['after']['truncated']
    w = row['diff_window']
    expected_prefix = '[{"a":1,"b":"' + 'x' * 1500
    assert len(expected_prefix) == 1513
    assert w['common_prefix'] == w['first_difference'] == len(expected_prefix)
    assert w['before']['different'] == 'ok' and w['after']['different'] == 'changed'
    assert w['common_suffix'] == len('"}]')
    assert w['before']['prefix'] == expected_prefix[-80:]
    assert row['before']['text'].startswith('[{"a":1,"b":"')
    assert row['after']['text'].startswith('[{"a":1,"b":"')
    assert '排序' in w['note'] and '不是原文件偏移' in w['note']
    assert row['_after'] is new['values']
    assert list(old['values'][0]) == ['a', 'b'] and list(new['values'][0]) == ['b', 'a']
    assert row['_after'] == [{'b': 'x' * 1500 + 'changed', 'a': 1}]
    assert row['_after'][0]['a'] == 1 and row['_after'][0]['b'] == 'x' * 1500 + 'changed'
    assert row['id'] == digest({'path': ['values'], 'old': old['values'], 'new': new['values'], 'has_old': True, 'has_new': True})
