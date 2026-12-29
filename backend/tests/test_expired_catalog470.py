import base64
import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import dify, main, providers
from app.console_reauth import BINDING, EMAIL, PASSWORD
from test_dify_reauth import saved
from test_transports import transport_client

LOGIN = ('POST', '/console/api/login', ())
APPS = ('GET', '/console/api/apps', (('page', '1'), ('limit', '1')))
SUMMARY = ('GET', '/console/api/workspaces/current/summary', ())
CATALOG = ('GET', '/console/api/workspaces/current/models/model-types/llm', ())
EXPIRED = 'eyJ0eXAiOiJKV1QifQ.eyJleHAiOjF9.c2ln'
SECRETS = ('PASSWORD-PRIVATE', 'user@test.local', 'new-access', 'new-csrf', 'old-csrf')

SYNTHETIC_MODELS = {
    'data': [{
        'provider': 'synthetic-provider',
        'label': '合成供应商',
        'models': [{
            'model': 'synthetic-chat',
            'label': '合成模型',
            'status': 'active',
            'model_properties': {'mode': 'chat', 'context_size': 8192},
        }],
    }]
}


@pytest.fixture(autouse=True)
def forbid_real_http_and_models(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('定向回归测试禁止真实 HTTP 或调用真实模型')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)
    monkeypatch.setattr(providers, 'call_model', forbidden)


@pytest.fixture
def api(tmp_path, monkeypatch):
    store, target, _ = saved(tmp_path)
    monkeypatch.setattr(main, 'store', store)
    monkeypatch.setattr(main, 'DATA_ROOT', tmp_path)
    with TestClient(main.app) as client:
        yield client, store, target


def assert_no_secrets(text, *extra):
    for value in (*SECRETS, *extra):
        assert value not in text


def handler_for(calls, *, workspace='workspace-test', login_status=200, catalog_status=200):
    def handler(request):
        assert request.url.scheme == 'http' and request.url.host == 'dify.test'
        calls.append((request.method, request.url.path, tuple(request.url.params.multi_items())))
        path = request.url.path
        if path == '/console/api/login':
            assert request.method == 'POST'
            assert json.loads(request.content) == {
                'email': 'user@test.local',
                'password': base64.b64encode(b'PASSWORD-PRIVATE').decode('ascii'),
                'remember_me': False,
            }
            assert 'authorization' not in request.headers and 'x-csrf-token' not in request.headers
            if login_status != 200:
                return httpx.Response(login_status, json={'message': 'PRIVATE-LOGIN-BODY'})
            return httpx.Response(200, json={'result': 'success'}, headers=[
                ('Set-Cookie', 'access_token=new-access; Path=/'),
                ('Set-Cookie', 'csrf_token=new-csrf; Path=/'),
            ])
        if path == '/console/api/apps':
            assert request.method == 'GET'
            assert request.headers['authorization'] == 'Bearer new-access'
            assert request.headers['x-csrf-token'] == 'new-csrf'
            cookie = request.headers['cookie']
            assert 'access_token=new-access' in cookie and 'csrf_token=new-csrf' in cookie
            return httpx.Response(200, json={'data': []})
        if path == '/console/api/workspaces/current/summary':
            assert request.method == 'GET'
            assert request.headers['authorization'] == 'Bearer new-access'
            assert request.headers['x-csrf-token'] == 'new-csrf'
            cookie = request.headers['cookie']
            assert 'csrf_token=new-csrf' in cookie and '__Host-csrf_token=new-csrf' in cookie
            return httpx.Response(200, json={'id': workspace})
        if path == '/console/api/workspaces/current/models/model-types/llm':
            assert request.method == 'GET'
            assert request.headers['authorization'] == 'Bearer new-access'
            assert request.headers['x-csrf-token'] == 'new-csrf'
            cookie = request.headers['cookie']
            assert 'csrf_token=new-csrf' in cookie and '__Host-csrf_token=new-csrf' in cookie
            if catalog_status == 401:
                return httpx.Response(401, json={'error': 'PRIVATE-CATALOG-BODY'})
            return httpx.Response(200, json=SYNTHETIC_MODELS)
        pytest.fail(f'unexpected request {request.method} {path}')

    return handler


