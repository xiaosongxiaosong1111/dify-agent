import copy
import hashlib
import json

import pytest
import yaml

from app import main
from app.after_sales_starter import COLLECT_CODE
from app.node_guidance import RETRIEVAL_NO_HIT_TEXT, lookup
from app.workflow_plan import compile_workflow_plan, validate_plan
from test_api import client, approved, planning_provider, forbid_api_external_calls
from test_workflow_plan import task as compiler_task

USAGE = {"prompt_tokens": 20, "completion_tokens": 30}


@pytest.fixture(autouse=True)
def block_external(forbid_api_external_calls):
    return forbid_api_external_calls


def guidance_row(mode):
    return lookup(mode, ['knowledge-retrieval'])['items'][0]


def guided_task(mode, plan=None):
    row = guidance_row(mode)
    return {**compiler_task(mode), 'configuration': row['example_configuration'],
            'workflow_plan': copy.deepcopy(row['example_plan'] if plan is None else plan)}


def digest(item):
    return hashlib.sha256(json.dumps(
        {key: value for key, value in item.items() if key != 'content_sha256'},
        ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def outgoing(plan, node_id, handle=None):
    return [edge['target'] for edge in plan['edges']
            if edge['source'] == node_id and (handle is None or edge.get('source_handle', 'source') == handle)]


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_retrieval_example_validates_compiles_and_routes_empty_without_llm(mode):
    row = guidance_row(mode)
    plan = row['example_plan']
    before = copy.deepcopy(plan)
    rules = '\n'.join(row['rules'])
    assert '仅当需求明确要求区分' in rules
    assert '以用户确认为准、可分别修改' in rules
    assert '无命中以固定模板直接结束、绝不经回答LLM' in rules

    retrieve = next(node for node in plan['nodes'] if node['type'] == 'knowledge-retrieval')
    expected_query = ['sys', 'query'] if mode == 'advanced-chat' else ['start', 'query']
    assert retrieve['config']['query_variable_selector'] == expected_query

    collect = next(node for node in plan['nodes'] if node['type'] == 'code')
    assert collect['id'] == 'collect'
    assert collect['config']['code'] == COLLECT_CODE
    assert collect['config']['variables'] == [{'variable': 'documents', 'value_selector': ['retrieve', 'result']}]
    assert collect['config']['outputs'] == {'has_result': {'type': 'boolean'}}

    check = next(node for node in plan['nodes'] if node['type'] == 'if-else')
    assert check['id'] == 'check'
    condition = check['config']['cases'][0]['conditions'][0]
    assert condition == {'variable_selector': ['collect', 'has_result'], 'varType': 'boolean',
                         'comparison_operator': 'is', 'value': True}

    no_hit = next(node for node in plan['nodes'] if node['id'] == 'no_hit')
    assert no_hit['config'] == {'template': RETRIEVAL_NO_HIT_TEXT, 'variables': []}
    reply = next(node for node in plan['nodes'] if node['type'] == 'llm')
    assert reply['config']['context_variable_selector'] == ['retrieve', 'result']
    assert '{{#context#}}' in reply['config']['system_prompt']
    quoted_text = '“' + RETRIEVAL_NO_HIT_TEXT + '”'
    assert reply['config']['system_prompt'].count(quoted_text) == 1

    # The empty branch ends at its own terminal and can never enter the LLM.
    assert outgoing(plan, 'check', 'has_result') == ['reply']
    assert outgoing(plan, 'check', 'false') == ['no_hit']
    assert [edge['source'] for edge in plan['edges'] if edge['target'] == 'reply'] == ['check']
    miss_targets = outgoing(plan, 'no_hit')
    assert len(miss_targets) == 1 and miss_targets[0] != 'reply'
    assert 'reply' not in miss_targets

    task = guided_task(mode)
    checked = validate_plan(task, plan)
    assert checked['valid'], checked['errors']
    content, compiled = compile_workflow_plan(task)
    assert compiled['valid'], compiled['errors']
    root = yaml.safe_load(content)
    assert root['app']['mode'] == mode
    graph = root['workflow']['graph']
    source_types = {node['id']: node['data']['type'] for node in graph['nodes']}
    assert source_types['collect'] == 'code' and source_types['check'] == 'if-else'

    dsl_check = next(node for node in graph['nodes'] if node['id'] == 'check')
    native_case = dsl_check['data']['cases'][0]
    assert native_case['case_id'] == 'has_result' and native_case['logical_operator'] == 'and'
    native_condition = native_case['conditions'][0]
    assert native_condition['variable_selector'] == ['collect', 'has_result']
    assert native_condition['varType'] == 'boolean'
    assert native_condition['comparison_operator'] == 'is'
    assert native_condition['value'] is True

    dsl_edges = {(edge['source'], edge['sourceHandle'], edge['target']) for edge in graph['edges']}
    assert ('check', 'has_result', 'reply') in dsl_edges
    assert ('check', 'false', 'no_hit') in dsl_edges
    assert ('no_hit', 'source', 'done_miss') in dsl_edges
    assert not any(source == 'no_hit' and target == 'reply' for source, _, target in dsl_edges)

    dsl_reply = next(node for node in graph['nodes'] if node['id'] == 'reply')
    assert dsl_reply['data']['context'] == {'enabled': True, 'variable_selector': ['retrieve', 'result']}
    system_texts = [item['text'] for item in dsl_reply['data']['prompt_template'] if item['role'] == 'system']
    assert any('{{#context#}}' in text for text in system_texts)
    prompt_text = '\n'.join(system_texts)
    assert prompt_text.count(quoted_text) == 1
    assert prompt_text.count(RETRIEVAL_NO_HIT_TEXT) == 1
    dsl_no_hit = next(node for node in graph['nodes'] if node['id'] == 'no_hit')
    assert dsl_no_hit['data']['template'] == RETRIEVAL_NO_HIT_TEXT
    assert '“' not in dsl_no_hit['data']['template'] and '”' not in dsl_no_hit['data']['template']
    assert plan == before


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_the_two_user_texts_are_same_and_only_those_changes_still_compile(mode):
    plan = copy.deepcopy(guidance_row(mode)['example_plan'])
    before = {node['id']: copy.deepcopy(node) for node in plan['nodes']}
    no_hit = next(node for node in plan['nodes'] if node['id'] == 'no_hit')
    reply = next(node for node in plan['nodes'] if node['type'] == 'llm')
    assert no_hit['config']['template'] == RETRIEVAL_NO_HIT_TEXT
    assert RETRIEVAL_NO_HIT_TEXT in reply['config']['system_prompt']

    replacement = '合成替换话术：此处没有可引用的资料。'
    no_hit['config']['template'] = replacement
    reply['config']['system_prompt'] = reply['config']['system_prompt'].replace(RETRIEVAL_NO_HIT_TEXT, replacement)
    quoted_replacement = '“' + replacement + '”'
    assert reply['config']['system_prompt'].count(quoted_replacement) == 1
    assert '“' + RETRIEVAL_NO_HIT_TEXT + '”' not in reply['config']['system_prompt']
    changed = sorted(node['id'] for node in plan['nodes'] if node != before[node['id']])
    assert changed == ['no_hit', 'reply']

    task = guided_task(mode, plan)
    checked = validate_plan(task, plan)
    assert checked['valid'], checked['errors']
    content, compiled = compile_workflow_plan(task)
    assert compiled['valid'], compiled['errors']
    root = yaml.safe_load(content)
    graph = root['workflow']['graph']
    dsl_no_hit = next(node for node in graph['nodes'] if node['id'] == 'no_hit')
    assert dsl_no_hit['data']['template'] == replacement
    assert '“' not in dsl_no_hit['data']['template'] and '”' not in dsl_no_hit['data']['template']
    dsl_reply = next(node for node in graph['nodes'] if node['id'] == 'reply')
    prompts = '\n'.join(item['text'] for item in dsl_reply['data']['prompt_template'] if item['role'] == 'system')
    assert prompts.count(quoted_replacement) == 1
    assert prompts.count(replacement) == 1


def test_public_collect_code_accepts_only_known_inputs_and_never_runs_a_user_graph():
    namespace = {}
    exec(COLLECT_CODE, namespace)  # Executes only the known public constant.
    main_fn = namespace['main']
    assert main_fn([]) == {'has_result': False}
    assert main_fn([{'content': 'synthetic'}]) == {'has_result': True}
    with pytest.raises(ValueError, match='检索结果须为列表'):
        main_fn('not-a-list')


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_single_generation_receives_example_and_records_source_sha(client, monkeypatch, mode):
    planning_provider(client)
    task = approved(client, app_type=mode)
    requirements = {**task['requirements'], 'goal': '根据知识检索结果分流，区分检索为空与片段证据不足'}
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
    response = client.post(f"/api/tasks/{task['id']}/plan/generate-once", json={'revision': task['revision']})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['plan_source'] == 'model'
    assert saved['workflow_plan'] == legal
    assert len(seen) == 1

    context = json.loads(seen[0][1]['content'])
    items = {item['node_type']: item for item in context['node_guidance']['items']}
    assert 'knowledge-retrieval' in items
    selected = items['knowledge-retrieval']
    assert selected['example_plan'] == legal
    assert selected['content_sha256'] == digest(selected)
    for item in items.values():
        assert item['content_sha256'] == digest(item)

    miss = next(node for node in selected['example_plan']['nodes'] if node['id'] == 'no_hit')
    reply = next(node for node in selected['example_plan']['nodes'] if node['type'] == 'llm')
    assert miss['config']['template'] == RETRIEVAL_NO_HIT_TEXT
    assert reply['config']['context_variable_selector'] == ['retrieve', 'result']
    assert '{{#context#}}' in reply['config']['system_prompt']
    assert RETRIEVAL_NO_HIT_TEXT in reply['config']['system_prompt']

    run = saved['planning_runs'][-1]
    assert run['single_attempt'] is True
    assert run['node_guidance']['items'] == [
        {'id': item['id'], 'content_sha256': item['content_sha256']} for item in context['node_guidance']['items']]
    recorded = next(item for item in run['node_guidance']['items']
                    if item['id'] == f'dify-1.17.1/{mode}/knowledge-retrieval/1')
    assert recorded['content_sha256'] == selected['content_sha256']
