"""443: combined planning guidance, synthetic multi-branch graph, and typed template bindings."""
import copy
import hashlib
import json

import pytest
import yaml

from app import main
from app.after_sales_starter import prepare as prepare_after_sales
from app.node_guidance import for_task, lookup
from app.workflow_plan import compile_workflow_plan, validate_plan
from test_api import client, approved, planning_provider, forbid_api_external_calls
from test_workflow_plan import task as compiler_task

USAGE = {"prompt_tokens": 20, "completion_tokens": 30}

RETRIEVAL_RULE = '按需检索须由正常业务意图分支显式到达（从开始节点经正常路径可达），不能只经参数提取等技术失败路径到达，也不能是孤立不可达节点；只有业务确有授权的回退才允许进入检索。技术失败不等于FAQ或普通意图，不可从失败分支读取业务值。'
EXTRACTOR_CONNECTION_RULE = 'guard声明的成功case和false出口都须连接，不得漏连；提取失败或其它技术失败不等于FAQ或普通意图，不得把失败分支当资料问答，也不可从失败分支读取业务值。'
EXTRACTOR_ORDER_RULE = '如业务要求只查询本轮明确给出的订单号，不得凭空猜测或替换订单号；读取原字段前须先在成功分支内核对类型为文字、完整格式及本轮原文中的完整字面量（明确补号时trim后整句精确相等），不硬编码具体单号或强制所有业务都如此。'
CLASSIFIER_RULE = '技术失败不等于FAQ或普通意图，不把提取等技术失败当作分类结果；按需检索须由正常业务意图分支显式到达，不能只经技术失败路径进入，只有业务确有授权的回退才允许。'
ASSIGNER_TEMPLATE_RULE = 'Chatflow中template-transform的variables绑定会话状态时，必须显式声明value_type且与声明类型一致（例如boolean状态写value_type为boolean，不省略、不用string隐式转换）；Workflow不引入会话状态。'


@pytest.fixture(autouse=True)
def block_external(forbid_api_external_calls):
    return forbid_api_external_calls


def rules_text(kind, mode):
    row = lookup(mode, [kind])['items'][0]
    return row, '\n'.join(row['rules'])


