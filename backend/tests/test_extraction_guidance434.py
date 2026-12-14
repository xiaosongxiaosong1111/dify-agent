import copy
import hashlib
import json

import pytest
import yaml

from app import main
from app.extraction_safety import require_native_success
from app.node_guidance import lookup
from app.workflow_plan import compile_workflow_plan, validate_plan
from test_api import client, approved, planning_provider, forbid_api_external_calls
from test_workflow_plan import task as compiler_task

USAGE = {"prompt_tokens": 20, "completion_tokens": 30}


@pytest.fixture(autouse=True)
def block_external(forbid_api_external_calls):
    return forbid_api_external_calls


def guidance_row(mode):
    return lookup(mode, ['parameter-extractor'])['items'][0]


def guided_task(mode, plan=None):
    row = guidance_row(mode)
    return {**compiler_task(mode), 'configuration': row['example_configuration'],
            'workflow_plan': copy.deepcopy(row['example_plan'] if plan is None else plan)}


def model_queue(monkeypatch, responses):
    calls = []
    queue = list(responses)

    async def fake(*args, **kwargs):
        calls.append(args[2] if len(args) > 2 else kwargs.get("messages"))
        value = queue.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value, USAGE

    monkeypatch.setattr(main, "call_model", fake)
    return calls


def generate_once(client, task, **body):
    return client.post(f"/api/tasks/{task['id']}/plan/generate-once", json={"revision": task["revision"], **body})


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_actual_guidance_extraction_example_validates_compiles_and_proves_native_success(client, mode):
    response = client.get('/api/node-guidance', params={'app_type': mode, 'node_types': 'parameter-extractor'})
    assert response.status_code == 200, response.text
    row = response.json()['items'][0]
    assert row['node_type'] == 'parameter-extractor'
    rules = '\n'.join(row['rules'])
    assert '移除精确guard-success_case_id-target成功边后从该提取所在作用域入口不可达' in rules
    assert '只有__is_success/__reason/__usage免于成功边限制' in rules
    assert '公共聚合只能读取分支处理结果，不能读取原始业务字段或默认值' in rules
    assert '成功分支独占的聚合读取原字段是合法的' in rules
    plan = row['example_plan']
    before = copy.deepcopy(plan)
    types = [node['type'] for node in plan['nodes']]
    assert types.count('variable-aggregator') == 1
    assert len([node for node in plan['nodes'] if node['type'] in ('end', 'answer')]) == 1
    assert sum(edge.get('source_handle') in ('ok', 'false') for edge in plan['edges']) == 2
    task = {**compiler_task(mode), 'configuration': row['example_configuration'], 'workflow_plan': plan}
    checked = validate_plan(task, plan)
    assert checked['valid'], checked['errors']
    content, compiled = compile_workflow_plan(task)
    assert compiled['valid'], compiled['errors']
    root = yaml.safe_load(content)
    snapshot = copy.deepcopy(root)
    require_native_success(root)
    assert root == snapshot and plan == before


def _same_target(plan):
    next(edge for edge in plan['edges'] if edge['source'] == 'check' and edge.get('source_handle') == 'false')['target'] = 'success'


def _same_target_then_common_read(plan):
    next(edge for edge in plan['edges'] if edge['source'] == 'check' and edge.get('source_handle') == 'false')['target'] = 'success'
    success = next(node for node in plan['nodes'] if node['id'] == 'success')
    success['config'].update(template='成功分支示例', variables=[])
    plan['nodes'].append({'id': 'common', 'type': 'template-transform', 'config': {
        'template': '公共节点读取订单号 {{ order }}',
        'variables': [{'variable': 'order', 'value_selector': ['extract', 'order_no']}]}})
    for edge in plan['edges']:
        if edge['source'] == 'success' and edge['target'] == 'merge':
            edge['target'] = 'common'
    plan['edges'].append({'source': 'common', 'target': 'merge'})


def _intermediate_rejoin_then_read(plan):
    plan['nodes'].append({'id': 'common', 'type': 'template-transform', 'config': {
        'template': '公共节点读取订单号 {{ order }}',
        'variables': [{'variable': 'order', 'value_selector': ['extract', 'order_no']}]}})
    for edge in plan['edges']:
        if edge['source'] in ('success', 'failure') and edge['target'] == 'merge':
            edge['target'] = 'common'
    plan['edges'].append({'source': 'common', 'target': 'merge'})


def _aggregation_reads_raw(plan):
    merge = next(node for node in plan['nodes'] if node['type'] == 'variable-aggregator')
    merge['config']['variables'] = [['extract', 'order_no'], ['failure', 'output']]


