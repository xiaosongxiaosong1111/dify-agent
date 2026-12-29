import asyncio

import httpx
import pytest
from test_api import client
from test_login import env
from test_transports import transport_client
from test_dify_reauth import saved, expired, mock_login, _replace
from app import dify, main, console_reauth as reauth
from app.storage import Store


@pytest.fixture(autouse=True)
def forbid_external(monkeypatch):
    def forbidden(*a, **kw): pytest.fail('Renewal receipt tests must not access real HTTP/model')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


def stored_receipt(store):
    return store.get('environment', 'env').get(reauth.RECEIPT)


def test_expired_auto_renewal_receipt_is_written_with_credentials_and_safe(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path); calls = mock_login(monkeypatch); seen = []
    def handler(request):
        seen.append(request); assert request.headers['authorization'] == 'Bearer new-access'
        return httpx.Response(200, json={'app_id': 'new'})
    transport_client(monkeypatch, dify, handler)
    monkeypatch.setattr(main, 'store', store)
    before = main.env_snapshot(store.get('environment', 'env'))
    result = asyncio.run(adapter.import_new('kind: app', 'demo'))
    assert result['app_id'] == 'new' and len(calls) == len(seen) == 1
    value = store.get('environment', 'env')
    assert value['console_checked_at'] == value[reauth.RECEIPT]['completed_at']
    assert value[reauth.RECEIPT] == {'mode': 'automatic', 'reason': 'token_expired',
        'completed_at': value['console_checked_at'], 'same_workspace': True, 'credentials_updated': True}
    assert store.secret('env', 'console_token') == 'new-access'
    assert store.secret('env', 'csrf_token') == 'new-csrf'
    public = main.env_public(value)
    assert reauth.RECEIPT not in public and 'console_login_binding' not in public
    renewal = public['console_connection']['renewal']
    assert set(renewal) == {'reason', 'completed_at', 'automatic', 'same_workspace_credentials_updated',
                            'boundary', 'original_write_replayed', 'execution_result_claimed'}
    assert renewal == {'reason': 'token_expired', 'completed_at': value['console_checked_at'], 'automatic': True,
        'same_workspace_credentials_updated': True, 'boundary': 'renewed_before_dispatch',
        'original_write_replayed': False, 'execution_result_claimed': False}
    assert main.env_snapshot(value) == before
    text = repr(value[reauth.RECEIPT]) + repr(renewal)
    for private in ('http://dify.test', 'user@test.local', 'PASSWORD-PRIVATE', 'new-access', 'new-csrf',
                    'workspace-test', 'env', target['id']):
        assert private not in text


def test_missing_token_renewal_records_missing_reason(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path, ''); calls = mock_login(monkeypatch); seen = []
    def handler(request):
        seen.append(request); assert request.headers['authorization'] == 'Bearer new-access'
        return httpx.Response(200, json={'ok': True})
    transport_client(monkeypatch, dify, handler)
    assert asyncio.run(adapter.request('GET', '/console/api/check', credential='console_token')) == {'ok': True}
    assert len(calls) == len(seen) == 1
    assert stored_receipt(store)['reason'] == 'token_missing'
    monkeypatch.setattr(main, 'store', store)
    renewal = main.env_public(store.get('environment', 'env'))['console_connection']['renewal']
    assert renewal['reason'] == 'token_missing' and renewal['boundary'] == 'renewed_before_dispatch'


@pytest.mark.parametrize('method,reason,boundary', [
    ('GET', 'http_401_get', 'get_reread_once_after_renewal'),
    ('POST', 'http_401_non_get', 'write_not_resent'),
])
def test_401_renewal_receipt_distinguishes_get_and_write(monkeypatch, tmp_path, method, reason, boundary):
    store, target, adapter = saved(tmp_path, 'rejected-access'); calls = mock_login(monkeypatch); seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(401, json={'error': 'PRIVATE-SERVER'}) if len(seen) == 1 else httpx.Response(200, json={'ok': True})
    transport_client(monkeypatch, dify, handler)
    async def request(): return await adapter.request(method, '/console/api/check', credential='console_token')
    if method == 'GET':
        assert asyncio.run(request()) == {'ok': True} and len(seen) == 2
    else:
        with pytest.raises(dify.DifyError, match='未自动重发') as error:
            asyncio.run(request())
        assert error.value.http_status == 401 and len(seen) == 1 and 'PRIVATE' not in str(error.value)
    assert len(calls) == 1 and stored_receipt(store)['reason'] == reason
    monkeypatch.setattr(main, 'store', store)
    renewal = main.env_public(store.get('environment', 'env'))['console_connection']['renewal']
    assert renewal['reason'] == reason and renewal['boundary'] == boundary
    assert renewal['original_write_replayed'] is False and renewal['execution_result_claimed'] is False
    if method == 'POST':
        assert renewal['boundary'] == 'write_not_resent'


