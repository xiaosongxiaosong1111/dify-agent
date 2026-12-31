import base64
import copy
import uuid

import httpx
import pytest

from test_api import client, approved
from test_workflow_publication import setup as workflow_setup, prepare, confirm
from test_chatflow_publication import setup as chatflow_setup
from test_app_runtime_key_creation import ready, plan, confirm as key_confirm
from test_transports import transport_client
from app import main, dify
from app.dify import DifyClient
from app.console_reauth import EMAIL, PASSWORD, BINDING
from app.storage import Store

NATIVE_REQUEST = DifyClient.request
KEY = 'app-ISOLATED-CREATED-ONLY'
KEY_ID = '0e826f41-e872-4367-b35a-a102f8b891fd'
SPACE = 'isolated-original-workspace'


@pytest.fixture(autouse=True)
def no_external_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('暂停隔离检查不得访问真实 HTTP')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)


def ciphers():
    with main.store.connect() as db:
        return dict(db.execute('SELECT id,value FROM secrets'))


def expired():
    payload = base64.urlsafe_b64encode(b'{"exp":1}').decode().rstrip('=')
    return 'eyJ0eXAiOiJKV1QifQ.' + payload + '.c2ln'


def login_ok_response(req):
    return httpx.Response(200, json={'result': 'success'}, headers=[
        ('set-cookie', 'access_token=isolated-new-access; Path=/'),
        ('set-cookie', 'csrf_token=isolated-new-csrf; Path=/'),
    ], request=req)


def enable_login(environment_id, workspace, token):
    env = main.store.get('environment', environment_id)
    env['console_workspace_id'] = workspace
    env[BINDING] = {'base_url': env['base_url'], 'version': env['version'], 'workspace_id': workspace}
    env.pop('console_login_blocked', None)
    env.pop('console_failure_id', None)
    main.store.put_with_secrets('environment', environment_id, env, {
        'console_token': token, 'csrf_token': 'old-csrf',
        EMAIL: 'isolated@example.invalid', PASSWORD: 'ISOLATED-PASSWORD',
    })
    return main.store.get('environment', environment_id)


def writes(state):
    return sum(method == 'POST' for method, _ in state['calls'])


def test_workflow_prepare_fake_pause_after_first_get_stops_second(client, monkeypatch):
    task, env, state = workflow_setup(client, monkeypatch)
    before = copy.deepcopy(main.store.get('task', task['id']))
    state['read_hook'] = lambda: main.pause(task['id'])
    response = prepare(client, task)
    assert response.status_code == 409, response.text
    assert state['calls'] == [('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/draft')]
    assert not main.store.list('workflow_publication')
    after = main.store.get('task', task['id'])
    assert after['status'] == 'paused'
    assert after['pause_generation'] == before.get('pause_generation', 0) + 1
    assert after['revision'] == before['revision'] and after['dify_app_id'] == before['dify_app_id']
    assert after['artifact'] == before['artifact']
    assert prepare(client, task).status_code == 409 and len(state['calls']) == 1


def test_chatflow_prepare_fake_pause_after_detail_get_stops_draft(client, monkeypatch):
    task, env, state = chatflow_setup(client, monkeypatch)
    base = state['adapter']
    async def hooked(self, method, path, **kwargs):
        value = await base(self, method, path, **kwargs)
        if path == '/console/api/apps/' + task['dify_app_id']:
            main.pause(task['id'])
        return value
    monkeypatch.setattr(DifyClient, 'request', hooked)
    response = prepare(client, task)
    assert response.status_code == 409, response.text
    assert state['calls'] == [('GET', '/console/api/apps/' + task['dify_app_id'])]
    assert not main.store.list('workflow_publication')


