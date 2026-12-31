"""Reading a Dify draft must stop and preserve the task when paused."""
import base64
import copy

import httpx
import pytest
import yaml

from test_api import client  # noqa: F401  正常API替身夹具
from test_dsl_roundtrip import prepared, changed, APP
from test_transports import transport_client
from app import dify, main
from app import dsl_roundtrip
from app.dify import DifyClient
from app.console_reauth import EMAIL, PASSWORD, BINDING


@pytest.fixture(autouse=True)
def forbid_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('DSL 读取暂停隔离检查不得访问真实 HTTP 或调用真实模型')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


def expired_token():
    payload = base64.urlsafe_b64encode(b'{"exp":1}').decode().rstrip('=')
    return 'eyJ0eXAiOiJKV1QifQ.' + payload + '.c2ln'


def configure_reauth_env(client, task, token=None):
    env = main.store.get('environment', task['environment_id'])
    env['version'] = '1.17.1'
    env['console_workspace_id'] = 'workspace-test'
    env[BINDING] = {'base_url': env['base_url'], 'version': '1.17.1', 'workspace_id': 'workspace-test'}
    env['capabilities'] = {}
    env.pop('console_login_blocked', None)
    env.pop('console_failure_id', None)
    token = expired_token() if token is None else token
    main.store.put_with_secrets('environment', env['id'], env, {
        EMAIL: 'user@test.local', PASSWORD: 'PASSWORD-PRIVATE',
        'console_token': token, 'csrf_token': 'old-csrf',
    })
    return main.store.get('environment', env['id'])


def login_ok_response():
    response = httpx.Response(200, json={'result': 'success'}, headers=[
        ('set-cookie', 'access_token=new-access; Path=/'),
        ('set-cookie', 'csrf_token=new-csrf; Path=/'),
    ])
    response.request = httpx.Request('POST', 'https://dify.example/console/api/login')
    return response


def transport_handler(root, *, pause_at=None, task_id=None, reject_token=None, fail_login=False):
    calls = []
    export_path = f'/console/api/apps/{APP}/export'
    def handler(request):
        path = request.url.path
        calls.append((request.method, path))
        if path == '/console/api/login':
            if fail_login:
                return httpx.Response(401, json={'result': 'fail'})
            if pause_at == 'login':
                main.pause(task_id)
            return login_ok_response()
        if path == '/console/api/apps':
            if pause_at == 'probe':
                main.pause(task_id)
            return httpx.Response(200, json={'data': []})
        if path == '/console/api/workspaces/current/summary':
            if pause_at == 'workspace':
                main.pause(task_id)
            return httpx.Response(200, json={'id': 'workspace-test'})
        if path == export_path:
            if reject_token is not None and request.headers.get('authorization') == 'Bearer ' + reject_token:
                if pause_at == '401':
                    main.pause(task_id)
                return httpx.Response(401, json={'error': 'expired'})
            if pause_at == 'export':
                main.pause(task_id)
            return httpx.Response(200, json={'data': yaml.safe_dump(changed(root), allow_unicode=True)})
        return httpx.Response(404, json={'error': 'unexpected'})
    return handler, calls


@pytest.mark.parametrize('case', [
    'first_source', 'existing_reference', 'already_paused_then_paused', 'status_refreshed_new_generation',
])
def test_pause_during_export_never_saves_or_overwrites_reference(client, monkeypatch, case):
    task, root = prepared(client)
    if case in {'existing_reference', 'already_paused_then_paused', 'status_refreshed_new_generation'}:
        async def initial(self, appid):
            return yaml.safe_dump(changed(root), allow_unicode=True)
        monkeypatch.setattr(DifyClient, 'export_dsl', initial)
        response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
        assert response.status_code == 200, response.text
        task = response.json()['task']
    if case == 'already_paused_then_paused':
        main.pause(task['id'])
        task = main.get_task(task['id'])
    before_revision = task['revision']
    before_generation = task.get('pause_generation', 0)
    references_before = copy.deepcopy(main.store.list('dsl_reference'))
    old_reference_id = (task.get('dsl_reference') or {}).get('id')
    observed = {}

    async def paused_export(self, appid):
        main.pause(task['id'])
        if case == 'status_refreshed_new_generation':
            live = main.get_task(task['id'])
            live['status'] = 'requirements'
            main.save_task(live)
        observed['after'] = copy.deepcopy(main.get_task(task['id']))
        return yaml.safe_dump(changed(root), allow_unicode=True)

    monkeypatch.setattr(DifyClient, 'export_dsl', paused_export)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 409, response.text
    assert '暂停' in response.text and '代际' in response.text
    after = observed['after']
    current = main.get_task(task['id'])
    assert current == after
    assert current['revision'] == before_revision
    assert current['pause_generation'] == before_generation + 1
    if case == 'status_refreshed_new_generation':
        assert current['status'] == 'requirements'
    else:
        assert current['status'] == 'paused'
    if case == 'first_source':
        assert current.get('dsl_reference') is None
    else:
        assert current['dsl_reference']['id'] == old_reference_id
    assert main.store.list('dsl_reference') == references_before


def test_explicit_request_started_while_paused_is_still_valid(client, monkeypatch):
    task, root = prepared(client)
    main.pause(task['id'])
    paused = main.get_task(task['id'])
    async def exported(self, appid):
        return yaml.safe_dump(changed(root), allow_unicode=True)
    monkeypatch.setattr(DifyClient, 'export_dsl', exported)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': paused['revision']})
    assert response.status_code == 200, response.text
    saved = response.json()['task']
    assert saved['status'] == 'requirements'
    assert saved['revision'] == paused['revision'] + 1
    assert saved['pause_generation'] == paused['pause_generation']
    assert saved['dsl_reference']['source'] == 'dify_draft'


