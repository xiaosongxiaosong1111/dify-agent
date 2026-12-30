"""任务导入：自动续期与派发各阶段的暂停守卫，必须零创建且不误封禁环境。"""
import copy,sys
from pathlib import Path
import httpx,pytest,yaml

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_api import client  # noqa: F401  正常API替身夹具
from test_dsl_roundtrip import prepared,changed,apply,confirm_and_build
from test_transports import transport_client
from test_catalog_identity_pause import make_handler,expired
from app import dify,main
from app.dify import DifyClient
from app.console_reauth import EMAIL,PASSWORD,BINDING

NEW_APP='11111111-1111-4111-8111-111111111111'


@pytest.fixture(autouse=True)
def forbid_import_renewal_external(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('导入续期暂停隔离检查不得访问真实 HTTP、Dify 请求或调用真实模型')
    monkeypatch.setattr(httpx.HTTPTransport,'handle_request',forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',forbidden)
    monkeypatch.setattr(main,'call_model',forbidden)


def live_env(env_id,token=None):
    env=dict(main.store.get('environment',env_id))
    env['version']='1.17.1'
    env['console_workspace_id']='workspace-test'
    env[BINDING]={'base_url':env['base_url'],'version':'1.17.1','workspace_id':'workspace-test'}
    env['capabilities']={}
    env.pop('console_login_blocked',None);env.pop('console_failure_id',None)
    env.pop('console_checked_at',None);env.pop('console_auth_mode',None)
    main.store.put_with_secrets('environment',env_id,env,{EMAIL:'user@test.local',PASSWORD:'PASSWORD-PRIVATE','console_token':expired() if token is None else token,'csrf_token':'old-csrf'})
    return main.store.get('environment',env_id)


def built_task(client,monkeypatch):
    task,root=prepared(client)
    current=changed(root)
    original=DifyClient.export_dsl
    async def exported(*args):return yaml.safe_dump(current)
    monkeypatch.setattr(DifyClient,'export_dsl',exported)
    response=client.post(f"/api/tasks/{task['id']}/dsl-reference",json={'revision':task['revision']})
    assert response.status_code==200,response.text
    task=response.json()['task']
    result,_=apply(client,task)
    assert result.status_code==200,result.text
    task=confirm_and_build(client,result.json())
    monkeypatch.setattr(DifyClient,'export_dsl',original)
    assert main.store.get('dsl_reference',task['dsl_reference']['id'])['source']=='dify_draft'
    return task,current


def handler_for(task_id,current,*,pause_at=None,fail_login=False,imports_401=False,imports_error=None):
    base,calls=make_handler(pause_at=pause_at if pause_at in {'login','probe','workspace'} else None,task_id=task_id,fail_login=fail_login)
    def handler(request):
        path=request.url.path
        if path.startswith('/console/api/apps/') and path.endswith('/export'):
            calls.append((request.method,path))
            if pause_at=='export':main.pause(task_id)
            return httpx.Response(200,json={'data':yaml.safe_dump(current)})
        if path=='/console/api/apps/imports':
            calls.append((request.method,path))
            if pause_at=='post':main.pause(task_id)
            if imports_error is not None:raise imports_error
            if imports_401:return httpx.Response(401,json={'error':'rejected'})
            return httpx.Response(200,json={'app_id':NEW_APP,'status':'completed'})
        return base(request)
    return handler,calls


def paths(calls):
    return [path for _,path in calls]


@pytest.mark.parametrize('stage,expected',[
    ('login',['/console/api/login']),
    ('probe',['/console/api/login','/console/api/apps']),
    ('workspace',['/console/api/login','/console/api/apps','/console/api/workspaces/current/summary']),
])
def test_pause_during_renewal_before_import_write_creates_nothing(client,monkeypatch,stage,expected):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id);initial_token=main.store.secret(env_id,'console_token')
    before=copy.deepcopy(main.get_task(tid))
    handler,calls=handler_for(tid,current,pause_at=stage)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==409,response.text
    assert paths(calls)==expected
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['status']=='paused' and saved['dify_app_id'] is None
    assert saved['revision']==before['revision'] and saved['artifact']==before['artifact']
    assert saved['dsl_reference']==before['dsl_reference']
    assert saved['runs'][:-1]==before['runs']
    assert saved.get('pause_generation',0)==before.get('pause_generation',0)+1
    assert run['status']=='failed' and run.get('outcome_unknown') is False
    assert run.get('error_code')=='import_paused_before_dispatch' and '未创建' in run['error']
    saved_env=main.store.get('environment',env_id)
    assert not saved_env.get('console_login_blocked') and not saved_env.get('console_failure_id')
    assert saved_env.get('console_checked_at')==env.get('console_checked_at')
    assert main.store.secret(env_id,'console_token')==initial_token


def test_pause_on_source_export_blocks_import_write(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'valid-access');before=copy.deepcopy(main.get_task(tid))
    handler,calls=handler_for(tid,current,pause_at='export')
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==409,response.text
    assert len(calls)==1 and calls[0][0]=='GET' and calls[0][1].endswith('/export')
    assert not any(path=='/console/api/apps/imports' for path in paths(calls))
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['status']=='paused' and saved['dify_app_id'] is None
    assert saved['revision']==before['revision'] and saved['artifact']==before['artifact']
    assert saved['dsl_reference']==before['dsl_reference'] and saved['runs'][:-1]==before['runs']
    assert run['status']=='failed' and run.get('outcome_unknown') is False
    assert run.get('error_code')=='import_paused_before_dispatch' and '未创建' in run['error']
    assert not main.store.get('environment',env_id).get('console_login_blocked')
    assert main.store.secret(env_id,'console_token')=='valid-access'


def test_expired_token_renews_before_source_read_and_import_continuation(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id)
    handler,calls=handler_for(tid,current)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==200,response.text
    seen=paths(calls)
    assert seen[:3]==['/console/api/login','/console/api/apps','/console/api/workspaces/current/summary']
    assert seen[3].endswith('/export') and seen[4]=='/console/api/apps/imports' and len(seen)==5
    saved=main.get_task(tid)
    assert saved['dify_app_id']==NEW_APP and saved['status']=='imported'
    assert saved['runs'][-1]['status']=='success'
    assert main.store.secret(env_id,'console_token')=='new-access'
    assert not main.store.get('environment',env_id).get('console_login_blocked')


def test_valid_token_imports_without_renewal(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'valid-access')
    handler,calls=handler_for(tid,current)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==200,response.text
    seen=paths(calls)
    assert len(seen)==2 and seen[0].endswith('/export') and seen[1]=='/console/api/apps/imports'
    assert '/console/api/login' not in seen
    saved=main.get_task(tid)
    assert saved['dify_app_id']==NEW_APP and saved['status']=='imported'
    assert saved['runs'][-1]['status']=='success'
    assert main.store.secret(env_id,'console_token')=='valid-access'


def test_explicit_import_after_pause_still_works(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'valid-access')
    assert client.post(f"/api/tasks/{tid}/pause").status_code==200
    paused=main.get_task(tid)
    handler,calls=handler_for(tid,current)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==200,response.text
    seen=paths(calls)
    assert len(seen)==2 and seen[0].endswith('/export') and seen[1]=='/console/api/apps/imports'
    saved=main.get_task(tid)
    assert saved['dify_app_id']==NEW_APP and saved['status']=='imported'
    assert saved['runs'][-1]['status']=='success'
    assert saved['pause_generation']==paused['pause_generation']
    assert main.store.secret(env_id,'console_token')=='valid-access'


def test_pause_after_import_write_dispatch_keeps_known_success(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'valid-access')
    handler,calls=handler_for(tid,current,pause_at='post')
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==200,response.text
    seen=paths(calls)
    assert seen.count('/console/api/apps/imports')==1
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['dify_app_id']==NEW_APP and saved['status']=='paused'
    assert run['status']=='success' and run.get('outcome_unknown') is not True
    assert not main.store.get('environment',env_id).get('console_login_blocked')
    assert main.store.secret(env_id,'console_token')=='valid-access'


def test_write_401_is_not_replayed_and_renews_without_pausing(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'old-access')
    handler,calls=handler_for(tid,current,imports_401=True)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==502,response.text
    seen=paths(calls)
    assert seen.count('/console/api/apps/imports')==1 and seen[1]=='/console/api/apps/imports'
    assert seen[2:]==['/console/api/login','/console/api/apps','/console/api/workspaces/current/summary']
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['dify_app_id'] is None
    assert run['status']=='failed' and run.get('outcome_unknown') is not True and run.get('http_status')==401
    assert main.store.secret(env_id,'console_token')=='new-access'
    assert not main.store.get('environment',env_id).get('console_login_blocked')


def test_paused_401_does_not_start_extra_auth_or_replay(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'old-access')
    handler,calls=handler_for(tid,current,pause_at='post',imports_401=True)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==502,response.text
    seen=paths(calls)
    assert seen.count('/console/api/apps/imports')==1
    assert not any(path in {'/console/api/login','/console/api/apps','/console/api/workspaces/current/summary'} for path in seen)
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['dify_app_id'] is None and saved['status']=='paused'
    assert run['status']=='failed' and run.get('outcome_unknown') is not True
    assert run.get('error_code')=='console_http_error' and run.get('http_status')==401
    assert main.store.secret(env_id,'console_token')=='old-access'
    saved_env=main.store.get('environment',env_id)
    assert not saved_env.get('console_login_blocked') and not saved_env.get('console_failure_id')


def test_paused_401_login_response_stops_remaining_auth_without_false_claim(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'old-access')
    handler,calls=handler_for(tid,current,pause_at='login',imports_401=True)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==502,response.text
    seen=paths(calls)
    assert seen.count('/console/api/apps/imports')==1
    assert seen.count('/console/api/login')==1
    assert not any(path in {'/console/api/apps','/console/api/workspaces/current/summary'} for path in seen)
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['dify_app_id'] is None and saved['status']=='paused'
    assert run['status']=='failed' and run.get('outcome_unknown') is not True
    assert run.get('error_code')=='console_http_error' and run.get('http_status')==401
    assert '原写入未自动重发' in run['error'] and '未额外发起认证' not in run['error']
    saved_env=main.store.get('environment',env_id)
    assert not saved_env.get('console_login_blocked') and not saved_env.get('console_failure_id')
    assert main.store.secret(env_id,'console_token')=='old-access'


def test_paused_transport_unknown_after_write_keeps_unknown(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id,'valid-access')
    handler,calls=handler_for(tid,current,pause_at='post',imports_error=httpx.ReadError('connection dropped'))
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==502,response.text
    seen=paths(calls)
    assert seen.count('/console/api/apps/imports')==1 and '/console/api/login' not in seen
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['dify_app_id'] is None and saved['status']=='paused'
    assert run['status']=='unknown' and run.get('outcome_unknown') is True
    assert run.get('error_code')=='console_unreachable'
    assert main.store.secret(env_id,'console_token')=='valid-access'
    assert not main.store.get('environment',env_id).get('console_login_blocked')


def test_real_login_failure_during_source_export_is_recorded(client,monkeypatch):
    task,current=built_task(client,monkeypatch);tid=task['id'];env_id=task['environment_id']
    env=live_env(env_id);initial_token=main.store.secret(env_id,'console_token')
    handler,calls=handler_for(tid,current,fail_login=True)
    transport_client(monkeypatch,dify,handler)
    response=client.post(f"/api/tasks/{tid}/import",json={'revision':task['revision']})
    assert response.status_code==502,response.text
    assert paths(calls)==['/console/api/login']
    saved=main.get_task(tid);run=saved['runs'][-1]
    assert saved['dify_app_id'] is None
    assert run['status']=='failed' and run.get('outcome_unknown') is not True
    assert '导入前无法核对源 Dify 编辑草稿' in run['error']
    saved_env=main.store.get('environment',env_id)
    assert saved_env.get('console_login_blocked') is True and saved_env.get('console_failure_id')
    assert main.store.secret(env_id,'console_token')==initial_token