def digest(item):
    return hashlib.sha256(json.dumps(
        {key: value for key, value in item.items() if key != 'content_sha256'},
        ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_combined_rules_exist_and_are_selected_from_saved_requirements(client, mode):
    response = client.get('/api/node-guidance', params={'app_type': mode})
    assert response.status_code == 200, response.text
    items = {row['node_type']: row for row in response.json()['items']}

    assert EXTRACTOR_CONNECTION_RULE in items['parameter-extractor']['rules']
    assert EXTRACTOR_ORDER_RULE in items['parameter-extractor']['rules']
    assert CLASSIFIER_RULE in items['question-classifier']['rules']
    assert RETRIEVAL_RULE in items['knowledge-retrieval']['rules']
    if mode == 'advanced-chat':
        assert ASSIGNER_TEMPLATE_RULE in items['assigner']['rules']
    else:
        assert 'assigner' not in items

    task = {
        'app_type': mode,
        'requirements': {'rules': '参数提取后按意图分类，正常意图分支做知识检索；维护每会话状态。'},
        'workflow_plan': None,
    }
    selected = for_task(task)
    kinds = {row['node_type'] for row in selected['items']}
    assert {'parameter-extractor', 'question-classifier', 'knowledge-retrieval'} <= kinds
    if mode == 'advanced-chat':
        assert 'assigner' in kinds
    else:
        assert 'assigner' not in kinds
    by_kind = {row['node_type']: row for row in selected['items']}
    assert EXTRACTOR_CONNECTION_RULE in by_kind['parameter-extractor']['rules']
    assert CLASSIFIER_RULE in by_kind['question-classifier']['rules']
    assert RETRIEVAL_RULE in by_kind['knowledge-retrieval']['rules']
    if mode == 'advanced-chat':
        assert ASSIGNER_TEMPLATE_RULE in by_kind['assigner']['rules']


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_natural_language_intent_phrases_select_classifier_without_broad_substring(mode):
    for phrase in ('先从问题识别意图', '按意图和等待状态分流', '按意图分流'):
        task = {
            'app_type': mode,
            'requirements': {'goal': phrase},
            'messages': [{'content': 'PRIVATE-MESSAGE 问题分类 意图分流'}],
            'configuration': {'dataset_ids': ['PRIVATE-DATASET']},
        }
        before = copy.deepcopy(task)
        selected = for_task(task)
        kinds = {row['node_type'] for row in selected['items']}
        assert 'question-classifier' in kinds
        assert task == before
        assert 'PRIVATE' not in json.dumps(selected, ensure_ascii=False)

    pure = {
        'app_type': mode,
        'requirements': {'goal': '仅根据检索资料回答用户意图'},
        'workflow_plan': None,
        'messages': [{'content': '识别意图 意图分流 问题分类 分类路由'}],
    }
    checked = for_task(pure)
    kinds = {row['node_type'] for row in checked['items']}
    assert 'knowledge-retrieval' in kinds
    assert 'question-classifier' not in kinds
    assert pure['messages'] == [{'content': '识别意图 意图分流 问题分类 分类路由'}]


@pytest.mark.parametrize('mode', ['workflow', 'advanced-chat'])
def test_generate_once_request_carries_new_guidance_and_saved_provenance(client, monkeypatch, mode):
    planning_provider(client)
    task = approved(client, app_type=mode)
    requirements = {**task['requirements'], 'rules':
        '先从问题识别意图，按意图和等待状态分流；提取明确订单号后按需检索资料，并在模板绑定每会话状态。'}
    response = client.patch(f"/api/tasks/{task['id']}", json={'requirements': requirements})
    assert response.status_code == 200, response.text
    task = response.json()
    response = client.post(f"/api/tasks/{task['id']}/confirm", json={'kind': 'requirements', 'revision': task['revision']})
    assert response.status_code == 200, response.text
    task = response.json()

    legal = copy.deepcopy(lookup(mode, ['parameter-extractor'])['items'][0]['example_plan'])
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

    raw_messages = seen[0]
    user_text = raw_messages[1]['content']
    assert EXTRACTOR_CONNECTION_RULE in user_text
    assert EXTRACTOR_ORDER_RULE in user_text
    assert CLASSIFIER_RULE in user_text
    assert RETRIEVAL_RULE in user_text
    context = json.loads(user_text)
    items = {item['node_type']: item for item in context['node_guidance']['items']}
    expected = {'parameter-extractor', 'question-classifier', 'knowledge-retrieval'}
    if mode == 'advanced-chat':
        expected.add('assigner')
        assert ASSIGNER_TEMPLATE_RULE in '\n'.join(items['assigner']['rules'])
        assert ASSIGNER_TEMPLATE_RULE in user_text
    else:
        assert 'assigner' not in items
    assert expected <= set(items)
    selected_rules = {kind: '\n'.join(items[kind]['rules']) for kind in expected}
    assert EXTRACTOR_CONNECTION_RULE in selected_rules['parameter-extractor']
    assert EXTRACTOR_ORDER_RULE in selected_rules['parameter-extractor']
    assert CLASSIFIER_RULE in selected_rules['question-classifier']
    assert RETRIEVAL_RULE in selected_rules['knowledge-retrieval']
    for item in items.values():
        assert item['content_sha256'] == digest(item)

    run = saved['planning_runs'][-1]
    assert run['single_attempt'] is True and run['settings']['max_retries'] == 0
    assert run['node_guidance']['items'] == [
        {'id': item['id'], 'content_sha256': item['content_sha256']} for item in context['node_guidance']['items']]
    assert 'example_plan' not in json.dumps(run['node_guidance'])


def _sales_task():
    return {
        'id': 'local', 'revision': 3, 'name': '公开售后草稿', 'app_type': 'advanced-chat',
        'requirements': {k: '公开合成售后范围，模型效果待验证' for k in main.REQ_KEYS},
        'configuration': {
            'dify_model_provider': 'test/provider', 'dify_model': 'chosen-model',
            'temperature': .2, 'max_tokens': 512, 'model_parameters': {},
            'dataset_ids': ['existing-faq'], 'retrieval_top_k': 3,
            'mock_dependencies': ['订单查询模拟'],
        },
    }


def _sales_inputs():
    return {
        'source_text': '', 'dependency': '订单查询模拟',
        'records_text': '{"DEMO-001":"合成样例：已发货。"}',
        'no_hit_reply': '知识库暂无相关信息，请联系人工客服。',
        'missing_order_reply': '请提供订单号。',
        'clarify_reply': '请明确咨询资料还是查询订单。',
    }


def _reachable(edges, starts):
    adjacency = {}
    for source, handle, target in edges:
        adjacency.setdefault(source, set()).add(target)
    seen, stack = set(starts), list(starts)
    while stack:
        current = stack.pop()
        for target in adjacency.get(current, ()):
            if target not in seen:
                seen.add(target)
                stack.append(target)
    return seen


def test_after_sales_graph_keeps_faq_independent_and_technical_failure_off_retrieval():
    task = _sales_task()
    text, validation = prepare_after_sales(task, _sales_inputs())
    assert validation['valid']
    plan = json.loads(text)
    before = copy.deepcopy(plan)
    content, checked = compile_workflow_plan({**task, 'workflow_plan': plan})
    assert checked['valid'], checked['errors']
    assert plan == before

    graph = yaml.safe_load(content)['workflow']['graph']
    edges = [(edge['source'], edge.get('sourceHandle', edge.get('source_handle', 'source')), edge['target'])
             for edge in graph['edges']]
    assert {('intent', 'faq', 'retrieve'), ('intent', 'order', 'extract_order'),
            ('check_order', 'extracted', 'validate_order'), ('check_order', 'false', 'request_order_wait'),
            ('route_order_followup', 'false', 'intent'),
            ('route_order_followup', 'continue_order', 'extract_order'),
            ('check_hit', 'found', 'grounded_answer'), ('check_hit', 'false', 'no_hit')} <= set(edges)

    # FAQ retrieval remains reachable from start without passing through extraction.
    extraction_nodes = {'extract_order', 'check_order', 'validate_order', 'check_order_value',
                        'order_lookup', 'request_order_wait', 'missing_order'}
    normal_edges = [row for row in edges if row[0] not in extraction_nodes and row[2] not in extraction_nodes]
    assert 'retrieve' in _reachable(normal_edges, ['start'])
    assert 'intent' in _reachable(normal_edges, ['start'])

    # The order branch still performs its own extraction and lookup.
    order_reached = _reachable(edges, ['extract_order'])
    assert {'check_order', 'validate_order', 'check_order_value', 'order_lookup', 'order_answer'} <= order_reached

    # Extraction failure and technical failure never enter knowledge retrieval.
    failure_targets = [edge[2] for edge in edges if edge[0] == 'check_order' and edge[1] == 'false']
    assert failure_targets == ['request_order_wait']
    failure_reached = _reachable(edges, failure_targets)
    assert 'missing_order' in failure_reached
    assert not ({'retrieve', 'collect_docs', 'check_hit', 'grounded_answer', 'no_hit'} & failure_reached)


def _typed_template_plan(binding):
    return {
        'schema_version': 1,
        'conversation_variables': [{
            'name': 'waiting', 'var_type': 'boolean', 'initial_value': False,
            'description': '本会话等待状态', 'persistence_policy': 'per_conversation',
            'unwritten_policy': 'retain_current'}],
        'nodes': [
            {'id': 'start', 'type': 'start', 'config': {'variables': []}},
            {'id': 'show', 'type': 'template-transform', 'config': {
                'template': '当前等待：{{ flag }}', 'variables': [binding]}},
            {'id': 'done', 'type': 'answer', 'config': {'answer': '{{#show.output#}}'}},
        ],
        'edges': [{'source': 'start', 'target': 'show'}, {'source': 'show', 'target': 'done'}],
    }


def test_typed_boolean_conversation_template_binding_compiles_and_missing_type_is_rejected():
    binding = {'variable': 'flag', 'value_selector': ['conversation', 'waiting'], 'value_type': 'boolean'}
    task = {**compiler_task('advanced-chat'), 'workflow_plan': _typed_template_plan(binding)}
    before = copy.deepcopy(task['workflow_plan'])
    assert validate_plan(task, task['workflow_plan'])['valid']
    content, checked = compile_workflow_plan(task)
    assert checked['valid'], checked['errors']
    assert task['workflow_plan'] == before
    root = yaml.safe_load(content)
    assert root['workflow']['conversation_variables'][0]['value_type'] == 'boolean'
    native = {node['id']: node['data'] for node in root['workflow']['graph']['nodes']}
    assert native['show']['variables'][0]['value_type'] == 'boolean'

    for bad_binding in (
        {'variable': 'flag', 'value_selector': ['conversation', 'waiting']},
        {'variable': 'flag', 'value_selector': ['conversation', 'waiting'], 'value_type': 'string'},
    ):
        bad_task = {**compiler_task('advanced-chat'), 'workflow_plan': _typed_template_plan(bad_binding)}
        result = validate_plan(bad_task, bad_task['workflow_plan'])
        assert not result['valid']
        assert any('value_type 与声明会话状态类型不一致，不隐式转换' in error for error in result['errors']), result['errors']
        content, result = compile_workflow_plan(bad_task)
        assert not result['valid'] and content == ''

    workflow_plan = _typed_template_plan(binding)
    workflow_plan['nodes'][0]['config']['variables'] = [
        {'variable': 'query', 'type': 'text-input', 'required': True}]
    workflow_task = {**compiler_task('workflow'), 'workflow_plan': workflow_plan}
    workflow_result = validate_plan(workflow_task, workflow_plan)
    assert not workflow_result['valid']
    assert any('持久对话状态只适配Chatflow' in error for error in workflow_result['errors']), workflow_result['errors']
