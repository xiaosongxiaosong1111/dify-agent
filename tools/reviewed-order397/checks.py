"""Public isolated checks for reviewed-order397: fake Dify and temporary SQLite only.

No real Dify, model, Key, Vault or canonical package is touched.  The full chain
starts from a temporary database with the saved real shape (one old App, eight old
run records, six old diagnostics, policy 1 at 12 starts, five settled budget
entries) and drives the normal product API through both reviewed versions with an
in-process fake Dify transport.  Static source reuse and the order-intent amender
are the trusted public helpers, not reimplemented here.
"""
import asyncio
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'backend'
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tool
import reviewed_order_intent396 as amender
from boundary import Boundary
from storage_guard import guarded, verify
from journey import run as journey
from reviewed_diagnostic_redaction import extend_guard

FAKE_KEY = 'diagnostic-public-fake-key-397'
PUBLIC_OLD_ARCHIVE = 'app-PUBLIC-OLD-ARCHIVE-397'
PUBLIC_OLD_KEY = 'app-PUBLIC-OLD-397'
PUBLIC_OLD_CONSOLE = 'PUBLICCONSOLETOKEN397'
PUBLIC_OLD_CSRF = 'PUBLICCSRFTOKEN397'


class _Stream(httpx.AsyncByteStream):
    def __init__(self, body):
        self.body = body

    async def __aiter__(self):
        yield self.body


def _response(value, status=200, headers=()):
    return httpx.Response(status, headers=[('content-type', 'application/json'), *headers],
                          stream=_Stream(json.dumps(value, ensure_ascii=False).encode()))


def _raw(body, status=200):
    return httpx.Response(status, headers=[('content-type', 'application/json')], content=body)


class FakeDify:
    """In-process console/Chatflow fake; never opens a socket."""

    def __init__(self, boundary, fail_case=None, fail_turn=None, fail_mode=None,
                 fail_service_mode=None, mismatch=None, fail_nodes=(), omit_nodes=(),
                 import_app_id=None):
        self.b = boundary
        self.fail_case = fail_case
        self.fail_turn = fail_turn
        self.fail_mode = fail_mode
        self.fail_service_mode = fail_service_mode
        self.mismatch = mismatch
        self.fail_nodes = set(fail_nodes)
        self.omit_nodes = set(omit_nodes)
        self.import_app_id = import_app_id
        self.apps = {}
        self.messages = {}
        self.runs = {}

    def _nodes(self, graph):
        return [{'id': str(uuid4()), 'node_id': n['id'], 'node_type': n['data']['type'],
                 'title': n['data']['title'],
                 'status': ('failed' if n['id'] in self.fail_nodes else 'succeeded'),
                 'error': ('公开合成失败' if n['id'] in self.fail_nodes else None)}
                for n in graph['nodes'] if n['id'] not in self.omit_nodes]

    async def __call__(self, request):
        b = self.b
        path = request.url.path
        method = request.method
        body = json.loads(request.content) if request.content else {}
        if path == '/console/api/login':
            return _response({'result': 'success'}, 200, [
                ('set-cookie', 'access_token=' + PUBLIC_OLD_CONSOLE + '; Path=/'),
                ('set-cookie', 'csrf_token=' + PUBLIC_OLD_CSRF + '; Path=/')])
        if path == '/console/api/workspaces/current/summary':
            return _response({'id': b.env['console_workspace_id']})
        if path == '/console/api/apps':
            return _response({'data': []})
        if path == '/console/api/apps/imports':
            from app.dsl_roundtrip import parse
            app = self.import_app_id or str(uuid4())
            native = parse(body['yaml_content'], 'advanced-chat')
            self.apps[app] = {'draft': native['workflow'] | {'hash': 'public-' + app},
                              'published': None, 'keys': []}
            return _response({'status': 'completed', 'app_id': app})
        app = path.split('/')[4] if path.startswith('/console/api/apps/') else b.current
        if app in self.apps:
            row = self.apps[app]
            if path == '/console/api/apps/' + app:
                return _response({'id': app, 'mode': 'advanced-chat'})
            if path.endswith('/workflows/draft'):
                return _response(copy.deepcopy(row['draft']))
            if path.endswith('/workflows/publish'):
                if method == 'POST':
                    row['published'] = copy.deepcopy(row['draft']) | {'id': str(uuid4())}
                    return _response({'result': 'success', 'created_at': 1700000000})
                return _response(None, 404) if row['published'] is None else _response(copy.deepcopy(row['published']))
            if path.endswith('/api-keys'):
                if method == 'POST':
                    row['keys'] = [{'id': str(uuid4()), 'token': 'app-PUBLIC-' + str(uuid4())}]
                    return _response(row['keys'][0])
                return _response({'data': row['keys']})
        if self.fail_mode is not None and '/messages/' in path:
            if self.fail_mode == 'invalid_json':
                return _raw(b'not-json')
            if self.fail_mode == 'http_500':
                return _response({'error': '公开合成技术失败'}, 500)
            if self.fail_mode == 'transport':
                raise httpx.ConnectError('公开合成传输失败', request=request)
        if path == '/v1/chat-messages':
            if self.fail_service_mode == 'invalid_json':
                return _raw(b'not-json')
            if self.fail_service_mode == 'http_500':
                return _response({'error': '公开合成技术失败'}, 500)
            if self.fail_service_mode == 'transport':
                raise httpx.ConnectError('公开合成传输失败', request=request)
            case = b.cases[b.case_index]
            second = 'conversation_id' in body
            turn = case['followups'][0] if second else case
            expected = turn['expectation'].get('expected')
            answer = ' '.join(expected) if isinstance(expected, list) else expected
            failed = (self.fail_case is not None and b.case_index == self.fail_case
                      and (self.fail_turn is None or (self.fail_turn == 2 and second)))
            if failed:
                answer = '公开合成业务失败答案'
            cid = body.get('conversation_id') or str(uuid4())
            mid, rid = str(uuid4()), str(uuid4())
            self.messages[mid] = {'id': mid, 'conversation_id': cid, 'workflow_run_id': rid}
            graph = copy.deepcopy(self.apps[b.current]['published']['graph'])
            self.runs[rid] = {'detail': {'id': rid, 'status': 'succeeded', 'graph': graph},
                              'trace': {'data': self._nodes(graph)}}
            return _response({'event': 'message', 'mode': 'advanced-chat', 'id': mid,
                              'message_id': mid, 'conversation_id': cid, 'answer': answer,
                              'metadata': {'usage': {'total_tokens': 10, 'total_price': '0.0001',
                                                     'currency': 'USD'}}})
        if '/messages/' in path:
            value = copy.deepcopy(self.messages[path.rsplit('/', 1)[-1]])
            if self.mismatch == 'message':
                value['conversation_id'] = str(uuid4())
            return _response(value)
        for rid, items in self.runs.items():
            if path.endswith('/' + rid):
                detail = copy.deepcopy(items['detail'])
                if self.mismatch == 'native':
                    detail['id'] = str(uuid4())
                elif self.mismatch == 'source':
                    detail['graph']['nodes'][0]['data']['title'] = '公开合成错图'
                return _response(detail)
            if path.endswith('/' + rid + '/node-executions'):
                return _response(items['trace'])
        raise RuntimeError('Unexpected public fixture path')


def _api_call(api, method, path, body=None):
    r = api.request(method, path, json=body) if body is not None else api.request(method, path)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _json_persist(path, record):
    """Real atomic write plus read-back; rejects sets/NaN before touching the file."""
    json.dumps(record, ensure_ascii=False, allow_nan=False)
    tool.atomic_json(path, record)
    return json.loads(Path(path).read_text('utf-8'))


def rejected(fn, label, types=(RuntimeError,)):
    try:
        fn()
    except types:
        return
    raise AssertionError(label + ' was accepted or wrong error type')


PUBLIC_TOPIC_ANSWERS = {
    'memory': '公开合成链覆盖单轮与同会话接续两轮，只核对运行身份和轮次协议；不验证真实模型的记忆能力、指代消解质量或历史窗口效果。',
    'dialogue': '仅验证公开协议用途：固定回复、轮次编排和停止边界；不验证真实模型对话质量、追问策略或人工升级效果。',
    'agent_tools': '仅使用公开资料检索与答复节点，不调用外部工具或自定义接口。',
    'batch': '本批为单条公开问题，不处理批量数组；出现多项时逐项追问，不静默合并。',
    'retrieval': '公开合成图仅用于静态编译和 HTTP 字段验证；假 Dify 固定返回，不验证真实检索命中、无命中文案或回答模型路径，也不宣称真实业务质量。',
    'external': '本批不接外部接口；订单查询仅为公开合成模拟，不访问真实系统。',
    'trigger': '仅由手工公开示例触发，不配置定时或自动触发器。',
    'human': '无人工审核节点；需要人工时只输出固定客服指引，不自动升级或派发。',
    'loop_policy': '本批不使用循环；若出现重复改写立即停止并说明，不自动重试。',
    'document_processing': '本批不接收文件或扫描件；需要解析时停止并说明需另定范围。',
    'conversation_state': '本批公开示例不使用持久会话状态；不保存跨轮字段或敏感信息。',
    'schedule_time': '本批不启用定时触发，不声明时区或频次语义。',
    'schedule_delivery': '本批不进行定时投递或并发去重。',
    'schedule_operations': '本批不持续运行，无定时费用或启停责任。',
    'json_input_scope': '本批不接收JSON对象输入，不做Schema强制校验。',
    'batch_outcomes': '本批不产生逐项结果或汇总合同。'}


def _topic_answers(backend, task, plan, requirements):
    from app.intake import BASE
    answers = {}
    for key in tool._standard_topics(backend, task, plan, requirements):
        if key in BASE:
            answers[key] = requirements[key]
        elif key in PUBLIC_TOPIC_ANSWERS:
            answers[key] = PUBLIC_TOPIC_ANSWERS[key]
        else:
            raise RuntimeError('unexpected public topic ' + key)
    return answers


def _requirements():
    return {'goal': '公开双版平台核对', 'audience': '公开合成用户', 'input': 'query文字',
            'output': '固定无答案文案：' + amender.OLD_NO_HIT_TEXT,
            'rules': '只按本批已审图运行；不改期望',
            'knowledge': '不适用', 'exceptions': '技术失败停止', 'tests': '六例七轮'}


def _cases(requirements):
    cases = [{'id': 'case' + str(i), 'name': '样例' + str(i), 'input': {'query': '公开问题' + str(i)},
              'expectation': {'mode': 'equals', 'target': 'answer',
                              'expected': (amender.OLD_NO_HIT_TEXT if i == 3 else '答案' + str(i))},
              'required': True} for i in range(1, 7)]
    cases[5]['followups'] = [{'input': {'query': 'DEMO-001'},
                              'expectation': {'mode': 'equals', 'target': 'answer', 'expected': '补号答案'}}]
    return cases


def _node_index(plan, node_id):
    ids = [n.get('id') for n in plan['nodes']]
    assert ids.count(node_id) == 1, node_id
    return ids.index(node_id)


def _synthetic_sources():
    classes = [dict(row) for row in amender.CLASSES]
    original = {'schema_version': 1, 'conversation_variables': [], 'nodes': [
        {'id': 'start', 'type': 'start', 'title': '开始', 'config': {'variables': []}},
        {'id': 'classify', 'type': 'question-classifier', 'title': '诉求分类', 'config': {
            'classes': classes, 'query_variable_selector': ['sys', 'query'],
            'instruction': amender.OLD_INSTRUCTION,
            'unmatched_policy': {'behavior': 'first_class', 'class_id': 'faq'}}},
        {'id': 'no_hit_text', 'type': 'template-transform', 'title': '无命中固定回复',
         'config': {'template': amender.OLD_NO_HIT_TEXT, 'variables': []}},
        {'id': 'faq_llm', 'type': 'llm', 'title': '资料回答',
         'config': {'system_prompt': '仅依据资料回答；无命中时逐字回复：' + amender.OLD_NO_HIT_TEXT,
                    'user_prompt': '{{#sys.query#}}'}},
        {'id': 'faq_answer', 'type': 'answer', 'title': '资料回答输出',
         'config': {'answer': '{{#faq_llm.text#}}'}},
        {'id': 'order_reply', 'type': 'template-transform', 'title': '订单回复',
         'config': {'template': '模拟订单查询。', 'variables': []}},
        {'id': 'order_answer', 'type': 'answer', 'title': '订单输出',
         'config': {'answer': '{{#order_reply.output#}}'}},
        {'id': 'scope_reply', 'type': 'template-transform', 'title': '范围外回复',
         'config': {'template': '范围外请求。', 'variables': []}},
        {'id': 'scope_answer', 'type': 'answer', 'title': '范围外输出',
         'config': {'answer': '{{#scope_reply.output#}}'}}],
        'edges': [
            {'source': 'start', 'target': 'classify'},
            {'source': 'classify', 'source_handle': 'faq', 'target': 'no_hit_text'},
            {'source': 'classify', 'source_handle': 'order', 'target': 'order_reply'},
            {'source': 'classify', 'source_handle': 'out_of_scope', 'target': 'scope_reply'},
            {'source': 'no_hit_text', 'target': 'faq_llm'},
            {'source': 'faq_llm', 'target': 'faq_answer'},
            {'source': 'order_reply', 'target': 'order_answer'},
            {'source': 'scope_reply', 'target': 'scope_answer'}]}
    modified = copy.deepcopy(original)
    modified['nodes'][_node_index(modified, 'no_hit_text')]['config']['template'] = amender.NEW_NO_HIT_TEXT
    prompt = modified['nodes'][_node_index(modified, 'faq_llm')]['config']['system_prompt']
    modified['nodes'][_node_index(modified, 'faq_llm')]['config']['system_prompt'] = prompt.replace(
        amender.OLD_NO_HIT_TEXT, amender.NEW_NO_HIT_TEXT, 1)
    return original, modified


