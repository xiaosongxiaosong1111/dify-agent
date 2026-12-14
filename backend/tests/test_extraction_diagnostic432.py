import copy
from test_api import client, approved
from test_parameter_extractor import plan as root_plan
from test_container_extractor import task as root_task
from app.workflow_plan import validate_plan


def diagnose(plan):
    checked = validate_plan(root_task(plan), plan)
    assert not checked['valid']
    return checked['errors']


def diagnostic(errors, prefix):
    found = [error for error in errors if error.startswith(prefix) and '读取提取参数' in error]
    assert found, errors
    return found[0]


def code_node(node_id, selector):
    return {'id': node_id, 'type': 'code', 'config': {
        'code_language': 'python3',
        'code': 'def main(order_no: str) -> dict:\n    return {"result": order_no}\n',
        'variables': [{'variable': 'order_no', 'value_selector': selector}],
        'outputs': {'result': {'type': 'string', 'children': None}},
    }}


def shared_successor_plan():
    """Both the success and failure exits land directly on the same node."""
    p = root_plan()
    nodes = {n['id']: n for n in p['nodes']}
    end = copy.deepcopy(nodes['end'])
    end['config']['outputs'] = [{'variable': 'result', 'value_selector': ['post', 'result']}]
    p['nodes'] = [nodes['start'], copy.deepcopy(nodes['extract']), copy.deepcopy(nodes['check']),
                  {'id': 'merge', 'type': 'variable-aggregator', 'config': {'variables': [['extract', 'order_no']], 'output_type': 'string', 'selection_mode': 'first_available'}},
                  code_node('post', ['extract', 'order_no']), end]
    p['edges'] = [
        {'source': 'start', 'target': 'extract'},
        {'source': 'extract', 'target': 'check'},
        {'source': 'check', 'source_handle': 'ok', 'target': 'merge'},
        {'source': 'check', 'source_handle': 'false', 'target': 'merge'},
        {'source': 'merge', 'target': 'post'},
        {'source': 'post', 'target': 'end'},
    ]
    return p


def test_guarded_extraction_graph_stays_valid_and_unchanged():
    p = root_plan()
    before = copy.deepcopy(p)
    checked = validate_plan(root_task(p), p)
    assert checked['valid'], checked
    assert p == before
    assert not any('可能从提取失败路径到达' in error for error in checked['errors'])


def test_shared_failure_target_locates_aggregation_and_code_reads():
    errors = diagnose(shared_successor_plan())
    aggregation = diagnostic(errors, '节点 merge 的 variables[0] ')
    assert '读取提取参数 extract.order_no' in aggregation
    assert 'start→extract→check-[false]->merge' in aggregation
    assert '检查节点 check' in aggregation and '成功端口 ok' in aggregation and '到 merge' in aggregation
    assert '提取失败路径' in aggregation
    assert '仅在成功分支内读取 extract 的原参数' in aggregation
    assert '失败分支不取默认业务值' in aggregation and '再重新静态检查' in aggregation
    assert '收到订单号' not in aggregation
    code = diagnostic(errors, '节点 post 的 variables[0].value_selector ')
    assert '读取提取参数 extract.order_no' in code
    assert 'start→extract→check-[false]->merge→post' in code
    assert '成功端口 ok' in code and '到 merge' in code


def test_indirect_failure_route_keeps_intermediate_nodes():
    p = root_plan()
    p['nodes'].extend([{'id': 'hold1', 'type': 'template-transform', 'config': {'template': 'x', 'variables': []}},
                       {'id': 'hold2', 'type': 'template-transform', 'config': {'template': 'x', 'variables': []}},
                       code_node('post', ['extract', 'order_no'])])
    p['edges'] = [
        {'source': 'start', 'target': 'extract'},
        {'source': 'extract', 'target': 'check'},
        {'source': 'check', 'source_handle': 'ok', 'target': 'success'},
        {'source': 'check', 'source_handle': 'false', 'target': 'failure'},
        {'source': 'success', 'target': 'merge'},
        {'source': 'failure', 'target': 'hold1'},
        {'source': 'hold1', 'target': 'hold2'},
        {'source': 'hold2', 'target': 'merge'},
        {'source': 'merge', 'target': 'post'},
        {'source': 'post', 'target': 'end'},
    ]
    next(n for n in p['nodes'] if n['id'] == 'end')['config']['outputs'] = [{'variable': 'result', 'value_selector': ['post', 'result']}]
    message = diagnostic(diagnose(p), '节点 post 的 variables[0].value_selector ')
    assert 'start→extract→check-[false]->failure→hold1→hold2→merge→post' in message
    assert '提取失败路径' in message


def test_entry_route_bypassing_guard_is_not_reported_as_failure_exit():
    p = root_plan()
    p['nodes'].append(code_node('side', ['extract', 'order_no']))
    p['edges'].extend([{'source': 'start', 'target': 'side'}, {'source': 'side', 'target': 'merge'}])
    next(n for n in p['nodes'] if n['id'] == 'merge')['config']['variables'] = [['success', 'output'], ['failure', 'output'], ['side', 'result']]
    message = diagnostic(diagnose(p), '节点 side 的 variables[0].value_selector ')
    assert '绕过提取成功检查' in message
    assert '可能从提取失败路径到达' not in message and '失败端口' not in message
    assert 'start→side' in message and '成功端口 ok 到 success' in message
    assert '移到成功检查后的专属分支' in message and '汇合后只取分支处理结果' in message