def test_workflow_confirm_fake_pause_before_post_is_409_with_zero_writes(client, monkeypatch):
    task, env, state = workflow_setup(client, monkeypatch)
    proposal = prepare(client, task).json()
    state['calls'].clear()
    state['read_hook'] = lambda: main.pause(task['id'])
    response = confirm(client, task, proposal)
    assert response.status_code == 409, response.text
    assert state['calls'] == [('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/draft')]
    assert writes(state) == 0
    row = Store(main.store.root).get('workflow_publication', proposal['id'])
    assert row['state'] == 'failed' and row['write_attempted'] is False
    assert main.store.get('task', task['id'])['runs'][-1]['status'] == 'failed'
    assert confirm(client, task, proposal).status_code == 409 and writes(state) == 0


def test_workflow_confirm_fake_pause_after_post_stays_unknown_and_stops_verification(client, monkeypatch):
    task, env, state = workflow_setup(client, monkeypatch)
    proposal = prepare(client, task).json()
    state['calls'].clear()
    state['post_hook'] = lambda: main.pause(task['id'])
    before = copy.deepcopy(main.store.get('task', task['id']))
    response = confirm(client, task, proposal)
    assert response.status_code == 502, response.text
    assert state['calls'] == [
        ('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/draft'),
        ('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/publish'),
        ('POST', f'/console/api/apps/{task["dify_app_id"]}/workflows/publish'),
    ]
    assert writes(state) == 1
    row = Store(main.store.root).get('workflow_publication', proposal['id'])
    assert row['state'] == 'unknown' and row['write_attempted'] is True
    assert row.get('workflow_id') is None
    current = main.store.get('task', task['id'])
    assert current['runs'][-1]['status'] == 'unknown'
    assert current['revision'] == before['revision'] and current['dify_app_id'] == before['dify_app_id']
    assert current['artifact'] == before['artifact']
    assert confirm(client, task, proposal).status_code == 409
    assert prepare(client, task).status_code == 409 and writes(state) == 1


@pytest.mark.parametrize('stage,expected', [('summary', 1), ('details', 2), ('keys', 3)])
def test_runtime_key_fake_pause_during_reads_is_409_and_keeps_old_key(client, monkeypatch, stage, expected):
    task, env, state = ready(client, monkeypatch)
    proposal = plan(client, task).json()
    before = ciphers()
    environment_before = main.store.get('environment', env['id'])
    task_before = copy.deepcopy(main.store.get('task', task['id']))
    targets = {
        'summary': '/console/api/workspaces/current/summary',
        'details': '/console/api/apps/' + task['dify_app_id'],
        'keys': '/console/api/apps/' + task['dify_app_id'] + '/api-keys',
    }
    def hook(method, path):
        if path == targets[stage]:
            main.pause(task['id'])
    state['hook'] = hook
    response = key_confirm(client, task, proposal)
    assert response.status_code == 409, response.text
    assert len(state['calls']) == expected
    assert all(method == 'GET' for method, _ in state['calls'])
    assert state['calls'][-1] == ('GET', targets[stage])
    row = Store(main.store.root).get('app_runtime_key_creation', proposal['id'])
    assert row['state'] == 'failed' and row['write_attempted'] is False
    assert ciphers() == before
    assert main.store.secret(env['id'], 'service_api_key') == 'app-PREVIOUS-ISOLATED'
    current_env = main.store.get('environment', env['id'])
    assert current_env['service_app_id'] == environment_before.get('service_app_id')
    assert current_env['connection_revision'] == environment_before['connection_revision']
    current_task = main.store.get('task', task['id'])
    assert current_task['status'] == 'paused'
    assert current_task['pause_generation'] == task_before.get('pause_generation', 0) + 1
    assert current_task['revision'] == task_before['revision']
    assert current_task['dify_app_id'] == task_before['dify_app_id']
    assert not main.store.list('app_runtime_credential')
    assert not main.store.list('runtime_key_previous_binding')
    assert key_confirm(client, task, proposal).status_code == 409
    assert plan(client, task).status_code == 409
    assert len(state['calls']) == expected