def _compile(backend, task, plan):
    compile_workflow_plan, core, parse = tool._backend_modules(backend)
    content, validation = compile_workflow_plan({**task, 'workflow_plan': plan})
    if not (isinstance(validation, dict) and validation.get('valid') is True):
        raise RuntimeError('synthetic compile failed: ' + '; '.join(validation.get('errors') or []))
    root = parse(content, 'advanced-chat')
    return root, core(root['workflow'])


def _expectations(original, modified):
    ids = {n['id'] for n in original['workflow']['graph']['nodes']}
    assert {'start', 'classify', 'no_hit_text', 'faq_llm', 'faq_answer'} <= ids
    table = {}
    for i in range(1, 7):
        entry = {'must': ['start', 'classify'], 'must_not': [],
                 'any_of': [['faq_answer'], ['order_answer'], ['scope_answer']]}
        table['case' + str(i)] = {'1': copy.deepcopy(entry)}
        if i == 6:
            table['case' + str(i)]['2'] = copy.deepcopy(entry)
    return table


def _target_contract(backend, task, requirements, cases):
    source_original, source_modified = _synthetic_sources()
    expected_original, expected_modified = amender.amend_pair(source_original, source_modified)
    anchors = (tool.SOURCE_ORIGINAL_GRAPH_SHA, tool.SOURCE_MODIFIED_GRAPH_SHA,
               tool.TARGET_ORIGINAL_GRAPH_SHA, tool.TARGET_MODIFIED_GRAPH_SHA,
               tool.NODE_COUNT, tool.EDGE_COUNT)
    tool.SOURCE_ORIGINAL_GRAPH_SHA = tool.digest(source_original)
    tool.SOURCE_MODIFIED_GRAPH_SHA = tool.digest(source_modified)
    tool.TARGET_ORIGINAL_GRAPH_SHA = tool.digest(expected_original)
    tool.TARGET_MODIFIED_GRAPH_SHA = tool.digest(expected_modified)
    tool.NODE_COUNT = len(expected_original['nodes'])
    tool.EDGE_COUNT = len(expected_original['edges'])
    try:
        target_original, target_modified = tool._check_targets(source_original, source_modified)
        assert target_original == expected_original and target_modified == expected_modified
    finally:
        (tool.SOURCE_ORIGINAL_GRAPH_SHA, tool.SOURCE_MODIFIED_GRAPH_SHA,
         tool.TARGET_ORIGINAL_GRAPH_SHA, tool.TARGET_MODIFIED_GRAPH_SHA,
         tool.NODE_COUNT, tool.EDGE_COUNT) = anchors
    original_native, original_core = _compile(backend, task, target_original)
    modified_native, modified_core = _compile(backend, task, target_modified)
    expectations = _expectations(original_native, modified_native)
    modified_cases = copy.deepcopy(cases)
    hits = [i for i, c in enumerate(modified_cases)
            if c['expectation']['expected'] == amender.OLD_NO_HIT_TEXT]
    assert len(hits) == 1
    modified_cases[hits[0]]['expectation']['expected'] = amender.NEW_NO_HIT_TEXT
    modified_requirements = copy.deepcopy(requirements)
    modified_requirements['output'] = requirements['output'].replace(
        amender.OLD_NO_HIT_TEXT, amender.NEW_NO_HIT_TEXT, 1)
    topic_original = _topic_answers(backend, task, target_original, requirements)
    topic_modified = _topic_answers(backend, task, target_modified, modified_requirements)
    topic_answers = {'original': topic_original, 'modified': topic_modified}
    contract = {'owner_task_id': task.get('id'),
                'review_source': {'authority': 'standing_delegated_content_review',
                                  'actor': tool.REVIEW_ACTOR, 'human_signoff': False,
                                  'decision': 'proceed'},
                'topic_answers': topic_answers,
                'original': {'plan': target_original, 'native': original_native, 'core': original_core,
                             'trace_expectations': expectations,
                             'requirements': copy.deepcopy(requirements),
                             'cases': copy.deepcopy(cases)},
                'modified': {'plan': target_modified, 'native': modified_native, 'core': modified_core,
                             'trace_expectations': expectations,
                             'requirements': modified_requirements,
                             'cases': modified_cases}}
    fixture = {'task_name': task.get('name'), 'cases': copy.deepcopy(cases),
               'requirements': copy.deepcopy(requirements),
               'changed_no_hit_reply': amender.NEW_NO_HIT_TEXT,
               'inputs': {'no_hit_reply': amender.OLD_NO_HIT_TEXT},
               'topic_answers': topic_answers}
    return {'source_original': source_original, 'source_modified': source_modified,
            'target_original': target_original, 'target_modified': target_modified,
            'fixture': fixture, 'contract': contract}


def _counting_store(provider_id, reads):
    from app.storage import Store

    class CountingStore(Store):
        def secret(self, item, key):
            if item == provider_id and key == 'api_key':
                if reads[0] >= tool.DIAGNOSTIC_MAX_READS:
                    raise RuntimeError('diagnostic key read budget exceeded')
                reads[0] += 1
            return super().secret(item, key)

    return CountingStore


def _old_result(mid, cid, answer):
    return {'id': mid, 'message_id': mid, 'conversation_id': cid,
            'mode': 'advanced-chat', 'answer': answer}


def _old_diagnostics(run, app_id, environment_id, conversation_mid=None, conversation_cid=None):
    report = {'id': str(uuid4()), 'run_id': run['id'], 'source_hash': tool.run_source_hash(run),
              'app_id': app_id, 'source_revision': run['revision'], 'environment_id': environment_id}
    if conversation_mid is not None:
        report['selected_turn'] = 1
        report['remote_id_resolution'] = {'message_id': conversation_mid,
                                          'conversation_id': conversation_cid,
                                          'workflow_run_id': str(uuid4())}
    return report


def _seed(tmp, h, data, source):
    from app import main as seed_main
    from app.run_diagnostics import binding as product_binding
    from fastapi.testclient import TestClient

    env_id, workspace, existing = tool.ENVIRONMENT_ID, tool.WORKSPACE_ID, tool.EXISTING_APP_ID
    provider_id = str(uuid4())
    env = {'id': env_id, 'name': '公开合成Dify', 'base_url': 'https://public-dify.invalid',
           'version': '1.17.1', 'console_workspace_id': workspace,
           'console_login_binding': {'base_url': 'https://public-dify.invalid', 'version': '1.17.1',
                                     'workspace_id': workspace},
           'service_app_id': existing, 'connection_revision': str(uuid4()),
           'capabilities': {'console': 'verified', 'datasets': 'untested',
                            'runtime': 'registered_unverified'}}
    source.put_with_secrets('environment', env_id, env, {
        'console_token': PUBLIC_OLD_CONSOLE, 'csrf_token': PUBLIC_OLD_CSRF,
        'service_api_key': PUBLIC_OLD_KEY, 'dataset_api_key': 'dataset-PUBLIC-OLD',
        'console_login_email': 'public@example.invalid', 'console_login_password': 'PUBLIC_ONLY'})
    source.put('provider', provider_id, {'id': provider_id, 'name': '公开合成助手模型',
                                         'provider': 'custom', 'base_url': 'https://public-model.invalid/v1',
                                         'model': 'public-model', 'role': 'main',
                                         'protocol': 'openai-compatible',
                                         'capabilities': {'text': 'untested'}})
    source.set_secret(provider_id, 'api_key', FAKE_KEY)
    source.set_secret(env_id + ':app-runtime:' + existing, 'service_api_key', PUBLIC_OLD_ARCHIVE)
    source.put('app_runtime_credential', env_id + ':app-runtime:' + existing,
               {'id': env_id + ':app-runtime:' + existing, 'environment_id': env_id,
                'app_id': existing, 'state': 'succeeded'})
    key_creation_id = str(uuid4())
    source.put('app_runtime_key_creation', key_creation_id,
               {'id': key_creation_id, 'task_id': tool.TASK_ID, 'environment_id': env_id,
                'app_id': existing, 'state': 'succeeded'})
    h.store = source
    h.DATA_ROOT = data
    requirements = _requirements()
    cases = _cases(requirements)
    config = copy.deepcopy(h.CONFIG_DEFAULT)
    config.update(dify_model_provider='deepseek', dify_model='deepseek-flash',
                  assistant_provider_id=provider_id,
                  resource_plan='仅公开本机合成平台核对，不新建Task/库/模型。')
    source_original, _ = _synthetic_sources()
    name = '公开397平台任务'
    with TestClient(h.app) as api:
        task = _api_call(api, 'POST', '/api/tasks',
                         {'name': name, 'app_type': 'advanced-chat', 'environment_id': env_id})
        tid = task['id']
        _api_call(api, 'PATCH', '/api/tasks/' + tid,
                  {'expected_revision': task['revision'], 'requirements': requirements,
                   'configuration': config})
        task = _api_call(api, 'GET', '/api/tasks/' + tid)
        _api_call(api, 'POST', '/api/tasks/' + tid + '/test-cases',
                  {'revision': task['revision'], 'cases': cases})
        task = _api_call(api, 'GET', '/api/tasks/' + tid)
        state = _api_call(api, 'GET', '/api/tasks/' + tid + '/intake')
        answers = _topic_answers(BACKEND, task, source_original, requirements)
        task = _api_call(api, 'POST', '/api/tasks/' + tid + '/intake/manual', {
            'revision': task['revision'], 'context_token': state['context_token'],
            'answers': answers, 'acknowledge_review': True, 'actor': 'agent_delegated',
            'actor_note': '公开合成代理按冻结售后逐项复核；是代理受托复核，不是人类签收。'})
        _api_call(api, 'POST', '/api/tasks/' + tid + '/confirm',
                  {'kind': 'requirements', 'revision': task['revision']})
        task = _api_call(api, 'GET', '/api/tasks/' + tid)
        task = _api_call(api, 'POST', '/api/tasks/' + tid + '/plan',
                         {'revision': task['revision'], 'plan': source_original})
        _api_call(api, 'POST', '/api/tasks/' + tid + '/confirm',
                  {'kind': 'configuration', 'revision': task['revision']})
        task = _api_call(api, 'GET', '/api/tasks/' + tid)
        task = _api_call(api, 'POST', '/api/tasks/' + tid + '/build',
                         {'revision': task['revision']})
        task = _api_call(api, 'GET', '/api/tasks/' + tid)
    assert task.get('artifact') and task['artifact'].get('validation', {}).get('valid') is True
    task['revision'] = 8
    task['artifact']['revision'] = 8
    task['status'] = 'run_completed'
    task['plan_source'] = 'manual'
    task['plan_stale'] = False
    task['requirements_confirmed'] = True
    task['configuration_confirmed'] = True
    task['dify_app_id'] = existing
    task['test_cases'] = copy.deepcopy(cases)
    task['requirements'] = copy.deepcopy(requirements)
    task['configuration'] = copy.deepcopy(config)
    task['planning_runs'] = [{'id': str(uuid4()), 'status': 'succeeded', 'revision': 8}]
    task['interview_runs'] = [{'id': str(uuid4()), 'status': 'succeeded', 'revision': 8}]
    task['interview_attempts'] = [{'id': str(uuid4()), 'status': 'succeeded'}]
    task['active_interview_id'] = None
    task['active_image_operation_id'] = None
    now = seed_main.now()
    binding = product_binding(env)
    import_run = {'id': str(uuid4()), 'kind': 'import', 'revision': 8, 'environment_id': env_id,
                  'status': 'success', 'app_id': existing, 'app_type': 'advanced-chat',
                  'environment_binding': binding, 'result': {'app_id': existing}, 'error': '',
                  'created_at': now, 'completed_at': now}
    publish_run = {'id': str(uuid4()), 'kind': 'publish', 'revision': 8, 'environment_id': env_id,
                   'status': 'success', 'app_id': existing, 'app_type': 'advanced-chat',
                   'environment_binding': binding,
                   'result': {'app_id': existing, 'state': 'succeeded'}, 'error': '',
                   'created_at': now, 'completed_at': now}
    run_rows = []
    for index in range(5):
        mid, cid = str(uuid4()), str(uuid4())
        run = {'id': str(uuid4()), 'kind': 'run', 'revision': 8, 'environment_id': env_id,
               'status': 'success', 'app_id': existing, 'app_type': 'advanced-chat',
               'environment_binding': binding, 'input': {'query': '旧问题' + str(index)},
               'test_case': {'id': 'old-single-' + str(index), 'input': {'query': '旧问题' + str(index)},
                             'expectation': {'mode': 'equals', 'target': 'answer',
                                             'expected': '旧答案' + str(index)}},
               'result': _old_result(mid, cid, '旧答案' + str(index)),
               'evaluation': {'status': 'passed'}, 'error': '', 'created_at': now,
               'completed_at': now}
        run['diagnostics'] = [_old_diagnostics(run, existing, env_id)]
        run_rows.append(run)
    failed_mid, failed_cid = str(uuid4()), str(uuid4())
    failed_answer = '旧失败轮答案'
    conversation_result = {'conversation_case': True, 'complete': False,
                           'turns': [{'index': 1, 'status': 'success', 'source_conversation_id': None,
                                      'result': _old_result(failed_mid, failed_cid, failed_answer),
                                      'evaluation': {'status': 'failed'}}],
                           'conversation_id': failed_cid, 'answer': failed_answer,
                           'stop_reason': 'rule_failed'}
    failed_run = {'id': str(uuid4()), 'kind': 'run', 'revision': 8, 'environment_id': env_id,
                  'status': 'success', 'app_id': existing, 'app_type': 'advanced-chat',
                  'environment_binding': binding, 'input': {'query': '旧缺号问题'},
                  'test_case': {'id': 'old-conversation', 'input': {'query': '旧缺号问题'},
                                'expectation': {'mode': 'equals', 'target': 'answer',
                                                'expected': '旧补号答案'},
                                'followups': [{'input': {'query': 'DEMO-OLD'},
                                               'expectation': {'mode': 'equals', 'target': 'answer',
                                                               'expected': '旧补号答案'}}]},
                  'result': conversation_result, 'evaluation': {'status': 'failed'}, 'error': '',
                  'created_at': now, 'completed_at': now}
    failed_run['diagnostics'] = [_old_diagnostics(failed_run, existing, env_id,
                                                  failed_mid, failed_cid)]
    run_rows.append(failed_run)
    task['runs'] = [import_run, publish_run] + run_rows
    source.put('task', tid, task)
    budget = {'id': tid, 'policy_revision': 1, 'limit_usd': '0.600',
              'entries': [{'id': str(uuid4()), 'operation_id': str(uuid4()), 'revision': 8,
                           'kind': 'plan', 'provider_id': provider_id, 'model': 'public-model',
                           'pricing': {}, 'reserved_usd': '0.001', 'charged_usd': '0.001',
                           'status': 'settled', 'call_status': 'returned',
                           'cost_basis': 'reported_usage', 'usage': {'completion_tokens': 1},
                           'policy_revision': 1} for _ in range(5)],
              'policy_history': [], 'excluded_history_present': False,
              'scope': 'since_ledger_start', 'created_at': now}
    source.put('task_budget', tid, budget)
    limits = {'id': tid, 'policy_revision': 1, 'max_started_runs': 12,
              'max_total_minutes': 45, 'max_reported_cost_usd': None, 'updated_at': now,
              'history': [{'before': {'max_started_runs': None, 'max_total_minutes': None,
                                      'max_reported_cost_usd': None},
                           'after': {'max_started_runs': 12, 'max_total_minutes': 45,
                                     'max_reported_cost_usd': None},
                           'note': '公开已有首例策略', 'created_at': now, 'source': 'user'}]}
    source.put('execution_limits', tid, limits)
    return tid, env, provider_id, requirements, cases, name