def test_long_failure_route_is_truncated_with_explicit_marker():
    p = root_plan()
    steps = [{'id': f'step{index:02d}', 'type': 'template-transform', 'config': {'template': 'x', 'variables': []}} for index in range(1, 11)]
    p['nodes'].extend(steps)
    p['nodes'].append(code_node('post', ['extract', 'order_no']))
    edges = [
        {'source': 'start', 'target': 'extract'},
        {'source': 'extract', 'target': 'check'},
        {'source': 'check', 'source_handle': 'ok', 'target': 'success'},
        {'source': 'check', 'source_handle': 'false', 'target': 'failure'},
        {'source': 'success', 'target': 'merge'},
        {'source': 'failure', 'target': 'step01'},
        {'source': 'step10', 'target': 'merge'},
        {'source': 'merge', 'target': 'post'},
        {'source': 'post', 'target': 'end'},
    ]
    edges.extend({'source': f'step{index:02d}', 'target': f'step{index + 1:02d}'} for index in range(1, 10))
    p['edges'] = edges
    next(n for n in p['nodes'] if n['id'] == 'end')['config']['outputs'] = [{'variable': 'result', 'value_selector': ['post', 'result']}]
    message = diagnostic(diagnose(p), '节点 post 的 variables[0].value_selector ')
    assert 'start→extract→check-[false]->failure→step01' in message
    assert '已截断 3 步' in message and 'merge→post' in message
    assert 'extract→extract' not in message


def two_extractor_plan():
    p = root_plan()
    original = {n['id']: n for n in p['nodes']}
    extract_b = copy.deepcopy(original['extract'])
    extract_b['id'] = 'extractB'
    extract_b['config']['query'] = ['start', 'query']
    extract_b['config']['failure_policy']['guard_node_id'] = 'checkB'
    check_b = copy.deepcopy(original['check'])
    check_b['id'] = 'checkB'
    check_b['config']['cases'][0]['conditions'][0]['variable_selector'] = ['extractB', '__is_success']
    success_b = copy.deepcopy(original['success'])
    success_b['id'] = 'successB'
    success_b['config']['variables'] = [{'variable': 'order', 'value_selector': ['extractB', 'order_no']}]
    failure_b = copy.deepcopy(original['failure'])
    failure_b['id'] = 'failureB'
    p['nodes'].extend([extract_b, check_b, success_b, failure_b])
    original['merge']['config']['variables'] = [['extract', 'order_no'], ['extractB', 'order_no'], ['failure', 'output'], ['failureB', 'output']]
    p['edges'] = [
        {'source': 'start', 'target': 'extract'},
        {'source': 'extract', 'target': 'check'},
        {'source': 'check', 'source_handle': 'ok', 'target': 'success'},
        {'source': 'check', 'source_handle': 'false', 'target': 'failure'},
        {'source': 'success', 'target': 'extractB'},
        {'source': 'extractB', 'target': 'checkB'},
        {'source': 'checkB', 'source_handle': 'ok', 'target': 'successB'},
        {'source': 'checkB', 'source_handle': 'false', 'target': 'failureB'},
        {'source': 'successB', 'target': 'merge'},
        {'source': 'failure', 'target': 'merge'},
        {'source': 'failureB', 'target': 'merge'},
        {'source': 'merge', 'target': 'end'},
    ]
    return p


def test_diagnostics_are_isolated_per_extractor():
    errors = diagnose(two_extractor_plan())
    first = diagnostic(errors, '节点 merge 的 variables[0] ')
    second = diagnostic(errors, '节点 merge 的 variables[1] ')
    assert '读取提取参数 extract.order_no' in first
    assert 'start→extract→check-[false]->failure→merge' in first
    assert 'checkB' not in first
    assert '读取提取参数 extractB.order_no' in second and 'checkB-[false]->failureB→merge' in second
    assert '仅在成功分支内读取 extractB 的原参数' in second


def test_plan_api_rejects_shared_successor_read_without_write(client):
    task = approved(client)
    tid = task['id']
    before = client.get(f'/api/tasks/{tid}').json()
    rejected = client.post(f'/api/tasks/{tid}/plan', json={'revision': before['revision'], 'plan': shared_successor_plan()})
    assert rejected.status_code == 422
    assert '读取提取参数 extract.order_no' in rejected.json()['detail']
    unchanged = client.get(f'/api/tasks/{tid}').json()
    assert unchanged['revision'] == before['revision']
    assert unchanged.get('workflow_plan') == before.get('workflow_plan')
    assert unchanged['messages'] == before['messages']
    saved = client.post(f'/api/tasks/{tid}/plan', json={'revision': before['revision'], 'plan': root_plan()})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body['workflow_plan'] == root_plan()
    assert body['configuration_confirmed'] is False and body['plan_stale'] is False