def test_runtime_key_fake_pause_after_post_stays_unknown_and_stops_after_read(client, monkeypatch):
    task, env, state = ready(client, monkeypatch)
    proposal = plan(client, task).json()
    before = ciphers()
    environment_before = main.store.get('environment', env['id'])
    task_before = copy.deepcopy(main.store.get('task', task['id']))
    state['after_post'] = lambda: main.pause(task['id'])
    response = key_confirm(client, task, proposal)
    assert response.status_code == 502, response.text
    assert KEY not in response.text
    assert [(method, path.rsplit('/', 1)[-1]) for method, path in state['calls']] == [
        ('GET', 'summary'), ('GET', task['dify_app_id']), ('GET', 'api-keys'), ('POST', 'api-keys'),
    ]
    assert writes(state) == 1
    row = Store(main.store.root).get('app_runtime_key_creation', proposal['id'])
    assert row['state'] == 'unknown' and row['write_attempted'] is True
    assert row.get('key_id') is None
    assert ciphers() == before
    assert main.store.secret(env['id'], 'service_api_key') == 'app-PREVIOUS-ISOLATED'
    current_env = main.store.get('environment', env['id'])
    assert current_env['service_app_id'] == environment_before.get('service_app_id')
    assert current_env['connection_revision'] == environment_before['connection_revision']
    current_task = main.store.get('task', task['id'])
    assert current_task['status'] == 'paused'
    assert current_task['revision'] == task_before['revision']
    assert current_task['dify_app_id'] == task_before['dify_app_id']
    assert not main.store.list('app_runtime_credential')
    assert not main.store.list('runtime_key_previous_binding')
    assert key_confirm(client, task, proposal).status_code == 409
    assert plan(client, task).status_code == 409 and writes(state) == 1


@pytest.mark.parametrize('mode,prepare_calls,confirm_calls', [('workflow', 2, 4), ('advanced-chat', 3, 5)])
def test_normal_publication_dispatch_counts_unchanged(client, monkeypatch, mode, prepare_calls, confirm_calls):
    if mode == 'workflow':
        task, env, state = workflow_setup(client, monkeypatch)
    else:
        task, env, state = chatflow_setup(client, monkeypatch)
    response = prepare(client, task)
    assert response.status_code == 200, response.text
    assert len(state['calls']) == prepare_calls and writes(state) == 0
    proposal = response.json()
    state['calls'].clear()
    response = confirm(client, task, proposal)
    assert response.status_code == 200, response.text
    assert response.json()['state'] == 'succeeded'
    assert len(state['calls']) == confirm_calls and writes(state) == 1


def test_real_httpx_prepare_pause_after_first_get_stops_second(client, monkeypatch):
    task, env, state = workflow_setup(client, monkeypatch)
    monkeypatch.setattr(DifyClient, 'request', NATIVE_REQUEST)
    calls = []
    def handler(req):
        calls.append((req.method, req.url.path))
        assert req.url.path.endswith('/workflows/draft')
        main.pause(task['id'])
        return httpx.Response(200, json=state['draft'], request=req)
    transport_client(monkeypatch, dify, handler)
    response = prepare(client, task)
    assert response.status_code == 409, response.text
    assert calls == [('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/draft')]
    assert not main.store.list('workflow_publication')