def _setup(tmp, fail_case=None, fail_turn=None, fail_mode=None, fail_service_mode=None,
           mismatch=None, expected_stop=False):
    os.environ['FLOWCRAFT_DATA_DIR'] = str(Path(tmp) / 'data')
    from app import main as h
    from app.storage import Store
    from fastapi.testclient import TestClient

    data = Path(tmp) / 'data'
    source = Store(data)
    tid, env, provider_id, requirements, cases, name = _seed(tmp, h, data, source)
    built = _target_contract(BACKEND, {'id': tid, 'name': name, 'app_type': 'advanced-chat',
                                       'configuration': source.get('task', tid)['configuration'],
                                       'messages': []}, requirements, cases)
    fixture, contract = built['fixture'], built['contract']
    initial_task = source.get('task', tid)
    initial_budget = source.get('task_budget', tid)
    initial_limits = source.get('execution_limits', tid)
    old_capture = tool.capture(data)
    record = {'state': 'running', 'physical_http': 0, 'automatic_retry': False,
              'model_http_started': 0}
    progress = Path(tmp) / 'progress.json'
    b = Boundary(env, fixture, contract, record, tool.known_apps(data))
    b.owner = tid
    b.save = lambda: _json_persist(progress, b.record)
    reads = [0]
    Base = _counting_store(provider_id, reads)
    scope = {'provider_id': provider_id, 'purpose': tool.DIAGNOSTIC_PURPOSE,
             'memory_only': True, 'model_calls': 0, 'max_reads': tool.DIAGNOSTIC_MAX_READS}
    Guarded = guarded(Base, env, contract, b, old_capture, initial_task, initial_budget,
                      initial_limits=initial_limits,
                      source_plan_sha=tool.digest(built['source_original']))
    Scoped = extend_guard(Guarded, Base, b, initial_task, scope)
    h.store = Scoped(data)
    h.DATA_ROOT = data
    original_sync = httpx.HTTPTransport.handle_request
    original_async = httpx.AsyncHTTPTransport.handle_async_request
    original_model = getattr(h, 'call_model', None)
    original_budget = getattr(getattr(h, 'budgets', None), 'call', None)

    def forbidden(*args, **kwargs):
        raise RuntimeError('Sierra model/synchronous HTTP forbidden')

    h.call_model = forbidden
    if getattr(h, 'budgets', None) is not None:
        h.budgets.call = forbidden
    httpx.HTTPTransport.handle_request = forbidden
    synthetic = FakeDify(b, fail_case, fail_turn, fail_mode, fail_service_mode, mismatch)

    async def intercepted(own, request):
        async def physical(req):
            record['physical_http'] += 1
            return await original_async(own, req)
        return await b.dispatch(synthetic, request)

    httpx.AsyncHTTPTransport.handle_async_request = intercepted
    error = None
    result = None
    try:
        with TestClient(h.app) as api:
            result = journey(api, h, b, fixture, contract, Path(tmp), scope=scope)
    except Exception as exc:
        if not (fail_case is not None or fail_mode is not None
                or fail_service_mode is not None or mismatch is not None or expected_stop):
            raise
        error = str(exc)
        b.record.update(state='stopped', failure_type=type(exc).__name__)
        try:
            b.save()
        except Exception:
            pass
    finally:
        httpx.AsyncHTTPTransport.handle_async_request = original_async
        httpx.HTTPTransport.handle_request = original_sync
        if original_model is not None:
            h.call_model = original_model
        if original_budget is not None and getattr(h, 'budgets', None) is not None:
            h.budgets.call = original_budget
    assert httpx.AsyncHTTPTransport.handle_async_request is original_async, 'transport not restored'
    assert httpx.HTTPTransport.handle_request is original_sync, 'sync transport not restored'
    check = verify(h.store, env, b, old_capture, initial_task, initial_budget,
                   initial_limits=initial_limits)
    saved = h.get_task(tid)
    ledger = h.store.get('task_budget', tid)
    stored_limits = h.store.get('execution_limits', tid)
    assert check['original_objects_kept'] and check['old_credentials_and_assets_kept']
    assert check['task_prefix_kept'] and check['budget_kept']
    assert saved['runs'][:len(initial_task['runs'])] == initial_task['runs'], 'old runs changed'
    assert ledger['entries'] == initial_budget['entries'], 'old budget changed'
    assert record['physical_http'] == 0, 'fake transport reached a socket'
    return {'result': result, 'error': error, 'boundary': b, 'record': record,
            'saved': saved, 'ledger': ledger, 'limits': stored_limits, 'check': check,
            'reads': reads[0], 'initial_task': initial_task, 'budget': initial_budget,
            'contract': contract, 'scope': scope, 'tmp': Path(tmp), 'env': env,
            'env_now': h.store.get('environment', tool.ENVIRONMENT_ID)}


def _assert_policy(out):
    limits = out['limits']
    assert limits['policy_revision'] == 2 and limits['max_started_runs'] == 18
    assert limits['max_total_minutes'] == 45 and limits['max_reported_cost_usd'] is None
    assert len(limits['history']) == 2, limits['history']
    assert limits['history'][-1]['before'] == {'max_started_runs': 12, 'max_total_minutes': 45,
                                               'max_reported_cost_usd': None}
    assert limits['history'][-1]['after'] == {'max_started_runs': 18, 'max_total_minutes': 45,
                                              'max_reported_cost_usd': None}
    assert limits['history'][-1]['source'] == 'user'


def test_full_synthetic_chain():
    with tempfile.TemporaryDirectory() as tmp:
        out = _setup(tmp)
        result = out['result']
        saved = out['saved']
        assert result['state'] == 'passed' and result['counts']['model'] == 0
        stats = result['stats']
        assert stats['apps'] and len(stats['apps']) == 2
        assert stats['publishes'] == 2 and stats['keys'] == 2
        assert stats['starts'] == 12 and stats['services'] == 14
        assert stats['diagnostics'] == 14 and stats['bundles'] == 2
        counts = out['boundary'].counts
        assert counts['run'] == 14 and counts['import'] == 2 and counts['publish'] == 2
        assert counts['key'] == 2 and counts['login'] == 1 and counts['model'] == 0
        assert counts['reads'] <= 80, counts['reads']
        assert out['reads'] == 14, out['reads']
        runs = [r for r in saved['runs'] if r.get('kind') == 'run']
        assert len(runs) == 18
        assert len([r for r in saved['runs'] if r.get('kind') == 'import']) == 3
        assert len([r for r in saved['runs'] if r.get('kind') == 'publish']) == 3
        old_runs = [r for r in runs if r.get('revision') == 8]
        assert len(old_runs) == 6
        assert len([r for r in old_runs if (r.get('evaluation') or {}).get('status') == 'passed']) == 5
        new_passed = [r for r in runs if r.get('revision') != 8
                      and (r.get('evaluation') or {}).get('status') == 'passed']
        assert len(new_passed) == 12
        revisions = {r['revision'] for r in new_passed}
        assert len(revisions) == 2
        for revision in revisions:
            assert len([r for r in new_passed if r['revision'] == revision]) == 6
        _assert_policy(out)
        assert out['saved']['environment_id'] == tool.ENVIRONMENT_ID
        environment = out['env_now']
        assert environment['capabilities']['runtime'] == 'registered_unverified'
        assert (out['tmp'] / 'original.zip').is_file() and (out['tmp'] / 'modified.zip').is_file()
        assert out['check']['policy_updated'] is True


def test_first_service_technical_failure_is_one_dispatch():
    for mode in ('invalid_json', 'http_500', 'transport'):
        with tempfile.TemporaryDirectory() as tmp:
            out = _setup(tmp, fail_service_mode=mode)
            b = out['boundary']
            counts = b.counts
            assert out['error'] is not None and b.halted
            assert counts['run'] == 1, counts
            assert counts['import'] == 1 and counts['publish'] == 1 and counts['key'] == 1
            assert 'failure_capture' not in out['record']
            assert out['record']['physical_http'] == 0
            assert len([r for r in out['saved']['runs'] if r.get('kind') == 'run']) == 7


def test_business_failure_capture_is_bounded():
    with tempfile.TemporaryDirectory() as tmp:
        out = _setup(tmp, fail_case=0)
        b = out['boundary']
        assert b.halted and out['error'] is not None
        capture = out['record'].get('failure_capture', {})
        assert capture.get('reports_attempted') == 1
        assert capture.get('management_reads', 99) <= 4
        assert capture.get('state') in {'captured', 'unavailable'}
        assert b.counts['run'] == 1 and b.counts['import'] == 1
        assert b.counts['publish'] == 1 and b.counts['key'] == 1
        assert len([r for r in out['saved']['runs'] if r.get('kind') == 'run']) == 7