def _success_exclusive_aggregation(plan):
    plan['nodes'].append({'id': 'inside', 'type': 'variable-aggregator', 'config': {
        'variables': [['extract', 'order_no']], 'output_type': 'string', 'selection_mode': 'first_available'}})
    success = next(node for node in plan['nodes'] if node['id'] == 'success')
    success['config']['variables'] = [{'variable': 'order', 'value_selector': ['inside', 'output']}]
    next(edge for edge in plan['edges'] if edge['source'] == 'check' and edge.get('source_handle') == 'ok')['target'] = 'inside'
    plan['edges'].append({'source': 'inside', 'target': 'success'})


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
@pytest.mark.parametrize('mutation', [_same_target, _same_target_then_common_read, _intermediate_rejoin_then_read, _aggregation_reads_raw])
def test_rejoined_or_aggregated_raw_extraction_field_is_rejected_by_real_validator(mode, mutation):
    plan = copy.deepcopy(guidance_row(mode)['example_plan'])
    mutation(plan)
    checked = validate_plan(guided_task(mode, plan), plan)
    assert not checked['valid']
    assert any(('失败路径' in error) or ('未经成功分支保护' in error) for error in checked['errors']), checked['errors']


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_success_exclusive_aggregation_reading_raw_field_is_accepted(mode):
    plan = copy.deepcopy(guidance_row(mode)['example_plan'])
    _success_exclusive_aggregation(plan)
    task = guided_task(mode, plan)
    checked = validate_plan(task, plan)
    assert checked['valid'], checked['errors']
    content, compiled = compile_workflow_plan(task)
    assert compiled['valid'], compiled['errors']
    require_native_success(yaml.safe_load(content))


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
@pytest.mark.parametrize('mutation', ['same_target', 'aggregation'])
def test_native_success_proof_rejects_failure_reachable_raw_field(mode, mutation):
    content, checked = compile_workflow_plan(guided_task(mode))
    assert checked['valid'], checked['errors']
    root = yaml.safe_load(content)
    graph = root['workflow']['graph']
    if mutation == 'same_target':
        next(edge for edge in graph['edges'] if edge['source'] == 'check' and edge.get('sourceHandle') == 'false')['target'] = 'success'
    else:
        next(node['data'] for node in graph['nodes'] if node['id'] == 'merge')['variables'] = [['extract', 'order_no'], ['failure', 'output']]
    with pytest.raises(ValueError, match='失败分支'):
        require_native_success(root)


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_single_generation_receives_both_corrected_contracts_and_selected_rule(client, monkeypatch, mode):
    planning_provider(client)
    task = approved(client, app_type=mode)
    requirements = {**task['requirements'], 'rules': '参数提取订单号，按成功路径处理并合并两路结果'}
    response = client.patch(f"/api/tasks/{task['id']}", json={'requirements': requirements})
    assert response.status_code == 200, response.text
    task = response.json()
    response = client.post(f"/api/tasks/{task['id']}/confirm", json={'kind': 'requirements', 'revision': task['revision']})
    assert response.status_code == 200, response.text
    task = response.json()
    legal = copy.deepcopy(guidance_row(mode)['example_plan'])
    seen = []

    async def model(provider, key, messages, **kwargs):
        seen.append(messages)
        return json.dumps(legal, ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)
    result = generate_once(client, task)

    assert result.status_code == 200, result.text
    saved = result.json()
    assert saved['plan_source'] == 'model'
    assert saved['configuration_confirmed'] is False
    assert saved['workflow_plan'] == legal
    assert len(seen) == 1
    system_text = seen[0][0]['content']
    assert 'after removing the exact guard-success_case_id-target success edge, every reader of the original business field must be unreachable from the entry' in system_text
    assert "Within the extractor's own scope, after removing the exact guard-success_case_id-target success edge, every reader of the original business field must be unreachable from the scope entry" in system_text
    assert 'only __is_success/__reason/__usage are exempt from this success-edge rule; their types and scopes are still checked' in system_text
    assert 'Only the __is_success/__reason/__usage control values are exempt from this success-edge rule; their types, scopes and other checks still apply.' in system_text
    assert system_text.count('A public/common aggregation may only consume branch processing results') == 2
    assert system_text.count('The success edge must be mandatory for every such reader.') == 2
    assert 'an aggregation inside a success-exclusive branch may read the raw field' in system_text
    context = json.loads(seen[0][1]['content'])
    items = {item['node_type']: item for item in context['node_guidance']['items']}
    assert 'parameter-extractor' in items
    selected = items['parameter-extractor']
    assert selected['example_plan'] == legal
    selected_rules = '\n'.join(selected['rules'])
    assert '移除精确guard-success_case_id-target成功边后从该提取所在作用域入口不可达' in selected_rules
    assert '公共聚合只能读取分支处理结果' in selected_rules
    assert '成功分支独占的聚合读取原字段是合法的' in selected_rules
    for item in items.values():
        expected = hashlib.sha256(json.dumps(
            {key: value for key, value in item.items() if key != 'content_sha256'},
            ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        assert item['content_sha256'] == expected
    run = saved['planning_runs'][-1]
    assert run['single_attempt'] is True and run['settings']['max_retries'] == 0
    assert len(run['attempts']) == 1 and run['attempts'][0]['status'] == 'valid'
    assert run['node_guidance']['items'] == [
        {'id': item['id'], 'content_sha256': item['content_sha256']} for item in context['node_guidance']['items']]


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_single_dangerous_extraction_candidate_is_rejected_without_second_call(client, monkeypatch, mode):
    planning_provider(client)
    task = approved(client, app_type=mode)
    current = main.get_task(task['id'])
    baseline = {key: copy.deepcopy(current[key]) for key in ('revision', 'configuration_confirmed', 'workflow_plan')}
    dangerous = copy.deepcopy(guidance_row(mode)['example_plan'])
    next(edge for edge in dangerous['edges'] if edge['source'] == 'check' and edge.get('source_handle') == 'false')['target'] = 'success'
    calls = model_queue(monkeypatch, [json.dumps(dangerous, ensure_ascii=False)])

    result = generate_once(client, task)

    assert result.status_code == 422
    assert len(calls) == 1
    current = main.get_task(task['id'])
    assert {key: current[key] for key in baseline} == baseline
    run = current['planning_runs'][-1]
    assert run['single_attempt'] is True and run['settings']['max_retries'] == 0
    assert len(run['attempts']) == 1 and run['attempts'][0]['status'] == 'invalid'
    diagnostics = run['attempts'][0].get('diagnostics') or []
    assert any('可能从提取失败路径到达' in str(item) for item in diagnostics), diagnostics