def test_natural_expired_token_renews_catalog_in_same_workspace_without_replay(api, monkeypatch):
    client, store, _ = api
    calls = []
    transport_client(monkeypatch, dify, handler_for(calls))
    initial = store.secret('env', 'console_token')
    assert initial == EXPIRED
    response = client.get('/api/environments/env/models')
    assert response.status_code == 200
    body = response.json()
    assert body['source'] == 'console' and body['model_type'] == 'llm'
    assert body['environment_id'] == 'env' and body['connection_revision'] == 'r1'
    assert len(body['data']) == 1
    row = body['data'][0]
    assert row['provider'] == 'synthetic-provider' and row['model'] == 'synthetic-chat'
    assert row['selectable'] is True
    assert calls == [LOGIN, APPS, SUMMARY, CATALOG]

    env = store.get('environment', 'env')
    assert store.secret('env', 'console_token') == 'new-access'
    assert store.secret('env', 'csrf_token') == 'new-csrf'
    assert store.secret('env', 'service_api_key') == 'independent-service'
    assert env['connection_revision'] == 'r1'
    assert env['console_workspace_id'] == 'workspace-test'
    assert env[BINDING]['workspace_id'] == 'workspace-test'
    receipt = env['console_renewal_receipt']
    assert receipt == {
        'mode': 'automatic',
        'reason': 'token_expired',
        'completed_at': env['console_checked_at'],
        'same_workspace': True,
        'credentials_updated': True,
    }
    public = main.env_public(env)
    renewal = public['console_connection']['renewal']
    assert renewal == {
        'reason': 'token_expired',
        'completed_at': env['console_checked_at'],
        'automatic': True,
        'same_workspace_credentials_updated': True,
        'boundary': 'renewed_before_dispatch',
        'original_write_replayed': False,
        'execution_result_claimed': False,
    }
    assert EMAIL not in public and PASSWORD not in public and BINDING not in public
    assert 'console_renewal_receipt' not in public and 'console_token' not in public
    assert_no_secrets(response.text, initial)
    assert_no_secrets(json.dumps(public, ensure_ascii=False), initial)


def test_catalog_401_after_renewal_does_not_login_or_reread_again(api, monkeypatch):
    client, store, _ = api
    calls = []
    transport_client(monkeypatch, dify, handler_for(calls, catalog_status=401))
    initial = store.secret('env', 'console_token')
    response = client.get('/api/environments/env/models')
    assert response.status_code == 502
    assert calls == [LOGIN, APPS, SUMMARY, CATALOG]
    env = store.get('environment', 'env')
    assert store.secret('env', 'console_token') == 'new-access'
    assert store.secret('env', 'csrf_token') == 'new-csrf'
    assert store.secret('env', 'service_api_key') == 'independent-service'
    assert env['console_login_blocked'] is True
    assert main.env_public(env)['console_connection'].get('renewal') is None
    assert_no_secrets(response.text, initial, 'PRIVATE-CATALOG-BODY')


def test_wrong_renewal_workspace_does_not_dispatch_catalog(api, monkeypatch):
    client, store, _ = api
    calls = []
    transport_client(monkeypatch, dify, handler_for(calls, workspace='other-workspace'))
    initial = store.secret('env', 'console_token')
    response = client.get('/api/environments/env/models')
    assert response.status_code == 502
    assert calls == [LOGIN, APPS, SUMMARY]
    env = store.get('environment', 'env')
    assert store.secret('env', 'console_token') == initial
    assert store.secret('env', 'csrf_token') == 'old-csrf'
    assert store.secret('env', 'service_api_key') == 'independent-service'
    assert env['console_login_blocked'] is True
    assert 'console_renewal_receipt' not in env
    assert env['console_workspace_id'] == 'workspace-test'
    assert env[BINDING]['workspace_id'] == 'workspace-test'
    assert main.env_public(env)['console_connection'].get('renewal') is None
    assert_no_secrets(response.text, initial, 'other-workspace')


def test_rejected_login_does_not_add_followup_requests(api, monkeypatch):
    client, store, _ = api
    calls = []
    transport_client(monkeypatch, dify, handler_for(calls, login_status=401))
    initial = store.secret('env', 'console_token')
    response = client.get('/api/environments/env/models')
    assert response.status_code == 502
    assert calls == [LOGIN]
    env = store.get('environment', 'env')
    assert store.secret('env', 'console_token') == initial
    assert store.secret('env', 'csrf_token') == 'old-csrf'
    assert env['console_login_blocked'] is True
    assert 'console_renewal_receipt' not in env
    assert main.env_public(env)['console_connection'].get('renewal') is None
    assert_no_secrets(response.text, initial, 'PRIVATE-LOGIN-BODY')
    again = client.get('/api/environments/env/models')
    assert again.status_code == 502
    assert calls == [LOGIN]
    assert_no_secrets(again.text, initial, 'PRIVATE-LOGIN-BODY')