def test_second_turn_business_failure_selects_that_turn():
    with tempfile.TemporaryDirectory() as tmp:
        out = _setup(tmp, fail_case=5, fail_turn=2)
        b = out['boundary']
        capture = out['record'].get('failure_capture', {})
        assert b.halted and out['error'] is not None
        assert capture.get('turn') == 2
        assert capture.get('management_reads', 99) <= 4
        assert capture.get('state') in {'captured', 'unavailable'}
        assert b.counts['run'] == 7, b.counts
        assert len([r for r in out['saved']['runs'] if r.get('kind') == 'run']) == 12


def test_diagnostic_identity_rejections():
    for mismatch, needle in (('message', 'Message mapping mismatch'),
                             ('native', 'Native execution graph/identity mismatch'),
                             ('source', 'Native execution graph/identity mismatch')):
        with tempfile.TemporaryDirectory() as tmp:
            out = _setup(tmp, mismatch=mismatch)
            assert out['error'] is not None and needle in out['error'], out['error']
            assert out['boundary'].counts['run'] == 1
            assert out['boundary'].counts['import'] == 1


def test_diagnostic_read_technically_stops():
    for mode in ('invalid_json', 'http_500', 'transport'):
        with tempfile.TemporaryDirectory() as tmp:
            out = _setup(tmp, fail_mode=mode)
            assert out['error'] is not None and out['boundary'].halted
            assert 'failure_capture' not in out['record']
            assert out['boundary'].counts['run'] == 1


def test_trusted_amender_changes_only_the_instruction():
    source_original, source_modified = _synthetic_sources()
    expected_original, expected_modified = amender.amend_pair(source_original, source_modified)
    for source, target in ((source_original, expected_original), (source_modified, expected_modified)):
        changes = tool._diff(source, target)
        assert len(changes) == 1, changes
        path, old, new = changes[0]
        assert tuple(path) == ('nodes', _node_index(source, 'classify'), 'config', 'instruction')
        assert old == amender.OLD_INSTRUCTION and new == amender.NEW_INSTRUCTION
        assert target['conversation_variables'] == source['conversation_variables']
    tool._sentence_changes(expected_original, expected_modified)
    extra = copy.deepcopy(expected_modified)
    extra['nodes'][_node_index(extra, 'order_reply')]['config']['template'] = '额外改动'
    rejected(lambda: tool._sentence_changes(expected_original, extra),
             'third modified field')
    extra = copy.deepcopy(source_modified)
    extra['nodes'][_node_index(extra, 'classify')]['config']['temperature'] = 0.9
    rejected(lambda: amender.amend_pair(source_original, extra),
             'extra classifier temperature', types=(ValueError, RuntimeError))
    extra = copy.deepcopy(source_modified)
    extra['conversation_variables'] = [{'name': 'x', 'value': 'y'}]
    rejected(lambda: amender.amend_pair(source_original, extra),
             'extra state declaration', types=(ValueError, RuntimeError))
    extra = copy.deepcopy(source_original)
    extra['nodes'].append({'id': 'code_extra', 'type': 'code', 'title': '额外代码',
                           'config': {'code_language': 'python3', 'code': 'def main():\n    return {}'}})
    rejected(lambda: amender.amend_pair(extra, source_modified),
             'extra code node', types=(ValueError, RuntimeError))
    cases = _cases(_requirements())
    two = copy.deepcopy(cases)
    two[0]['expectation']['expected'] = amender.OLD_NO_HIT_TEXT
    two[1]['expectation']['expected'] = amender.OLD_NO_HIT_TEXT
    rejected(lambda: tool._changed_cases(two), 'two old-answer expectations')
    rejected(lambda: tool._modified_requirements({'output': '没有无命中句子'}),
             'missing requirements sentence')
    anchors = (tool.SOURCE_ORIGINAL_GRAPH_SHA, tool.SOURCE_MODIFIED_GRAPH_SHA,
               tool.TARGET_ORIGINAL_GRAPH_SHA, tool.TARGET_MODIFIED_GRAPH_SHA,
               tool.NODE_COUNT, tool.EDGE_COUNT)
    tool.SOURCE_ORIGINAL_GRAPH_SHA = tool.digest(source_original)
    tool.SOURCE_MODIFIED_GRAPH_SHA = tool.digest(source_modified)
    tool.TARGET_ORIGINAL_GRAPH_SHA = tool.digest(expected_original)
    tool.TARGET_MODIFIED_GRAPH_SHA = tool.digest(expected_modified)
    tool.NODE_COUNT = len(expected_original['nodes'])
    tool.EDGE_COUNT = len(expected_original['edges'])
    try:
        first, second = tool._check_targets(source_original, source_modified)
        assert first == expected_original and second == expected_modified
        tool.TARGET_ORIGINAL_GRAPH_SHA = '0' * 64
        rejected(lambda: tool._check_targets(source_original, source_modified),
                 'wrong target graph anchor')
    finally:
        (tool.SOURCE_ORIGINAL_GRAPH_SHA, tool.SOURCE_MODIFIED_GRAPH_SHA,
         tool.TARGET_ORIGINAL_GRAPH_SHA, tool.TARGET_MODIFIED_GRAPH_SHA,
         tool.NODE_COUNT, tool.EDGE_COUNT) = anchors


def _inspect_task(plan, binding, provider_id, artifact_sha, artifact_name):
    env_id = tool.ENVIRONMENT_ID
    now = '2026-11-28T00:00:00+00:00'
    run_rows = []
    for index in range(5):
        mid, cid = str(uuid4()), str(uuid4())
        run = {'id': str(uuid4()), 'kind': 'run', 'revision': 8, 'environment_id': env_id,
               'status': 'success', 'app_id': tool.EXISTING_APP_ID, 'app_type': 'advanced-chat',
               'environment_binding': binding, 'input': {'query': '旧问题' + str(index)},
               'test_case': {'id': 'old-single-' + str(index)},
               'result': _old_result(mid, cid, '旧答案' + str(index)),
               'evaluation': {'status': 'passed'}, 'error': '', 'created_at': now,
               'completed_at': now}
        run['diagnostics'] = [_old_diagnostics(run, tool.EXISTING_APP_ID, env_id)]
        run_rows.append(run)
    mid, cid, answer = str(uuid4()), str(uuid4()), '旧失败轮答案'
    result = {'conversation_case': True, 'complete': False,
              'turns': [{'index': 1, 'status': 'success', 'source_conversation_id': None,
                         'result': _old_result(mid, cid, answer),
                         'evaluation': {'status': 'failed'}}],
              'conversation_id': cid, 'answer': answer, 'stop_reason': 'rule_failed'}
    failed = {'id': str(uuid4()), 'kind': 'run', 'revision': 8, 'environment_id': env_id,
              'status': 'success', 'app_id': tool.EXISTING_APP_ID, 'app_type': 'advanced-chat',
              'environment_binding': binding, 'input': {'query': '旧缺号问题'},
              'test_case': {'id': 'old-conversation', 'input': {'query': '旧缺号问题'},
                            'expectation': {'mode': 'equals', 'target': 'answer', 'expected': '旧补号'},
                            'followups': [{'input': {'query': 'DEMO-OLD'}}]},
              'result': result, 'evaluation': {'status': 'failed'}, 'error': '',
              'created_at': now, 'completed_at': now}
    failed['diagnostics'] = [_old_diagnostics(failed, tool.EXISTING_APP_ID, env_id, mid, cid)]
    run_rows.append(failed)
    runs = [{'id': str(uuid4()), 'kind': 'import', 'status': 'success',
             'result': {'app_id': tool.EXISTING_APP_ID}},
            {'id': str(uuid4()), 'kind': 'publish', 'status': 'success',
             'result': {'app_id': tool.EXISTING_APP_ID}},
            *run_rows]
    return {'id': tool.TASK_ID, 'revision': 8, 'plan_source': 'manual',
            'status': 'run_completed', 'requirements_confirmed': True,
            'configuration_confirmed': True, 'dify_app_id': tool.EXISTING_APP_ID,
            'environment_id': env_id, 'workflow_plan': copy.deepcopy(plan),
            'artifact': {'revision': 8, 'filename': artifact_name, 'sha256': artifact_sha},
            'configuration': {'assistant_provider_id': provider_id}, 'runs': runs}