@pytest.mark.parametrize('stage,expected', [
    ('login', ['/console/api/login']),
    ('probe', ['/console/api/login', '/console/api/apps']),
    ('workspace', ['/console/api/login', '/console/api/apps', '/console/api/workspaces/current/summary']),
])
def test_real_httpx_reauth_pause_stages_stop_without_auth_failure_record(client, monkeypatch, stage, expected):
    task, env, state = ready(client, monkeypatch)
    token = expired()
    environment_before = enable_login(env['id'], SPACE, token)
    proposal = plan(client, task).json()
    before = ciphers()
    monkeypatch.setattr(DifyClient, 'request', NATIVE_REQUEST)
    calls = []
    def handler(req):
        path = req.url.path
        calls.append(path)
        if path == '/console/api/login':
            if stage == 'login':
                main.pause(task['id'])
            return login_ok_response(req)
        if path == '/console/api/apps':
            if stage == 'probe':
                main.pause(task['id'])
            return httpx.Response(200, json={'data': []}, request=req)
        if path == '/console/api/workspaces/current/summary':
            if stage == 'workspace':
                main.pause(task['id'])
            return httpx.Response(200, json={'id': SPACE}, request=req)
        pytest.fail('unexpected path: ' + path)
    transport_client(monkeypatch, dify, handler)
    response = key_confirm(client, task, proposal)
    assert response.status_code == 409, response.text
    assert calls == expected
    assert writes(state) == 0
    row = Store(main.store.root).get('app_runtime_key_creation', proposal['id'])
    assert row['state'] == 'failed' and row['write_attempted'] is False
    assert row.get('diagnostic_code') is None
    assert ciphers() == before
    assert main.store.secret(env['id'], 'service_api_key') == 'app-PREVIOUS-ISOLATED'
    current_env = main.store.get('environment', env['id'])
    assert main.store.secret(env['id'], 'console_token') == token
    assert main.store.secret(env['id'], 'csrf_token') == 'old-csrf'
    assert not current_env.get('console_login_blocked')
    assert current_env.get('console_failure_id') == environment_before.get('console_failure_id')
    assert current_env.get('console_checked_at') == environment_before.get('console_checked_at')


def test_real_httpx_401_pause_before_reauth_is_409_and_keeps_credentials(client, monkeypatch):
    task, env, state = ready(client, monkeypatch)
    environment_before = enable_login(env['id'], SPACE, 'old-token')
    proposal = plan(client, task).json()
    before = ciphers()
    monkeypatch.setattr(DifyClient, 'request', NATIVE_REQUEST)
    calls = []
    def handler(req):
        calls.append((req.method, req.url.path))
        assert req.url.path == '/console/api/workspaces/current/summary'
        main.pause(task['id'])
        return httpx.Response(401, json={'error': 'LEAK-ME'}, request=req)
    transport_client(monkeypatch, dify, handler)
    response = key_confirm(client, task, proposal)
    assert response.status_code == 409, response.text
    assert 'LEAK-ME' not in response.text
    assert calls == [('GET', '/console/api/workspaces/current/summary')]
    row = Store(main.store.root).get('app_runtime_key_creation', proposal['id'])
    assert row['state'] == 'failed' and row['write_attempted'] is False
    assert row.get('diagnostic_code') is None
    assert ciphers() == before
    assert main.store.secret(env['id'], 'console_token') == 'old-token'
    assert main.store.secret(env['id'], 'service_api_key') == 'app-PREVIOUS-ISOLATED'
    current_env = main.store.get('environment', env['id'])
    assert not current_env.get('console_login_blocked')
    assert current_env.get('console_failure_id') == environment_before.get('console_failure_id')
    assert current_env.get('console_checked_at') == environment_before.get('console_checked_at')