def test_failed_auto_login_writes_no_receipt_and_keeps_pause(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path)
    async def fail(self, email, password): raise dify.DifyError('private login failure', code='login_rejected')
    monkeypatch.setattr(dify.DifyClient, 'login', fail)
    transport_client(monkeypatch, dify, lambda request: httpx.Response(200, json={}))
    with pytest.raises(dify.DifyError): asyncio.run(adapter.test())
    value = store.get('environment', 'env')
    assert reauth.RECEIPT not in value and value['console_login_blocked'] is True
    assert reauth.renewal_public(value) is None


def test_two_concurrent_requests_write_one_receipt(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path)
    async def yield_once(self): await asyncio.sleep(0)
    calls = mock_login(monkeypatch, yield_once); seen = []
    def handler(request):
        seen.append(request); assert request.headers['authorization'] == 'Bearer new-access'
        return httpx.Response(200, json={'ok': True})
    transport_client(monkeypatch, dify, handler)
    async def run():
        return await asyncio.gather(*(adapter.request('GET', '/console/api/check', credential='console_token') for _ in range(2)))
    assert asyncio.run(run()) == [{'ok': True}, {'ok': True}]
    assert len(calls) == 1 and len(seen) == 2
    value = store.get('environment', 'env')
    assert stored_receipt(store)['completed_at'] == value['console_checked_at']
    assert reauth.renewal_public(value)['reason'] == 'token_expired'


def test_early_return_for_already_replaced_token_does_not_overwrite_receipt(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path, 'already-new')
    stamp = '2026-01-01T00:00:00+00:00'
    old = {'mode': 'automatic', 'reason': 'token_expired', 'completed_at': stamp,
           'same_workspace': True, 'credentials_updated': True}
    value = store.get('environment', 'env'); value['console_checked_at'] = stamp; value[reauth.RECEIPT] = old
    store.put('environment', 'env', value)
    async def forbidden(*a, **kw): pytest.fail('must not login when another caller already renewed')
    monkeypatch.setattr(dify.DifyClient, 'login', forbidden)
    asyncio.run(reauth.refresh(adapter, 'stale-token', 'http_401_non_get'))
    after = store.get('environment', 'env')
    assert after[reauth.RECEIPT] == old and after['console_checked_at'] == stamp
    assert store.secret('env', 'console_token') == 'already-new'


def test_stale_change_during_login_writes_no_receipt_or_credentials(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path); seen = []
    async def mutate(self):
        value = store.get('environment', 'env'); value['connection_revision'] = 'r2'
        store.put('environment', 'env', value)
    calls = mock_login(monkeypatch, mutate)
    transport_client(monkeypatch, dify, lambda req: seen.append(req) or httpx.Response(200, json={}))
    with pytest.raises(dify.DifyError) as error:
        asyncio.run(adapter.import_new('kind: app', 'demo'))
    assert error.value.code == 'environment_changed' and len(calls) == 1 and not seen
    value = store.get('environment', 'env')
    assert reauth.RECEIPT not in value and 'console_checked_at' not in value
    assert store.secret('env', 'console_token') == expired()


def test_rejected_fresh_token_hides_receipt_instead_of_presenting_it_as_current(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path, 'rejected-access'); calls = mock_login(monkeypatch); seen = []
    transport_client(monkeypatch, dify, lambda request: seen.append(request) or httpx.Response(401, json={'error': 'private'}))
    with pytest.raises(dify.DifyError) as error:
        asyncio.run(adapter.request('GET', '/console/api/check', credential='console_token'))
    assert error.value.code == 'refreshed_token_rejected' and len(calls) == 1 and len(seen) == 2
    value = store.get('environment', 'env')
    assert value['console_login_blocked'] is True and stored_receipt(store)['reason'] == 'http_401_get'
    assert reauth.renewal_public(value) is None
    monkeypatch.setattr(main, 'store', store)
    assert 'renewal' not in main.env_public(value)['console_connection']