def test_inspect_existing_real_multiturn_shape():
    anchor = tool.SOURCE_ORIGINAL_GRAPH_SHA
    original_readers = (tool.ro_get, tool.ro_list, tool.ro_secret_cipher)
    with tempfile.TemporaryDirectory(prefix='public-inspect397-') as tmp:
        project = Path(tmp)
        folder = project / 'data' / tool.TASK_ID
        folder.mkdir(parents=True)
        body = b'public-artifact-bytes-397\n'
        (folder / 'artifact-r8.yaml').write_bytes(body)
        source_original, _ = _synthetic_sources()
        provider_id = str(uuid4())
        env = {'id': tool.ENVIRONMENT_ID, 'base_url': 'https://public-dify.invalid',
               'version': '1.17.1', 'console_workspace_id': tool.WORKSPACE_ID,
               'service_app_id': tool.EXISTING_APP_ID,
               'console_login_binding': {'base_url': 'https://public-dify.invalid',
                                         'version': '1.17.1', 'workspace_id': tool.WORKSPACE_ID}}
        binding = tool._binding(env)
        task = _inspect_task(source_original, binding, provider_id,
                             hashlib.sha256(body).hexdigest(), 'artifact-r8.yaml')
        budget = {'id': tool.TASK_ID, 'limit_usd': '0.600', 'policy_revision': 1,
                  'entries': [{'status': 'settled', 'call_status': 'returned'} for _ in range(5)]}
        limits = {'id': tool.TASK_ID, 'policy_revision': 1, 'max_started_runs': 12,
                  'max_total_minutes': 45, 'max_reported_cost_usd': None,
                  'history': [{'source': 'user'}]}
        auth = {'id': tool.ENVIRONMENT_ID + ':app-runtime:' + tool.EXISTING_APP_ID,
                'app_id': tool.EXISTING_APP_ID}
        provider = {'id': provider_id, 'name': '公开助手模型', 'provider': 'custom', 'role': 'main'}
        key_row = {'app_id': tool.EXISTING_APP_ID, 'state': 'succeeded'}
        objects = {('task', tool.TASK_ID): task, ('task_budget', tool.TASK_ID): budget,
                   ('environment', tool.ENVIRONMENT_ID): env,
                   ('execution_limits', tool.TASK_ID): limits,
                   ('app_runtime_credential', auth['id']): auth,
                   ('provider', provider_id): provider}
        cipher = {(tool.ENVIRONMENT_ID, 'service_api_key'): b'public-cipher',
                  (provider_id, 'api_key'): b'public-cipher'}

        def run(value, task_rows=None, provider_rows=None, cipher_rows=None):
            objects[('task', tool.TASK_ID)] = value
            rows = task_rows if task_rows is not None else [value] + [{}] * 26
            providers = provider_rows if provider_rows is not None else objects
            ciphers = cipher_rows if cipher_rows is not None else cipher
            tool.ro_get = lambda root, kind, item: providers.get((kind, item))
            tool.ro_list = lambda root, kind: (rows if kind == 'task'
                                               else ([key_row] if kind == 'app_runtime_key_creation' else []))
            tool.ro_secret_cipher = lambda root, item, key: ciphers.get((item, key))
            return tool.inspect_existing(project)

        tool.SOURCE_ORIGINAL_GRAPH_SHA = tool.digest(source_original)
        try:
            facts = run(task)
            assert facts['run_count'] == 6 and facts['import_count'] == 1
            assert facts['publish_count'] == 1 and facts['diagnostics_count'] == 6
            assert facts['provider_id'] == provider_id and facts['limits_sha256']

            def bad(mutate, label, **kwargs):
                value = copy.deepcopy(task)
                mutate(value)
                rejected(lambda: run(value, **kwargs), label)

            bad(lambda t: t.update(revision=7), 'wrong revision')
            bad(lambda t: t.update(plan_source='model'), 'wrong plan source')
            bad(lambda t: t.update(status='running'), 'wrong status')
            bad(lambda t: t.update(requirements_confirmed=False), 'requirements not confirmed')
            bad(lambda t: t.update(configuration_confirmed=False), 'configuration not confirmed')
            bad(lambda t: t.update(dify_app_id=str(uuid4())), 'wrong App binding')
            bad(lambda t: t.update(environment_id=str(uuid4())), 'wrong environment binding')
            bad(lambda t: t.update(workflow_plan={'schema_version': 1, 'nodes': [], 'edges': []}),
                'source graph changed')
            bad(lambda t: t.pop('artifact'), 'missing artifact')
            bad(lambda t: t['artifact'].update(revision=7), 'wrong artifact revision')
            bad(lambda t: t['artifact'].update(sha256=''), 'missing artifact sha')
            bad(lambda t: t['artifact'].update(filename='../escape.yaml'), 'artifact path escape')
            bad(lambda t: t['runs'][2].update(app_id=str(uuid4())), 'prior run App changed')
            bad(lambda t: t['runs'][2].update(revision=7), 'prior run revision changed')
            bad(lambda t: t['runs'][2].update(status='failed'), 'prior run status changed')
            bad(lambda t: t['runs'][2].update(evaluation={'status': 'failed'}),
                'prior single-run evaluation changed')
            bad(lambda t: t['runs'][7]['result'].update(message_id=str(uuid4())),
                'saved conversation gained top-level message id')
            bad(lambda t: t['runs'][7]['result'].pop('conversation_case'),
                'saved conversation case flag removed')
            bad(lambda t: t['runs'][7]['result']['turns'][0].update(index=2),
                'saved conversation turn index changed')
            bad(lambda t: t['runs'][7]['result']['turns'][0].update(
                evaluation={'status': 'passed'}), 'saved failed turn marked passed')
            bad(lambda t: t['runs'][7]['result'].update(conversation_id=str(uuid4())),
                'saved conversation top-level session changed')
            bad(lambda t: t['runs'][7]['result'].update(answer='其它答案'),
                'saved conversation top answer changed')
            bad(lambda t: t['runs'][7]['diagnostics'][0].update(selected_turn=2),
                'saved diagnostics selected turn changed')
            bad(lambda t: t['runs'][7]['diagnostics'][0].update(source_hash='0' * 64),
                'saved diagnostics source hash changed')
            bad(lambda t: t['runs'][7]['diagnostics'][0].update(run_id=str(uuid4())),
                'saved diagnostics run id changed')
            bad(lambda t: t['runs'][7]['diagnostics'][0]['remote_id_resolution'].update(
                message_id=str(uuid4())), 'saved diagnostics resolution changed')
            bad(lambda t: t['runs'][7].update(diagnostics=[]), 'saved diagnostics removed')
            bad(lambda t: t['runs'][2]['result'].update(
                message_id=t['runs'][3]['result']['message_id']), 'duplicate prior message id')
            bad(lambda t: t['runs'][7].update(status='failed'), 'failed conversation status changed')
            bad(lambda t: t.update(runs=t['runs'][:7]), 'seven prior records')
            bad(lambda t: t.update(runs=t['runs'][:5] + t['runs'][6:]), 'five run records')
            # Task baseline, budget, policy and cipher mutations.
            rejected(lambda: run(task, task_rows=[task] + [{}] * 25), '27 Task baseline changed')
            for mutate, label in (
                    (lambda b: b.update(limit_usd='0.500'), 'budget limit changed'),
                    (lambda b: b.update(policy_revision=2), 'budget policy changed'),
                    (lambda b: b['entries'][0].update(status='pending'), 'settled entry changed'),
                    (lambda b: b['entries'].pop(), 'four budget entries')):
                value = copy.deepcopy(budget)
                mutate(value)
                objects[('task_budget', tool.TASK_ID)] = value
                rejected(lambda: run(task), label)
                objects[('task_budget', tool.TASK_ID)] = budget
            for mutate, label in (
                    (lambda l: l.update(policy_revision=2), 'policy already changed'),
                    (lambda l: l.update(max_started_runs=18), 'policy max changed'),
                    (lambda l: l.update(max_total_minutes=44), 'policy minutes changed'),
                    (lambda l: l.update(max_reported_cost_usd='0'), 'policy cost set')):
                value = copy.deepcopy(limits)
                mutate(value)
                objects[('execution_limits', tool.TASK_ID)] = value
                rejected(lambda: run(task), label)
                objects[('execution_limits', tool.TASK_ID)] = limits
            rejected(lambda: run(task, cipher_rows={(provider_id, 'api_key'): b'public-cipher'}),
                     'existing runtime key cipher missing')
            no_provider = dict(objects)
            no_provider[('provider', provider_id)] = None
            rejected(lambda: run(task, provider_rows=no_provider), 'provider missing')
            rejected(lambda: run(task, cipher_rows={(tool.ENVIRONMENT_ID, 'service_api_key'): b'cipher'}),
                     'provider key cipher missing')
            for key, value, label in (
                    ('version', '1.16.0', 'wrong Dify version'),
                    ('service_app_id', str(uuid4()), 'wrong service App'),
                    ('console_login_binding', {'base_url': env['base_url'], 'version': '1.17.1',
                                               'workspace_id': str(uuid4())}, 'wrong login workspace')):
                changed = copy.deepcopy(env)
                changed[key] = value
                objects[('environment', tool.ENVIRONMENT_ID)] = changed
                rejected(lambda: run(task), label)
                objects[('environment', tool.ENVIRONMENT_ID)] = env
            (folder / 'artifact-r8.yaml').write_bytes(b'changed-public-bytes\n')
            rejected(lambda: run(task), 'artifact bytes changed')
        finally:
            (folder / 'artifact-r8.yaml').write_bytes(body)
            tool.SOURCE_ORIGINAL_GRAPH_SHA = anchor
            tool.ro_get, tool.ro_list, tool.ro_secret_cipher = original_readers


def test_progress_persistence_is_real():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'progress.json'
        record = {'state': 'running', 'physical_http': 0, 'items': [1, 2]}
        assert _json_persist(path, record) == record
        assert json.loads(path.read_text('utf-8')) == record
        rejected(lambda: _json_persist(path, {'bad': {1, 2}}), 'set in progress',
                 types=(TypeError, ValueError))
        assert json.loads(path.read_text('utf-8')) == record, 'failed write damaged progress'


def _guard_store(tmp, counting=False):
    from app.storage import Store

    if counting:
        class CountingStore(Store):
            calls = {'set_secret': 0, 'put_with_secrets': 0, 'put_many_with_secrets': 0,
                     'put_many_with_secret_sets': 0}

            def set_secret(self, item, key, value):
                CountingStore.calls['set_secret'] += 1
                return super().set_secret(item, key, value)

            def put_with_secrets(self, kind, item, value, secrets):
                CountingStore.calls['put_with_secrets'] += 1
                return super().put_with_secrets(kind, item, value, secrets)

            def put_many_with_secrets(self, rows, item, secrets):
                CountingStore.calls['put_many_with_secrets'] += 1
                return super().put_many_with_secrets(rows, item, secrets)

            def put_many_with_secret_sets(self, rows, sets):
                CountingStore.calls['put_many_with_secret_sets'] += 1
                return super().put_many_with_secret_sets(rows, sets)
        base_cls = CountingStore
    else:
        base_cls = Store
    data = Path(tmp) / 'guard-data'
    base = base_cls(data)
    owner, env_id, workspace = str(uuid4()), str(uuid4()), str(uuid4())
    timestamp = '2026-11-28T00:00:00+00:00'
    requirements = _requirements()
    modified_requirements = {**requirements, 'output': '固定无答案文案：' + amender.NEW_NO_HIT_TEXT}
    cases = _cases(requirements)
    modified_cases = copy.deepcopy(cases)
    modified_cases[2]['expectation']['expected'] = amender.NEW_NO_HIT_TEXT
    source_plan = _synthetic_sources()[0]
    plan = copy.deepcopy(source_plan)
    plan['nodes'][_node_index(plan, 'no_hit_text')]['config']['template'] = amender.NEW_NO_HIT_TEXT
    modified_plan = copy.deepcopy(plan)
    modified_plan['nodes'][_node_index(modified_plan, 'order_reply')]['config']['template'] = '另一版'
    env = {'id': env_id, 'base_url': 'https://public-dify.invalid', 'version': '1.17.1',
           'console_workspace_id': workspace, 'service_app_id': str(uuid4()),
           'capabilities': {'console': 'verified', 'datasets': 'untested',
                            'runtime': 'registered_unverified'}}
    first_app = str(uuid4())
    first = {'id': str(uuid4()), 'kind': 'run', 'revision': 8, 'environment_id': env_id,
             'status': 'success', 'app_id': first_app, 'app_type': 'advanced-chat',
             'environment_binding': 'a' * 64, 'result': {'message_id': str(uuid4()),
                                                        'conversation_id': str(uuid4())},
             'evaluation': {'status': 'passed'}}
    task = {'id': owner, 'name': '公开守卫任务', 'app_type': 'advanced-chat',
            'environment_id': env_id, 'revision': 8, 'status': 'run_completed',
            'requirements': copy.deepcopy(requirements), 'requirements_confirmed': True,
            'configuration': {'dify_model_provider': 'public/provider', 'dify_model': 'public-model'},
            'configuration_confirmed': True, 'materials': [], 'test_cases': copy.deepcopy(cases),
            'workflow_plan': copy.deepcopy(plan), 'plan_source': 'manual', 'plan_stale': False,
            'artifact': {'revision': 8, 'sha256': 'a' * 64}, 'dify_app_id': first_app,
            'messages': [{'role': 'assistant', 'source': 'system', 'content': '旧系统消息',
                          'created_at': timestamp}],
            'versions': [{'id': 'v-old', 'revision': 7, 'label': '旧快照',
                          'created_at': timestamp}],
            'confirmations': [{'kind': 'requirements', 'revision': 7, 'created_at': timestamp}],
            'intake_history': [], 'intake_review': {'source': 'user_declared',
                                                    'created_at': timestamp},
            'runs': [first], 'planning_runs': [{'id': 'old-planning', 'status': 'succeeded'}],
            'interview_runs': [{'id': 'old-interview', 'status': 'succeeded'}],
            'interview_attempts': [{'id': 'old-attempt', 'status': 'succeeded'}],
            'active_interview_id': None, 'active_image_operation_id': None,
            'created_at': timestamp, 'updated_at': timestamp}
    budget = {'id': owner, 'policy_revision': 1, 'limit_usd': '0.600', 'created_at': timestamp,
              'excluded_history_present': False, 'scope': 'since_ledger_start',
              'policy_history': [], 'entries': [
                  {'id': 'entry-' + str(i), 'operation_id': 'op-' + str(i), 'revision': 8,
                   'kind': 'plan', 'provider_id': 'public-provider', 'model': 'public-model',
                   'pricing': {}, 'reserved_usd': '0.001', 'charged_usd': '0.001',
                   'status': 'settled', 'call_status': 'returned',
                   'cost_basis': 'reported_usage', 'usage': {'completion_tokens': 1},
                   'attempts': 0, 'policy_revision': 1} for i in range(5)]}
    limits = {'id': owner, 'policy_revision': 1, 'max_started_runs': 12,
              'max_total_minutes': 45, 'max_reported_cost_usd': None, 'updated_at': timestamp,
              'history': [{'before': {'max_started_runs': None, 'max_total_minutes': None,
                                      'max_reported_cost_usd': None},
                           'after': {'max_started_runs': 12, 'max_total_minutes': 45,
                                     'max_reported_cost_usd': None},
                           'note': '公开已有策略', 'created_at': timestamp, 'source': 'user'}]}
    base.put('task', owner, task)
    base.put('task_budget', owner, budget)
    base.put('execution_limits', owner, limits)
    initial_task = base.get('task', owner)
    initial_budget = base.get('task_budget', owner)
    initial_limits = base.get('execution_limits', owner)
    contract = {'original': {'plan': plan, 'requirements': requirements, 'cases': cases},
                'modified': {'plan': modified_plan, 'requirements': modified_requirements,
                             'cases': modified_cases}}

    class PublicBoundary:
        pass

    boundary = PublicBoundary()
    boundary.owner = owner
    boundary.apps = {first_app}
    boundary.current = None
    old = tool.capture(data)
    Guarded = guarded(base_cls, env, contract, boundary, old, initial_task, initial_budget,
                      initial_limits=initial_limits, source_plan_sha=tool.digest(source_plan))
    return {'Guarded': Guarded, 'data': data, 'owner': owner, 'env': env,
            'boundary': boundary, 'old': old, 'initial_task': initial_task,
            'initial_budget': initial_budget, 'initial_limits': initial_limits,
            'contract': contract, 'source_plan': source_plan, 'base_cls': base_cls}


def _task_copy(initial, **changes):
    value = copy.deepcopy(initial)
    value.update(changes)
    return value