@pytest.mark.parametrize('with_guard', [True, False])
def test_fake_client_export_is_guarded_and_post_checked(client, monkeypatch, with_guard):
    task, root = prepared(client)
    calls = []
    observed = {}

    class FakeClient:
        def __init__(self, env, store):
            self.guard = None

        async def export_dsl(self, appid):
            calls.append('before')
            if self.guard is not None:
                self.guard('request.before_prepare')
            main.pause(task['id'])
            observed['after'] = copy.deepcopy(main.get_task(task['id']))
            if self.guard is not None:
                self.guard('request.after_response')
            calls.append('after_pause')
            return yaml.safe_dump(changed(root), allow_unicode=True)

    if with_guard:
        def set_dispatch_guard(self, guard):
            self.guard = guard
        FakeClient.set_dispatch_guard = set_dispatch_guard
    monkeypatch.setattr(main, 'DifyClient', FakeClient)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 409, response.text
    assert calls == (['before'] if with_guard else ['before', 'after_pause'])
    assert main.get_task(task['id']) == observed['after']
    assert not main.get_task(task['id']).get('dsl_reference')
    assert main.store.list('dsl_reference') == []


def test_pause_during_uploaded_file_parse_never_saves(client, monkeypatch):
    task, root = prepared(client)
    uploaded = yaml.safe_dump(changed(root), allow_unicode=True)
    observed = {}
    original = dsl_roundtrip.parse

    def parse_with_pause(content, app_type):
        result = original(content, app_type)
        if content == uploaded and 'after' not in observed:
            main.pause(task['id'])
            observed['after'] = copy.deepcopy(main.get_task(task['id']))
        return result

    monkeypatch.setattr(dsl_roundtrip, 'parse', parse_with_pause)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={
        'revision': task['revision'], 'content': uploaded,
    })
    assert response.status_code == 409, response.text
    assert 'after' in observed
    current = main.get_task(task['id'])
    assert current == observed['after']
    assert current['revision'] == task['revision']
    assert current['status'] == 'paused'
    assert not current.get('dsl_reference')
    assert main.store.list('dsl_reference') == []


@pytest.mark.parametrize('stage,expected_paths', [
    ('login', ['/console/api/login']),
    ('probe', ['/console/api/login', '/console/api/apps']),
    ('workspace', ['/console/api/login', '/console/api/apps', '/console/api/workspaces/current/summary']),
    ('export', ['/console/api/login', '/console/api/apps', '/console/api/workspaces/current/summary',
                f'/console/api/apps/{APP}/export']),
])
def test_pause_during_expired_renewal_or_export_stops_further_requests(client, monkeypatch, stage, expected_paths):
    task, root = prepared(client)
    env = configure_reauth_env(client, task)
    initial_token = main.store.secret(env['id'], 'console_token')
    before = copy.deepcopy(main.get_task(task['id']))
    handler, calls = transport_handler(root, pause_at=stage, task_id=task['id'])
    transport_client(monkeypatch, dify, handler)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 409, response.text
    assert [path for method, path in calls] == expected_paths
    current = main.get_task(task['id'])
    assert current['revision'] == before['revision']
    assert current['status'] == 'paused' and not current.get('dsl_reference')
    assert main.store.list('dsl_reference') == []
    saved = main.store.get('environment', env['id'])
    assert not saved.get('console_login_blocked')
    if stage == 'export':
        assert main.store.secret(env['id'], 'console_token') == 'new-access'
    else:
        assert main.store.secret(env['id'], 'console_token') == initial_token
        assert saved.get('console_checked_at') == env.get('console_checked_at')
    assert 'PASSWORD-PRIVATE' not in response.text


def test_pause_on_late_401_does_not_start_reauth_or_reclassify(client, monkeypatch):
    task, root = prepared(client)
    env = configure_reauth_env(client, task, token='old-access')
    before = copy.deepcopy(main.get_task(task['id']))
    handler, calls = transport_handler(root, pause_at='401', task_id=task['id'], reject_token='old-access')
    transport_client(monkeypatch, dify, handler)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 409, response.text
    assert [path for method, path in calls] == [f'/console/api/apps/{APP}/export']
    current = main.get_task(task['id'])
    assert current['revision'] == before['revision'] and current['status'] == 'paused'
    assert not current.get('dsl_reference')
    assert main.store.list('dsl_reference') == []
    saved = main.store.get('environment', env['id'])
    assert main.store.secret(env['id'], 'console_token') == 'old-access'
    assert saved.get('console_checked_at') == env.get('console_checked_at')
    assert not saved.get('console_login_blocked')


def test_real_authentication_failure_still_recorded_as_auth_failure(client, monkeypatch):
    task, root = prepared(client)
    env = configure_reauth_env(client, task)
    initial_token = main.store.secret(env['id'], 'console_token')
    before = copy.deepcopy(main.get_task(task['id']))
    handler, calls = transport_handler(root, fail_login=True)
    transport_client(monkeypatch, dify, handler)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 502, response.text
    assert '自动登录未成功' in response.text
    assert [path for method, path in calls] == ['/console/api/login']
    current = main.get_task(task['id'])
    assert current == before and not current.get('dsl_reference')
    assert main.store.list('dsl_reference') == []
    saved = main.store.get('environment', env['id'])
    assert saved.get('console_login_blocked') is True and saved.get('console_failure_id')
    assert main.store.secret(env['id'], 'console_token') == initial_token
    assert 'PASSWORD-PRIVATE' not in response.text