def test_real_httpx_pre_post_reauth_pause_keeps_conservative_unknown_without_post(client, monkeypatch):
    task, env, state = workflow_setup(client, monkeypatch)
    environment_before = enable_login(env['id'], 'isolated-workspace', 'old-token')
    proposal = prepare(client, task).json()
    assert proposal['state'] == 'ready'
    monkeypatch.setattr(DifyClient, 'request', NATIVE_REQUEST)
    draft = state['draft']
    expired_token = expired()
    calls = []
    expired_once = []
    def handler(req):
        path = req.url.path
        calls.append((req.method, path))
        if req.method == 'GET' and path.endswith('/workflows/draft'):
            return httpx.Response(200, json=draft, request=req)
        if req.method == 'GET' and path.endswith('/workflows/publish'):
            if not expired_once:
                expired_once.append(True)
                main.store.set_secret(env['id'], 'console_token', expired_token)
            return httpx.Response(404, json={'error': 'unpublished'}, request=req)
        if req.method == 'POST' and path == '/console/api/login':
            main.pause(task['id'])
            return login_ok_response(req)
        pytest.fail('unexpected request: ' + req.method + ' ' + path)
    transport_client(monkeypatch, dify, handler)
    response = confirm(client, task, proposal)
    assert response.status_code == 502, response.text
    assert calls == [
        ('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/draft'),
        ('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/publish'),
        ('POST', '/console/api/login'),
    ]
    assert not any(method == 'POST' and path.endswith('/workflows/publish') for method, path in calls)
    row = Store(main.store.root).get('workflow_publication', proposal['id'])
    assert row['state'] == 'unknown' and row['write_attempted'] is True
    assert '可能已执行' in row['message']
    assert main.store.get('task', task['id'])['runs'][-1]['status'] == 'unknown'
    assert main.store.secret(env['id'], 'console_token') == expired_token
    assert main.store.secret(env['id'], 'csrf_token') == 'old-csrf'
    current_env = main.store.get('environment', env['id'])
    assert not current_env.get('console_login_blocked')
    assert current_env.get('console_checked_at') == environment_before.get('console_checked_at')
    assert confirm(client, task, proposal).status_code == 409
    assert prepare(client, task).status_code == 409
    assert len(calls) == 3


def test_real_httpx_post_401_pause_keeps_unknown_and_stops_reauth(client, monkeypatch):
    task, env, state = workflow_setup(client, monkeypatch)
    environment_before = enable_login(env['id'], 'isolated-workspace', 'old-token')
    proposal = prepare(client, task).json()
    monkeypatch.setattr(DifyClient, 'request', NATIVE_REQUEST)
    draft = state['draft']
    calls = []
    def handler(req):
        path = req.url.path
        calls.append((req.method, path))
        if req.method == 'GET' and path.endswith('/workflows/draft'):
            return httpx.Response(200, json=draft, request=req)
        if req.method == 'GET' and path.endswith('/workflows/publish'):
            return httpx.Response(404, json={'error': 'unpublished'}, request=req)
        if req.method == 'POST' and path.endswith('/workflows/publish'):
            main.pause(task['id'])
            return httpx.Response(401, json={'error': 'LEAK-ME'}, request=req)
        pytest.fail('unexpected request: ' + req.method + ' ' + path)
    transport_client(monkeypatch, dify, handler)
    response = confirm(client, task, proposal)
    assert response.status_code == 502, response.text
    assert 'LEAK-ME' not in response.text
    assert calls == [
        ('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/draft'),
        ('GET', f'/console/api/apps/{task["dify_app_id"]}/workflows/publish'),
        ('POST', f'/console/api/apps/{task["dify_app_id"]}/workflows/publish'),
    ]
    row = Store(main.store.root).get('workflow_publication', proposal['id'])
    assert row['state'] == 'unknown' and row['write_attempted'] is True
    assert main.store.secret(env['id'], 'console_token') == 'old-token'
    assert main.store.secret(env['id'], 'csrf_token') == 'old-csrf'
    current_env = main.store.get('environment', env['id'])
    assert not current_env.get('console_login_blocked')
    assert current_env.get('console_failure_id') == environment_before.get('console_failure_id')
    assert current_env.get('console_checked_at') == environment_before.get('console_checked_at')
    assert confirm(client, task, proposal).status_code == 409 and len(calls) == 3