def test_storage_guard_integrity():
    with tempfile.TemporaryDirectory() as tmp:
        state = _guard_store(tmp)
        Guarded = state['Guarded']
        owner = state['owner']
        timestamp = '2026-11-28T00:00:00+00:00'
        g = Guarded(state['data'])
        initial = state['initial_task']
        ok = _task_copy(initial)
        ok['status'] = 'ready'
        ok['messages'].append({'role': 'assistant', 'source': 'system', 'content': '正常新后缀',
                               'created_at': timestamp})
        ok['confirmations'].append({'kind': 'configuration', 'revision': initial['revision'],
                                    'created_at': timestamp})
        ok['versions'].append({'id': 'v-new', 'revision': initial['revision'],
                               'label': '正常新快照', 'created_at': timestamp})
        g.put('task', owner, ok)
        allowed = _task_copy(initial)
        allowed['requirements'] = state['contract']['modified']['requirements']
        allowed['test_cases'] = state['contract']['modified']['cases']
        allowed['workflow_plan'] = state['contract']['modified']['plan']
        g.put('task', owner, allowed)

        def bad_task(mutate, label):
            value = copy.deepcopy(initial)
            mutate(value)
            rejected(lambda: g.put('task', owner, value), label)

        bad_task(lambda v: v['confirmations'][0].update(revision=6), 'old confirmation revision')
        bad_task(lambda v: v['planning_runs'].append({'id': 'new-model', 'status': 'succeeded'}),
                 'new planning run')
        bad_task(lambda v: v.update(workflow_plan=None), 'erased workflow plan')
        bad_task(lambda v: v.update(id='other-task'), 'task id')
        bad_task(lambda v: v.update(name='改名任务'), 'task name')
        bad_task(lambda v: v.update(dify_app_id='not-an-app'), 'wrong task app')
        bad_task(lambda v: v.update(configuration={'dify_model_provider': 'other/provider',
                                                   'dify_model': 'other-model'}),
                 'configuration change')
        bad_task(lambda v: v.update(test_cases=[{'id': 'case1', 'expected': 'other'}]),
                 'unreviewed cases')
        bad_task(lambda v: v['runs'][0].update(result={'tampered': True}), 'existing run change')
        bad_task(lambda v: v['runs'][0].update(diagnostics=[{'run_id': 'x'}]),
                 'diagnostics inside the frozen run prefix')
        rejected(lambda: g.put('task', 'other-task', copy.deepcopy(initial)), 'other task')
        rejected(lambda: g.delete('task', owner), 'task delete')

        def bad_budget(mutate, label):
            value = copy.deepcopy(state['initial_budget'])
            mutate(value)
            rejected(lambda: g.put('task_budget', owner, value), label)

        bad_budget(lambda v: v.update(limit_usd='0.700'), 'budget metadata')
        bad_budget(lambda v: v.update(policy_revision=True), 'budget bool revision')
        bad_budget(lambda v: v['entries'][0].update(charged_usd='0.002'), 'budget entry value')
        bad_budget(lambda v: v['entries'].append(copy.deepcopy(v['entries'][0])),
                   'new budget entry')
        rejected(lambda: g.put('task_budget', 'other-budget',
                               copy.deepcopy(state['initial_budget'])), 'other budget')
        g.put('task_budget', owner, copy.deepcopy(state['initial_budget']))
        changed = copy.deepcopy(state['initial_limits'])
        changed['max_started_runs'] = 13
        rejected(lambda: g.put('execution_limits', owner, changed), 'existing policy changed')
        reset = copy.deepcopy(state['initial_limits'])
        reset['max_started_runs'] = None
        rejected(lambda: g.put('execution_limits', owner, reset), 'existing policy reset')
        g.put('execution_limits', owner, copy.deepcopy(state['initial_limits']))

        policy2 = copy.deepcopy(state['initial_limits'])
        policy2['policy_revision'] = 2
        policy2['max_started_runs'] = 18
        policy2['updated_at'] = timestamp
        policy2['history'] = policy2['history'] + [{
            'before': {'max_started_runs': 12, 'max_total_minutes': 45,
                       'max_reported_cost_usd': None},
            'after': {'max_started_runs': 18, 'max_total_minutes': 45,
                      'max_reported_cost_usd': None},
            'note': '公开提高启动上限', 'created_at': timestamp, 'source': 'user'}]
        g.put('execution_limits', owner, policy2)
        rejected(lambda: g.put('execution_limits', owner,
                               copy.deepcopy(state['initial_limits'])),
                 'accepted policy rollback')
        truncated = copy.deepcopy(policy2)
        truncated['history'] = truncated['history'][:-1]
        rejected(lambda: g.put('execution_limits', owner, truncated), 'policy history removed')
        assert verify(g, state['env'], state['boundary'], state['old'],
                      state['initial_task'], state['initial_budget'],
                      initial_limits=state['initial_limits'])['policy_updated'] is True
        from app.storage import Store
        Store(state['data']).put('execution_limits', owner,
                                 copy.deepcopy(state['initial_limits']))
        rejected(lambda: verify(g, state['env'], state['boundary'], state['old'],
                                state['initial_task'], state['initial_budget'],
                                initial_limits=state['initial_limits']),
                 'verify accepted policy rollback')


def test_old_runtime_archive_write_is_refused_before_store():
    with tempfile.TemporaryDirectory() as tmp:
        state = _guard_store(tmp, counting=True)
        Guarded = state['Guarded']
        g = Guarded(state['data'])
        old_archive = state['env']['id'] + ':app-runtime:' + tool.EXISTING_APP_ID
        rejected(lambda: g.set_secret(old_archive, 'service_api_key', 'public-new-value'),
                 'old App runtime archive write')
        rejected(lambda: g.put_with_secrets('app_runtime_credential', old_archive,
                                            {'id': old_archive}, {'service_api_key': 'x'}),
                 'old App archive object secret write')
        assert all(value == 0 for value in state['base_cls'].calls.values()), state['base_cls'].calls


def test_source_graph_is_only_allowed_for_the_initial_transition():
    with tempfile.TemporaryDirectory() as tmp:
        state = _guard_store(tmp)
        Guarded = state['Guarded']
        owner = state['owner']
        source_plan = state['source_plan']
        g = Guarded(state['data'])
        initial = state['initial_task']
        source_task = _task_copy(initial, workflow_plan=copy.deepcopy(source_plan))
        g.put('task', owner, source_task)
        target_task = _task_copy(initial, workflow_plan=copy.deepcopy(state['contract']['original']['plan']))
        target_task['runs'] = copy.deepcopy(initial['runs'])
        target_task['versions'] = copy.deepcopy(initial['versions']) + [
            {'id': 'v-target', 'revision': initial['revision'], 'created_at': '2026-11-28T00:00:00+00:00'}]
        g.put('task', owner, target_task)
        reverted = _task_copy(target_task, workflow_plan=copy.deepcopy(source_plan))
        rejected(lambda: g.put('task', owner, reverted), 'source graph after the transition')
    with tempfile.TemporaryDirectory() as tmp:
        state = _guard_store(tmp)
        from app.storage import Store
        base = Store(state['data'])
        initial = base.get('task', state['owner'])
        contract = state['contract']
        Guarded = guarded(Store, state['env'], contract, state['boundary'], state['old'],
                          initial, state['initial_budget'],
                          initial_limits=state['initial_limits'], source_plan_sha=None)
        g = Guarded(state['data'])
        source_task = _task_copy(initial, workflow_plan=copy.deepcopy(state['source_plan']))
        rejected(lambda: g.put('task', state['owner'], source_task),
                 'source graph without an explicit bound source SHA')


def test_diagnostic_scope_helper():
    provider, owner = str(uuid4()), str(uuid4())
    task = {'id': owner, 'configuration': {'assistant_provider_id': provider}}

    class Base:
        def secret(self, item, key):
            return 'public-value'

    class Parent(Base):
        def secret(self, item, key):
            if item == provider and key == 'api_key':
                raise RuntimeError('old refusal')
            return super().secret(item, key)

    class Owner:
        pass

    boundary = Owner()
    boundary.owner = owner
    Plain = extend_guard(Parent, Base, boundary, task, None)
    rejected(lambda: Plain().secret(provider, 'api_key'), 'scope-less provider key read')
    ok = {'provider_id': provider, 'purpose': tool.DIAGNOSTIC_PURPOSE, 'memory_only': True,
          'model_calls': 0, 'max_reads': tool.DIAGNOSTIC_MAX_READS}
    Enabled = extend_guard(Parent, Base, boundary, task, ok)
    rejected(lambda: Enabled().secret(provider, 'api_key'),
             'provider key read outside a diagnostic context')
    assert Enabled().secret('other-item', 'api_key') == 'public-value'
    for bad, label in (({**ok, 'max_reads': 15}, 'scope over ceiling'),
                       ({**ok, 'max_reads': True}, 'scope bool reads'),
                       ({**ok, 'model_calls': 1}, 'scope model call'),
                       ({**ok, 'purpose': 'other'}, 'scope purpose'),
                       ({**ok, 'memory_only': 1}, 'scope not memory only'),
                       ({**ok, 'provider_id': str(uuid4())}, 'scope wrong provider')):
        rejected(lambda bad=bad: extend_guard(Parent, Base, boundary, task, bad), label)
    rejected(lambda: extend_guard(Parent, Base, boundary, task,
                                  {k: v for k, v in ok.items() if k != 'max_reads'}),
             'scope missing field')


def _gate_state():
    owner = str(uuid4())
    env = {'id': str(uuid4()), 'base_url': 'https://public-dify.invalid', 'version': '1.17.1',
           'console_workspace_id': str(uuid4()), 'service_app_id': tool.EXISTING_APP_ID}
    cases = _cases(_requirements())
    fixture = {'task_name': '公开合成', 'cases': cases,
               'changed_no_hit_reply': amender.NEW_NO_HIT_TEXT,
               'inputs': {'no_hit_reply': amender.OLD_NO_HIT_TEXT}, 'topic_answers': {}}
    graph = {'nodes': [{'id': 'n1', 'data': {'type': 'start', 'title': '开始'}}], 'edges': []}
    core_value = {'nodes': [{'id': 'n1', 'data': {'type': 'start', 'title': '开始'},
                             'type': None, 'parentId': None, 'extent': None}],
                  'edges': [], 'features': {}, 'environment_variables': [],
                  'conversation_variables': [], 'rag_pipeline_variables': []}
    contract = {'owner_task_id': owner,
                'original': {'core': core_value, 'native': {'workflow': {'graph': graph}}},
                'modified': {'core': core_value, 'native': {'workflow': {'graph': graph}}}}
    return owner, env, fixture, contract


def _gate(env, fixture, contract):
    folder = Path(tempfile.mkdtemp(prefix='public-gate397-'))
    progress = folder / 'progress.json'
    b = Boundary(env, fixture, contract, {'dispatches': []}, [tool.EXISTING_APP_ID])
    b.owner = contract['owner_task_id']
    b.save = lambda: _json_persist(progress, b.record)
    return b


def _expect_no_send(b, request, label):
    calls = []

    async def send(req):
        calls.append(req)
        raise AssertionError('physical send called')

    try:
        asyncio.run(b.dispatch(send, request))
    except RuntimeError:
        pass
    else:
        raise AssertionError(label + ' was accepted')
    assert not calls, label + ' reached the physical send'
    assert b.halted