@pytest.mark.parametrize('action', ['login', 'forget', 'patch'])
def test_explicit_actions_clear_automatic_receipt(client, monkeypatch, action):
    target = env(client); current = main.store.get('environment', target['id'])
    stamp = '2026-01-01T00:00:00+00:00'
    current['console_checked_at'] = stamp
    current[reauth.RECEIPT] = {'mode': 'automatic', 'reason': 'token_expired', 'completed_at': stamp,
                                'same_workspace': True, 'credentials_updated': True}
    main.store.put('environment', target['id'], current)
    if action == 'forget':
        result = client.delete(f"/api/environments/{target['id']}/saved-login")
        assert result.status_code == 200
        public = result.json()['environment']
    elif action == 'patch':
        result = client.patch(f"/api/environments/{target['id']}", json={'name': '改名'})
        assert result.status_code == 200
        public = result.json()
    else:
        mock_login(monkeypatch)
        result = client.post(f"/api/environments/{target['id']}/login",
                             json={'email': 'user@test.local', 'password': 'PASSWORD-PRIVATE', 'remember_login': True})
        assert result.status_code == 200, result.text
        public = result.json()['environment']
    assert reauth.RECEIPT not in main.store.get('environment', target['id'])
    assert 'renewal' not in public['console_connection']


def test_saved_console_reconnect_clears_automatic_receipt(client, monkeypatch):
    from test_saved_console_reconnect import setup, prepare, confirm
    target, calls = setup(client, monkeypatch)
    stamp = '2026-01-01T00:00:00+00:00'
    current = main.store.get('environment', target['id'])
    current['console_checked_at'] = stamp
    current[reauth.RECEIPT] = {'mode': 'automatic', 'reason': 'token_expired', 'completed_at': stamp,
                                'same_workspace': True, 'credentials_updated': True}
    main.store.put('environment', target['id'], current)
    target = main.store.get('environment', target['id'])
    plan = prepare(client, target).json()
    result = confirm(client, target, plan)
    assert result.status_code == 200, result.text
    assert reauth.RECEIPT not in main.store.get('environment', target['id'])
    assert 'renewal' not in result.json()['environment']['console_connection']


@pytest.mark.parametrize('bad', [
    'not-a-dict',
    {'mode': 'manual', 'reason': 'token_expired', 'completed_at': '2026-01-01T00:00:00+00:00',
     'same_workspace': True, 'credentials_updated': True},
    {'mode': 'automatic', 'reason': 'SECRET-PATH-/tmp/x', 'completed_at': '2026-01-01T00:00:00+00:00',
     'same_workspace': True, 'credentials_updated': True},
    {'mode': 'automatic', 'reason': 'token_expired', 'completed_at': 'not-time',
     'same_workspace': True, 'credentials_updated': True},
    {'mode': 'automatic', 'reason': 'token_expired', 'completed_at': '2026-01-01T00:00:00+00:00',
     'same_workspace': True, 'credentials_updated': True, 'extra': 'PRIVATE-URL'},
])
def test_malformed_receipt_is_never_echoed(monkeypatch, tmp_path, bad):
    store, target, adapter = saved(tmp_path)
    value = store.get('environment', 'env')
    value['console_checked_at'] = '2026-01-01T00:00:00+00:00'
    value[reauth.RECEIPT] = bad
    store.put('environment', 'env', value)
    monkeypatch.setattr(main, 'store', store)
    public = main.env_public(value)
    assert reauth.RECEIPT not in public and 'renewal' not in public['console_connection']
    assert 'SECRET-PATH' not in repr(public) and 'PRIVATE-URL' not in repr(public)


def test_receipt_changes_do_not_change_snapshot(monkeypatch, tmp_path):
    store, target, adapter = saved(tmp_path)
    monkeypatch.setattr(main, 'store', store)
    value = store.get('environment', 'env')
    before = main.env_snapshot(value)
    stamp = '2026-01-01T00:00:00+00:00'
    value['console_checked_at'] = stamp
    value[reauth.RECEIPT] = {'mode': 'automatic', 'reason': 'token_expired', 'completed_at': stamp,
                             'same_workspace': True, 'credentials_updated': True}
    assert main.env_snapshot(value) == before