def test_real_httpx_key_pre_post_reauth_pause_keeps_unknown_without_creating(client, monkeypatch):
    task, env, state = ready(client, monkeypatch)
    environment_before = enable_login(env['id'], SPACE, 'old-token')
    proposal = plan(client, task).json()
    before_service_key = main.store.secret(env['id'], 'service_api_key')
    monkeypatch.setattr(DifyClient, 'request', NATIVE_REQUEST)
    expired_token = expired()
    calls = []
    expired_once = []
    app = task['dify_app_id']
    def handler(req):
        method, path = req.method, req.url.path
        calls.append((method, path))
        if method == 'GET' and path == '/console/api/workspaces/current/summary':
            return httpx.Response(200, json={'id': SPACE}, request=req)
        if method == 'GET' and path == '/console/api/apps/' + app:
            return httpx.Response(200, json={'id': app, 'mode': 'workflow'}, request=req)
        if method == 'GET' and path == '/console/api/apps/' + app + '/api-keys':
            if not expired_once:
                expired_once.append(True)
                main.store.set_secret(env['id'], 'console_token', expired_token)
            return httpx.Response(200, json={'data': []}, request=req)
        if method == 'POST' and path == '/console/api/login':
            main.pause(task['id'])
            return login_ok_response(req)
        pytest.fail('unexpected request: ' + method + ' ' + path)
    transport_client(monkeypatch, dify, handler)
    response = key_confirm(client, task, proposal)
    assert response.status_code == 502, response.text
    assert KEY not in response.text
    assert calls == [
        ('GET', '/console/api/workspaces/current/summary'),
        ('GET', '/console/api/apps/' + app),
        ('GET', '/console/api/apps/' + app + '/api-keys'),
        ('POST', '/console/api/login'),
    ]
    assert not any(method == 'POST' and path.endswith('/api-keys') for method, path in calls)
    row = Store(main.store.root).get('app_runtime_key_creation', proposal['id'])
    assert row['state'] == 'unknown' and row['write_attempted'] is True
    assert '可能已执行' in row['message']
    assert main.store.secret(env['id'], 'service_api_key') == before_service_key
    assert main.store.secret(env['id'], 'console_token') == expired_token
    assert main.store.secret(env['id'], 'csrf_token') == 'old-csrf'
    current_env = main.store.get('environment', env['id'])
    assert not current_env.get('console_login_blocked')
    assert current_env.get('console_checked_at') == environment_before.get('console_checked_at')
    assert not main.store.list('app_runtime_credential')
    assert not main.store.list('runtime_key_previous_binding')
    assert key_confirm(client, task, proposal).status_code == 409
    assert plan(client, task).status_code == 409 and len(calls) == 4


def test_real_httpx_login_failure_without_pause_still_records_auth_failure(client, monkeypatch):
    task, env, state = ready(client, monkeypatch)
    token = expired()
    enable_login(env['id'], SPACE, token)
    proposal = plan(client, task).json()
    before = ciphers()
    monkeypatch.setattr(DifyClient, 'request', NATIVE_REQUEST)
    calls = []
    def handler(req):
        calls.append((req.method, req.url.path))
        assert req.url.path == '/console/api/login'
        return httpx.Response(401, json={'error': 'LEAK-ME'}, request=req)
    transport_client(monkeypatch, dify, handler)
    response = key_confirm(client, task, proposal)
    assert response.status_code == 502, response.text
    assert 'LEAK-ME' not in response.text
    assert calls == [('POST', '/console/api/login')]
    row = Store(main.store.root).get('app_runtime_key_creation', proposal['id'])
    assert row['state'] == 'failed' and row['write_attempted'] is False
    assert row.get('diagnostic_code')
    assert ciphers() == before
    assert main.store.secret(env['id'], 'service_api_key') == 'app-PREVIOUS-ISOLATED'
    current_env = main.store.get('environment', env['id'])
    assert current_env.get('console_login_blocked') is True
    assert current_env.get('console_failure_id')
    assert main.store.secret(env['id'], 'console_token') == token
    assert key_confirm(client, task, proposal).status_code == 409