def test_boundary_rejections():
    owner, env, fixture, contract = _gate_state()
    app, last = str(uuid4()), str(uuid4())

    def fresh():
        return _gate(env, fixture, contract)

    def state(phase='original_cases', case=1, count=1, current=None, version='original',
              key='app-PUBLIC-397', published=True):
        b = fresh()
        b.version = version
        b.phase = phase
        b.case_index = case
        b.current = current or app
        b.apps[b.current] = {'version': 'original' if version == 'original' else 'modified',
                             'published': 'pid' if published else None,
                             'unpublished': not published, 'publish_started': False,
                             'key_started': False, 'key': key, 'service_count': count,
                             'last_cid': last}
        return b

    def chat(query='公开问题2', cid=None, key='app-PUBLIC-397'):
        body = {'inputs': {}, 'query': query, 'response_mode': 'blocking',
                'user': 'flowcraft-local'}
        if cid is not None:
            body['conversation_id'] = cid
        return httpx.Request('POST', env['base_url'] + '/v1/chat-messages', json=body,
                             headers={'authorization': 'Bearer ' + key})

    b = fresh()
    b.started = time.monotonic() - 3601
    _expect_no_send(b, httpx.Request('GET', env['base_url'] + '/console/api/apps?page=1&limit=1'),
                    'expired boundary')
    b = fresh()
    b.phase = 'original_cases'
    _expect_no_send(b, httpx.Request('POST', env['base_url'] + '/console/api/login',
                                     json={'email': 'public@example.invalid',
                                           'password': 'cHVibGlj', 'remember_me': False}),
                    'login outside reconnect')
    b = fresh()
    _expect_no_send(b, httpx.Request('POST', 'https://api.deepseek.com/v1/chat/completions',
                                     json={'model': 'deepseek-flash'}), 'model URL')
    _expect_no_send(fresh(), httpx.Request(
        'GET', env['base_url'] + '/console/api/apps/' + tool.EXISTING_APP_ID + '/messages/' + str(uuid4())),
        'old App reused for a diagnostic read')
    _expect_no_send(fresh(), httpx.Request(
        'GET', env['base_url'] + '/console/api/apps/' + tool.EXISTING_APP_ID + '/workflow-runs/' + str(uuid4())),
        'old App native run read')
    _expect_no_send(state(phase='original_import'), httpx.Request(
        'POST', env['base_url'] + '/console/api/apps/imports',
        json={'mode': 'yaml-content', 'yaml_content': 'public', 'name': '公开合成'}),
        'import outside its phase')
    _expect_no_send(state(case=5, count=6), chat('DEMO-001', cid=str(uuid4())),
                    'cross-session followup')
    _expect_no_send(state(case=0, count=1), chat('公开问题1'), 'duplicate Service')
    _expect_no_send(state(case=0, count=0), chat('公开问题1', key='app-WRONG'), 'wrong runtime key')
    b = state(case=5, count=6)
    b.apps[app]['last_cid'] = last
    admitted = b.admit(chat('DEMO-001', cid=last))
    assert admitted['kind'] == 'run' and admitted['second_turn'] is True
    b = state(phase='original_publish')
    row = b.apps[app]
    row.update(published=None, unpublished=False, publish_started=False)
    rejected(lambda: b.observed({'method': 'POST', 'path': '/console/api/apps/imports',
                                 'kind': 'import', 'version': 'original', 'status': None},
                                _response({'status': 'completed',
                                           'app_id': tool.EXISTING_APP_ID})),
             'import returned the old App')
    b = state(phase='original_publish')
    rejected(lambda: b.observed({'method': 'POST', 'path': '/console/api/apps/imports',
                                 'kind': 'import', 'version': 'original', 'status': None},
                                _response({'status': 'completed', 'app_id': b.current})),
             'import collided with an existing new App')
    b = state(phase='original_publish')
    calls = []

    async def wrong_send(req):
        calls.append(req)
        return _response({'id': str(uuid4()),
                          'graph': {'nodes': [{'id': 'n1',
                                               'data': {'type': 'start', 'title': '错图'}}],
                                    'edges': []}})

    try:
        asyncio.run(b.dispatch(wrong_send, httpx.Request(
            'GET', env['base_url'] + '/console/api/apps/' + app + '/workflows/publish')))
    except RuntimeError as exc:
        assert 'Remote draft/published graph differs' in str(exc), str(exc)
    else:
        raise AssertionError('wrong publish graph was accepted')
    assert len(calls) == 1 and b.halted


def _write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, 'utf-8')


def _package_gate(project):
    project = Path(project)
    batch = tool.BATCH
    src = project / 'tools' / batch
    for name in tool.SOURCE_FILES:
        _write(src / name, 'public ' + name + '\n')
    subprocess.run(['git', 'init'], cwd=project, capture_output=True, check=True)
    subprocess.run(['git', 'add', '.'], cwd=project, capture_output=True, check=True)
    subprocess.run(['git', '-c', 'user.email=public@example.invalid', '-c', 'user.name=public',
                    'commit', '-m', 'public'], cwd=project, capture_output=True, check=True)
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=project, capture_output=True,
                            check=True).stdout.decode().strip()
    sources = tool.verify_source(project, commit)
    root = project / 'work' / batch
    root.mkdir(parents=True)
    for name in tool.SOURCE_FILES:
        _write(root / name, (src / name).read_text('utf-8'))
    _write(project / tool.ROOT_PLAN, json.dumps({
        'isolated_paths': {label: rel for label, rel in tool.ROOT_PATHS.items() if label != 'data'}}))
    from app.storage import Store
    for label, rel in tool.ROOT_PATHS.items():
        folder = project / rel
        folder.mkdir(parents=True, exist_ok=True)
        store = Store(folder)
        store.put('task', 'task-' + label, {'id': 'task-' + label, 'label': label})
        store.put_with_secrets('environment', 'env-' + label, {'id': 'env-' + label, 'label': label},
                               {'console_token': 'TOKEN-' + label})
        _write(folder / 'asset.txt', 'asset-' + label)
        _write(folder / 'nested/server.pid', 'nested-' + label)
    roots = tool.capture_roots(project)
    old_files = {}
    for index in range(tool.OLD_892_COUNT):
        rel = 'sealed892/' + str(index).zfill(3) + '.txt'
        _write(project / rel, str(index))
        old_files[rel] = tool.sha(project / rel)
    _write(project / tool.OLD_892_PATH, json.dumps(old_files, ensure_ascii=False))
    members = {'protected-892.json': tool.sha(project / tool.OLD_892_PATH)}
    for index in range(tool.SEAL_MEMBER_COUNT - 1):
        rel = 'member-' + str(index) + '.txt'
        _write(project / 'work/isolated-modification385' / rel, 'seal-' + str(index))
        members[rel] = tool.sha(project / 'work/isolated-modification385' / rel)
    _write(project / tool.SEAL_385_PATH, json.dumps(members, ensure_ascii=False))
    seal385_sha = tool.sha(project / tool.SEAL_385_PATH)
    seal391 = {}
    for index in range(tool.SEAL_391_MEMBER_COUNT):
        rel = 'work/reviewed-run391/member-' + str(index) + '.txt'
        _write(project / rel, 'seal391-' + str(index))
        seal391[rel] = tool.sha(project / rel)
    _write(project / tool.SEAL_391_PATH, json.dumps(seal391, ensure_ascii=False))
    seal391_sha = tool.sha(project / tool.SEAL_391_PATH)
    seal395 = {}
    for index in range(tool.SEAL_395_MEMBER_COUNT):
        rel = 'work/reviewed-run395/member-' + str(index) + '.txt'
        _write(project / rel, 'seal395-' + str(index))
        seal395[rel] = tool.sha(project / rel)
    _write(project / tool.SEAL_395_PATH, json.dumps(seal395, ensure_ascii=False))
    seal395_sha = tool.sha(project / tool.SEAL_395_PATH)
    tool.SEAL_385_INDEX_SHA = seal385_sha
    tool.SEAL_391_INDEX_SHA = seal391_sha
    tool.SEAL_395_INDEX_SHA = seal395_sha
    protected = tool.verify_sealed(project)
    provider_id = str(uuid4())
    config = {'dify_model_provider': 'public/provider', 'dify_model': 'public-model',
              'temperature': tool.MODEL_TEMPERATURE, 'max_tokens': tool.MODEL_MAX_TOKENS,
              'model_parameters': {'thinking': tool.MODEL_THINKING},
              'assistant_provider_id': provider_id}
    compile_task = {'id': tool.TASK_ID, 'name': '公开397包任务', 'app_type': 'advanced-chat',
                    'configuration': config, 'messages': []}
    compile_meta = {'task_id': tool.TASK_ID, 'task_name': '公开397包任务',
                    'app_type': 'advanced-chat', 'configuration': config, 'messages': []}
    requirements = _requirements()
    cases = _cases(requirements)
    built = _target_contract(BACKEND, compile_task, requirements, cases)
    fixture, contract = built['fixture'], built['contract']
    source_original, source_modified = built['source_original'], built['source_modified']
    target_original, target_modified = built['target_original'], built['target_modified']
    tool.SOURCE_ORIGINAL_GRAPH_SHA = tool.digest(source_original)
    tool.SOURCE_MODIFIED_GRAPH_SHA = tool.digest(source_modified)
    tool.TARGET_ORIGINAL_GRAPH_SHA = tool.digest(target_original)
    tool.TARGET_MODIFIED_GRAPH_SHA = tool.digest(target_modified)
    reviewed = {'source_original_plan': source_original, 'source_modified_plan': source_modified,
                'original_plan': target_original, 'modified_plan': target_modified,
                'cases': cases,
                'trace_expectations': contract['original']['trace_expectations'],
                'fixture': fixture, 'contract': contract,
                'source_original_plan_sha256': tool.digest(source_original),
                'source_modified_plan_sha256': tool.digest(source_modified),
                'target_original_plan_sha256': tool.digest(target_original),
                'target_modified_plan_sha256': tool.digest(target_modified),
                'source': tool.SOURCE_LABEL}
    tool.atomic_json(root / 'reviewed.json', reviewed)
    tool.atomic_json(root / 'protected.json', protected)
    scope = {'provider_id': provider_id, 'purpose': tool.DIAGNOSTIC_PURPOSE,
             'memory_only': True, 'model_calls': 0, 'max_reads': tool.DIAGNOSTIC_MAX_READS}
    existing = {'app_id': tool.EXISTING_APP_ID, 'run_count': 6, 'import_count': 1,
                'publish_count': 1, 'diagnostics_count': 6,
                'run_ids_sha256': 'd' * 64, 'run_source_sha256': 'e' * 64,
                'diagnostics_sha256': 'f' * 64, 'provider_id': provider_id,
                'provider_sha256': 'a' * 64, 'key_cipher_sha256': 'b' * 64,
                'execution_limits_sha256': 'c' * 64, 'known_apps_contains': True}
    plan = {'schema_version': 1, 'batch_id': batch, 'source_commit': commit,
            'source_files': sources['files'], 'pins': tool.PINS, 'task_id': tool.TASK_ID,
            'task_revision': 8, 'environment_id': tool.ENVIRONMENT_ID,
            'workspace_id': tool.WORKSPACE_ID, 'existing_source': existing,
            'diagnostic_scope': scope, 'diagnostic_provider_sha256': 'a' * 64,
            'diagnostic_key_cipher_sha256': 'b' * 64,
            'source_original_plan_sha256': tool.digest(source_original),
            'source_modified_plan_sha256': tool.digest(source_modified),
            'target_original_plan_sha256': tool.digest(target_original),
            'target_modified_plan_sha256': tool.digest(target_modified),
            'original_plan_sha256': tool.digest(target_original),
            'modified_plan_sha256': tool.digest(target_modified),
            'original_graph_sha256': tool.digest(target_original),
            'modified_graph_sha256': tool.digest(target_modified),
            'original_native_sha256': tool.digest(contract['original']['native']),
            'original_core_sha256': tool.digest(contract['original']['core']),
            'modified_native_sha256': tool.digest(contract['modified']['native']),
            'modified_core_sha256': tool.digest(contract['modified']['core']),
            'fixture_sha256': tool.digest(fixture), 'contract_sha256': tool.digest(contract),
            'topic_answers_sha256': tool.digest(contract['topic_answers']),
            'original_requirements_sha256': tool.digest(contract['original']['requirements']),
            'original_cases_sha256': tool.digest(contract['original']['cases']),
            'trace_expectations_sha256': tool.digest(contract['original']['trace_expectations']),
            'compile': copy.deepcopy(compile_meta), 'limits': tool.LIMITS,
            'current_upper': tool.CURRENT_UPPER, 'proposed_upper': tool.PROPOSED_UPPER,
            'model_estimate_book_upper_usd': tool.MODEL_BOOK,
            'estimated_new_dify_usd': tool.DIFY_ESTIMATE, 'dify_is_billing_limit': False,
            'host_cost_known': False, 'wall_seconds': tool.WALL_SECONDS,
            'old_reservations_preserved': True, 'new_model_calls': 0, 'new_tasks': 0,
            'new_libraries': 0, 'execution_policy': tool.EXECUTION_POLICY,
            'failure_policy': tool.FAILURE_POLICY, 'failure_exception': tool.FAILURE_POLICY,
            'approval_phrase': tool.APPROVAL_PHRASE, 'old_refs': list(tool.OLD_REFS),
            'protected': protected, 'protected_sha256': tool.digest(protected),
            'root_paths': dict(tool.ROOT_PATHS), 'roots': roots,
            'roots_sha256': tool.digest({'paths': tool.ROOT_PATHS, 'roots': roots}),
            'runtime': {'build': tool.RUNTIME_BUILD, 'version': tool.RUNTIME_VERSION,
                        'file_count': tool.RUNTIME_FILE_COUNT,
                        'backend_path': str(tool.RUNTIME_BACKEND), 'manifest_sha256': 'd' * 64},
            'fixture': fixture, 'contract': contract}
    plan['reviewed_files'] = {'reviewed.json': tool.sha(root / 'reviewed.json'),
                              'protected.json': tool.sha(root / 'protected.json')}
    tool.atomic_json(root / 'plan.json', plan)
    manifest = {'schema_version': 1, 'batch_id': batch,
                'plan_sha256': tool.sha(root / 'plan.json'),
                'files': {name: tool.sha(root / name) for name in tool.PACKAGE_FILES}}
    tool.atomic_json(root / 'manifest.json', manifest)
    auth = {'schema_version': 1, 'batch_id': batch, 'authorization_source': 'direct_user_reply',
            'scope': batch, 'question_ref': 'call_' + uuid4().hex + '/q0',
            'literal': tool.APPROVAL_PHRASE, 'plan_sha256': tool.sha(root / 'plan.json'),
            'manifest_sha256': tool.sha(root / 'manifest.json'), 'limits': tool.LIMITS,
            'failure_policy': tool.FAILURE_POLICY, 'execution_policy': tool.EXECUTION_POLICY,
            'wall_seconds': tool.WALL_SECONDS, 'dify_estimate': tool.DIFY_ESTIMATE,
            'dify_is_billing_limit': False, 'host_cost_known': False,
            'current_upper': tool.CURRENT_UPPER, 'proposed_upper': tool.PROPOSED_UPPER,
            'old_reservations_preserved': True, 'new_model_calls': 0, 'new_tasks': 0,
            'new_libraries': 0, 'only_new_login': True,
            'failure_exception': tool.FAILURE_POLICY, 'single_use': True, 'retry': False,
            'diagnostic_scope': scope, 'diagnostic_provider_sha256': 'a' * 64,
            'diagnostic_key_cipher_sha256': 'b' * 64, 'created_at': tool.now()}
    tool.atomic_json(root / 'approval.json', auth)
    return {'project': project, 'root': root, 'plan': plan, 'manifest': manifest,
            'auth': auth, 'protected': protected, 'reviewed': reviewed,
            'fixture': fixture, 'contract': contract, 'commit': commit}


def _refresh_manifest(root, manifest):
    fresh = copy.deepcopy(manifest)
    fresh['plan_sha256'] = tool.sha(Path(root) / 'plan.json')
    fresh['files'] = {name: tool.sha(Path(root) / name) for name in tool.PACKAGE_FILES}
    tool.atomic_json(Path(root) / 'manifest.json', fresh)
    return fresh


def test_package_and_approval_gates():
    original = (tool.SOURCE_ORIGINAL_GRAPH_SHA, tool.SOURCE_MODIFIED_GRAPH_SHA,
                tool.TARGET_ORIGINAL_GRAPH_SHA, tool.TARGET_MODIFIED_GRAPH_SHA,
                tool.SEAL_385_INDEX_SHA, tool.SEAL_391_INDEX_SHA, tool.SEAL_395_INDEX_SHA)
    with tempfile.TemporaryDirectory() as tmp:
        package = _package_gate(tmp)
        root = package['root']
        plan = package['plan']
        manifest = package['manifest']
        auth = package['auth']
        try:
            tool.validate_package(package['project'], root, backend=BACKEND)
            tool.validate_approval(root, auth, plan, tool.sha(root / 'plan.json'),
                                   tool.sha(root / 'manifest.json'))
            tool.preflight_run(package['project'], root, backend=BACKEND)
            bad = {k: v for k, v in auth.items()
                   if k not in {'diagnostic_scope', 'diagnostic_provider_sha256',
                                'diagnostic_key_cipher_sha256'}}
            tool.atomic_json(root / 'approval.json', bad)
            rejected(lambda: tool.preflight_run(package['project'], root, backend=BACKEND),
                     'missing diagnostic approval')
            tool.atomic_json(root / 'approval.json', auth)
            for mutate, label in (
                    (lambda a: a.update(question_ref=tool.OLD_REFS[4]), 'old 391 call ref'),
                    (lambda a: a.update(question_ref=tool.OLD_REFS[5]), 'old 395 call ref'),
                    (lambda a: a.update(literal='允许将391未派发资源复用'), 'old literal'),
                    (lambda a: a.update(scope='reviewed-order397-old'), 'old scope'),
                    (lambda a: a.update(authorization_source='stored'), 'wrong authorization source'),
                    (lambda a: a.update(limits={**tool.LIMITS, 'login': True}), 'bool limit'),
                    (lambda a: a.update(diagnostic_scope={**auth['diagnostic_scope'],
                                                          'max_reads': 13}), 'wrong diagnostic scope'),
                    (lambda a: a.update(diagnostic_scope=None), 'missing diagnostic scope'),
                    (lambda a: a.update(diagnostic_provider_sha256='f' * 64),
                     'wrong diagnostic provider'),
                    (lambda a: a.update(single_use=1), 'non-bool single use')):
                value = copy.deepcopy(auth)
                mutate(value)
                rejected(lambda value=value: tool.validate_approval(
                    root, value, plan, tool.sha(root / 'plan.json'),
                    tool.sha(root / 'manifest.json')), label)

            def restore():
                tool.atomic_json(root / 'reviewed.json', package['reviewed'])
                tool.atomic_json(root / 'protected.json', package['protected'])
                tool.atomic_json(root / 'plan.json', package['plan'])
                tool.atomic_json(root / 'manifest.json', package['manifest'])
                tool.atomic_json(root / 'approval.json', package['auth'])

            def tampered_plan(mutate, label):
                value = copy.deepcopy(plan)
                mutate(value)
                tool.atomic_json(root / 'plan.json', value)
                _refresh_manifest(root, manifest)
                rejected(lambda: tool.validate_package(package['project'], root, backend=BACKEND),
                         label)
                restore()

            tampered_plan(lambda p: p.update(source_original_plan_sha256='e' * 64),
                          'source graph anchor changed')
            tampered_plan(lambda p: p.update(target_modified_plan_sha256='e' * 64),
                          'target graph anchor changed')
            tampered_plan(lambda p: p['diagnostic_scope'].update(max_reads=15),
                          'plan wrong diagnostic scope')
            tampered_plan(lambda p: p['existing_source'].update(app_id=str(uuid4())),
                          'plan wrong existing App')
            tampered_plan(lambda p: p['existing_source'].update(run_count=5),
                          'plan wrong existing run count')
            tampered_plan(lambda p: p['runtime'].update(build='0.999.0'), 'plan wrong runtime')
            tampered_plan(lambda p: p['root_paths'].update({'391': tool.ROOT_PATHS['394']}),
                          'same-count root replacement')
            tampered_plan(lambda p: p['limits'].update(login=2), 'plan wrong limits')
            bad_reviewed = copy.deepcopy(package['reviewed'])
            bad_reviewed['original_plan'] = {'schema_version': 1, 'nodes': [], 'edges': []}
            tool.atomic_json(root / 'reviewed.json', bad_reviewed)
            _refresh_manifest(root, manifest)
            rejected(lambda: tool.validate_package(package['project'], root, backend=BACKEND),
                     'reviewed plan digest changed')
            restore()
            bad_manifest = copy.deepcopy(manifest)
            bad_manifest['files']['extra.py'] = 'f' * 64
            tool.atomic_json(root / 'manifest.json', bad_manifest)
            rejected(lambda: tool.validate_package(package['project'], root, backend=BACKEND),
                     'extra manifest member')
            tool.atomic_json(root / 'manifest.json', manifest)
            _write(root / 'extra.py', 'extra')
            rejected(lambda: tool.validate_package(package['project'], root, backend=BACKEND),
                     'extra package file')
            (root / 'extra.py').unlink()
            source_name = root / 'checks.py'
            original_source = source_name.read_bytes()
            source_name.write_bytes(original_source + b'\n# public hand edit\n')
            rejected(lambda: tool.validate_package(package['project'], root, backend=BACKEND),
                     'package source drift')
            source_name.write_bytes(original_source)
            tool.atomic_json(root / 'attempt.json', {'state': 'admitted'})
            rejected(lambda: tool.preflight_run(package['project'], root, backend=BACKEND),
                     'consumed batch marker')
            (root / 'attempt.json').unlink()
            (root / 'live-output').mkdir()
            rejected(lambda: tool.preflight_run(package['project'], root, backend=BACKEND),
                     'existing live output')
            (root / 'live-output').rmdir()
            replaced = copy.deepcopy(package['protected'])
            key = next(iter(replaced['files']))
            replaced['files'][key] = 'f' * 64
            changed = copy.deepcopy(plan)
            changed['protected'] = replaced
            changed['protected_sha256'] = tool.digest(replaced)
            rejected(lambda: tool.verify_roots_protected(package['project'], changed),
                     '944 same-count content replacement')
            escaped = copy.deepcopy(package['protected'])
            victim = next(iter(escaped['files']))
            escaped['files']['../escape'] = escaped['files'].pop(victim)
            tool.atomic_json(root / 'protected.json', escaped)
            changed = copy.deepcopy(plan)
            changed['protected'] = escaped
            changed['protected_sha256'] = tool.digest(escaped)
            changed['reviewed_files'] = dict(plan['reviewed_files'])
            changed['reviewed_files']['protected.json'] = tool.sha(root / 'protected.json')
            tool.atomic_json(root / 'plan.json', changed)
            _refresh_manifest(root, manifest)
            rejected(lambda: tool.validate_package(package['project'], root, backend=BACKEND),
                     'out-of-bounds sealed link')
            restore()
            rejected(lambda: tool.safe_path(package['project'], '../outside'), 'path escape')
        finally:
            (tool.SOURCE_ORIGINAL_GRAPH_SHA, tool.SOURCE_MODIFIED_GRAPH_SHA,
             tool.TARGET_ORIGINAL_GRAPH_SHA, tool.TARGET_MODIFIED_GRAPH_SHA,
             tool.SEAL_385_INDEX_SHA, tool.SEAL_391_INDEX_SHA,
             tool.SEAL_395_INDEX_SHA) = original


def test_fixed_source_reuse():
    result = tool.verify_fixed_reuse(ROOT)
    assert result['matched'] is True
    assert set(result) == set(tool.PINS) | {'matched', '393-helper', '396-amender'}
    assert result['393-helper']['sha256'] and result['396-amender']['sha256']
    boundary_file = 'tools/' + tool.BATCH + '/boundary.py'
    helper_file = 'tools/' + tool.BATCH + '/' + tool.HELPER
    amender_file = 'tools/' + tool.BATCH + '/' + tool.AMENDER
    cases = (
        (boundary_file, (ROOT / boundary_file).read_bytes() + b'\n# public hand edit\n',
         'hand-edited boundary'),
        (helper_file, (ROOT / helper_file).read_bytes().replace(b'MAX_READS_CEILING = 14',
                                                                 b'MAX_READS_CEILING = 15'),
         'hand-edited helper'),
        (amender_file, (ROOT / amender_file).read_bytes().replace(b'CLASSIFY_ID = "classify"',
                                                                   b'CLASSIFY_ID = "classify2"'),
         'hand-edited amender'))
    for rel, raw, label in cases:
        rejected(lambda rel=rel, raw=raw: tool.verify_fixed_reuse(ROOT, files={rel: raw}), label)


def test_cli_refusal():
    with tempfile.TemporaryDirectory() as tmp:
        missing = Path(tmp) / 'missing-project'
        result = subprocess.run([sys.executable, tool.__file__, '--project', str(missing), 'run'],
                                capture_output=True, text=True, timeout=60)
        out = result.stdout + result.stderr
        assert result.returncode != 0 and 'stopped:' in out and 'Traceback' not in out
        assert not missing.exists()


def main():
    test_progress_persistence_is_real()
    print('ok progress_persistence_is_real')
    test_trusted_amender_changes_only_the_instruction()
    print('ok trusted_amender_changes_only_the_instruction')
    test_inspect_existing_real_multiturn_shape()
    print('ok inspect_existing_real_multiturn_shape')
    test_storage_guard_integrity()
    print('ok storage_guard_integrity')
    test_old_runtime_archive_write_is_refused_before_store()
    print('ok old_runtime_archive_write_is_refused_before_store')
    test_source_graph_is_only_allowed_for_the_initial_transition()
    print('ok source_graph_is_only_allowed_for_the_initial_transition')
    test_diagnostic_scope_helper()
    print('ok diagnostic_scope_helper')
    test_boundary_rejections()
    print('ok boundary_rejections')
    test_fixed_source_reuse()
    print('ok fixed_source_reuse')
    test_package_and_approval_gates()
    print('ok package_and_approval_gates')
    test_full_synthetic_chain()
    print('ok full_synthetic_chain')
    test_first_service_technical_failure_is_one_dispatch()
    print('ok first_service_technical_failure_is_one_dispatch')
    test_business_failure_capture_is_bounded()
    print('ok business_failure_capture_is_bounded')
    test_second_turn_business_failure_selects_that_turn()
    print('ok second_turn_business_failure_selects_that_turn')
    test_diagnostic_identity_rejections()
    print('ok diagnostic_identity_rejections')
    test_diagnostic_read_technically_stops()
    print('ok diagnostic_read_technically_stops')
    test_cli_refusal()
    print('ok cli_refusal')
    print('reviewed-order397 public checks passed')


if __name__ == '__main__':
    main()
