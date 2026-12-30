import base64,copy
import httpx,pytest
from test_api import client
from test_dsl_roundtrip import prepared,APP
from test_transports import transport_client
from app import dify,main
from app.console_reauth import EMAIL,PASSWORD,BINDING
from app.run_diagnostics import binding

REMOTE='5b66dc55-cce6-4457-bd4b-8f48ecdfc1bd'


def expired():
    payload=base64.urlsafe_b64encode(b'{"exp":1}').decode().rstrip('=')
    return 'eyJ0eXAiOiJKV1QifQ.'+payload+'.c2ln'


def recorded(client,*,login=False,token='admin-token',status='failed'):
    task,_=prepared(client);env_id=task['environment_id']
    env=main.store.get('environment',env_id)
    if login:
        env=dict(env);env['version']='1.17.1';env['console_workspace_id']='workspace-test'
        env[BINDING]={'base_url':env['base_url'],'version':'1.17.1','workspace_id':'workspace-test'}
        env['capabilities']={};env.pop('console_login_blocked',None);env.pop('console_failure_id',None)
        main.store.put_with_secrets('environment',env_id,env,{EMAIL:'user@test.local',PASSWORD:'PASSWORD-PRIVATE','console_token':token,'csrf_token':'old-csrf'})
    else:
        main.store.set_secret(env_id,'console_token',token)
    env=main.store.get('environment',env_id)
    run={'id':'failed-run','kind':'run','revision':task['revision'],'environment_id':env['id'],'environment_binding':binding(env),'app_type':'workflow','app_id':APP,'status':status,'error':'实际工作流未成功执行','result':{'workflow_run_id':REMOTE,'data':{'id':REMOTE,'status':'failed','error':'SyntaxError: invalid syntax, line 2'}}}
    task['runs'].append(run);main.save_task(task);return task,run


def diagnose(client,task,remote=False,**payload):
    return client.post(f"/api/tasks/{task['id']}/runs/failed-run/diagnose",json={'revision':task['revision'],'read_remote':remote,**payload})


def detail_response():
    return httpx.Response(200,json={'id':REMOTE,'status':'failed','error':'error'})


def trace_response():
    return httpx.Response(200,json={'data':[{'id':'execution','node_id':'code','node_type':'code','title':'代码','status':'failed','error':'SyntaxError: invalid syntax'}]})


def login_ok_response():
    response=httpx.Response(200,json={'result':'success'},headers=[('set-cookie','access_token=new-access; Path=/'),('set-cookie','csrf_token=new-csrf; Path=/')])
    response.request=httpx.Request('POST','http://dify.test/console/api/login')
    return response


def transport(monkeypatch,handler):
    calls=[]
    def wrapped(request):
        calls.append((request.method,request.url.path))
        return handler(request)
    transport_client(monkeypatch,dify,wrapped)
    return calls


@pytest.mark.parametrize('stage',['detail','node'])
def test_new_pause_during_collection_stops_following_requests_and_returns_local_paused(client,monkeypatch,stage):
    task,run=recorded(client);before=copy.deepcopy(run)
    def handler(request):
        path=request.url.path
        if path.endswith('/node-executions'):
            if stage=='node':main.pause(task['id'])
            return trace_response()
        if stage=='detail':main.pause(task['id'])
        return detail_response()
    calls=transport(monkeypatch,handler)
    response=diagnose(client,task,True)
    assert response.status_code==200,response.text
    report=response.json()
    assert report['trace_state']=='paused' and report['trace_error']
    assert '无法取消' in report['trace_error'] and report['pause_reason']=='task_paused_during_diagnosis'
    assert report['pause_stage'].startswith('run_detail' if stage=='detail' else 'node_executions')
    assert report['diagnostic_request_started_at'] and report['paused_observed_at']
    assert report['diagnostic_request_started_at']<=report['paused_observed_at']
    assert report['remote_status'] is None and report['nodes']==[] and report['node_count']==0 and report['truncated'] is False
    assert 'remote_id_resolution' not in report and report['findings'][0]['category']=='code_syntax'
    assert len(calls)==(1 if stage=='detail' else 2)
    assert all(method=='GET' and APP in path for method,path in calls)
    current=main.get_task(task['id']);saved=current['runs'][-1]
    assert current['status']=='paused' and len(saved['diagnostics'])==1
    assert {k:v for k,v in saved.items() if k!='diagnostics'}==before


def test_no_pause_reads_normally(client,monkeypatch):
    task,_=recorded(client)
    def handler(request):
        if request.url.path.endswith('/node-executions'):return trace_response()
        return detail_response()
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='read' and report['remote_status']=='failed' and report['node_count']==1
    assert report['findings'][0]['node_id']=='code' and 'pause_stage' not in report
    assert len(calls)==2
    saved=main.get_task(task['id'])['runs'][-1]
    assert len(saved['diagnostics'])==1 and saved['diagnostics'][0]['trace_state']=='read'


def test_already_paused_task_can_start_and_finish_remote_diagnosis(client,monkeypatch):
    task,_=recorded(client);main.pause(task['id'])
    def handler(request):
        if request.url.path.endswith('/node-executions'):return trace_response()
        return detail_response()
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='read' and report['remote_status']=='failed' and len(calls)==2
    assert main.get_task(task['id'])['status']=='paused'
    local=diagnose(client,task,False).json()
    assert local['trace_state']=='local_only' and local['findings'][0]['category']=='code_syntax'


def test_pause_does_not_bypass_source_validation(client,monkeypatch):
    task,_=recorded(client)
    def handler(request):
        main.pause(task['id'])
        current=main.get_task(task['id']);current['revision']+=1;main.save_task(current)
        return detail_response()
    calls=transport(monkeypatch,handler)
    response=diagnose(client,task,True)
    assert response.status_code==409 and len(calls)==1
    assert not main.get_task(task['id'])['runs'][-1].get('diagnostics')


def test_pause_generation_change_still_blocks_after_status_recovers(client,monkeypatch):
    task,_=recorded(client);original_status=main.get_task(task['id'])['status']
    def handler(request):
        if request.url.path.endswith('/node-executions'):return trace_response()
        main.pause(task['id'])
        current=main.get_task(task['id']);current['status']=original_status;main.save_task(current)
        return detail_response()
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and report['pause_stage'].startswith('run_detail')
    assert len(calls)==1
    current=main.get_task(task['id'])
    assert current['status']==original_status and len(current['runs'][-1]['diagnostics'])==1
    assert current['runs'][-1]['diagnostics'][0]['trace_state']=='paused'


def test_remote_error_without_pause_remains_read_failed(client,monkeypatch):
    task,_=recorded(client)
    calls=transport(monkeypatch,lambda request:httpx.Response(500,json={'error':'PRIVATE-ERROR'}))
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='read_failed' and 'PRIVATE-ERROR' not in str(report)
    assert len(calls)==1


def test_pause_beats_late_remote_error_and_discards_content(client,monkeypatch):
    task,_=recorded(client)
    def handler(request):
        main.pause(task['id']);return httpx.Response(500,json={'error':'PRIVATE-ERROR'})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and 'PRIVATE-ERROR' not in str(report)
    assert report['pause_stage'].startswith('run_detail') and len(calls)==1


def test_late_401_after_pause_does_not_trigger_login_or_retry(client,monkeypatch):
    task,_=recorded(client,login=True,token='rejected-access')
    def handler(request):
        if request.method=='POST' and request.url.path.endswith('/console/api/login'):
            return httpx.Response(200,json={'result':'success'})
        main.pause(task['id']);return httpx.Response(401,json={'error':'PRIVATE'})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and 'PRIVATE' not in str(report)
    assert len(calls)==1 and calls[0][0]=='GET' and calls[0][1].endswith('/workflow-runs/'+REMOTE)
    env=main.store.get('environment',task['environment_id'])
    assert not env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')=='rejected-access'


def test_pause_during_successful_automatic_login_stops_probe_workspace_and_original_retry(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        if request.method=='POST' and request.url.path.endswith('/console/api/login'):
            main.pause(task['id']);return login_ok_response()
        return httpx.Response(200,json={})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and report['pause_stage'].startswith('run_detail')
    assert calls==[('POST','/console/api/login')]
    env=main.store.get('environment',task['environment_id'])
    assert not env.get('console_login_blocked')
    assert main.store.secret(env['id'],'console_token')==expired()


def test_pause_during_workspace_probe_stops_retry_and_credential_commit(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    async def fake_login(self,email,password):return {'console_token':'new-access','csrf_token':'new-csrf'}
    monkeypatch.setattr(dify.DifyClient,'login',fake_login)
    def handler(request):
        assert request.url.path.endswith('/console/api/workspaces/current/summary')
        main.pause(task['id']);return httpx.Response(200,json={'id':'workspace-test'})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and report['pause_stage'].startswith('run_detail:reauth')
    assert len(calls)==1 and calls[0][1].endswith('/workspaces/current/summary')
    env=main.store.get('environment',task['environment_id'])
    assert not env.get('console_login_blocked')
    assert main.store.secret(env['id'],'console_token')==expired()


def test_pause_with_login_401_records_real_authentication_failure(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        assert request.method=='POST' and request.url.path.endswith('/console/api/login')
        main.pause(task['id']);return httpx.Response(401,json={'error':'PRIVATE'})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and 'PRIVATE' not in str(report)
    assert calls==[('POST','/console/api/login')]
    env=main.store.get('environment',task['environment_id'])
    assert env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')==expired()


def test_pause_with_login_probe_401_records_real_authentication_failure(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        path=request.url.path
        if request.method=='POST' and path.endswith('/console/api/login'):return login_ok_response()
        if path.endswith('/console/api/apps'):
            main.pause(task['id']);return httpx.Response(401,json={'error':'PRIVATE'})
        return httpx.Response(500,json={})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and 'PRIVATE' not in str(report)
    assert len(calls)==2 and calls[0][1].endswith('/console/api/login') and calls[1][1].endswith('/console/api/apps')
    env=main.store.get('environment',task['environment_id'])
    assert env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')==expired()


def test_pause_with_workspace_401_records_real_authentication_failure(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    async def fake_login(self,email,password):return {'console_token':'new-access','csrf_token':'new-csrf'}
    monkeypatch.setattr(dify.DifyClient,'login',fake_login)
    def handler(request):
        assert request.url.path.endswith('/console/api/workspaces/current/summary')
        main.pause(task['id']);return httpx.Response(401,json={'error':'PRIVATE'})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and 'PRIVATE' not in str(report)
    assert len(calls)==1
    env=main.store.get('environment',task['environment_id'])
    assert env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')==expired()


def test_pause_with_workspace_mismatch_records_failure_without_committing(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        path=request.url.path
        if request.method=='POST' and path.endswith('/console/api/login'):return login_ok_response()
        if path.endswith('/console/api/apps'):return httpx.Response(200,json={'data':[]})
        if path.endswith('/workspaces/current/summary'):
            main.pause(task['id']);return httpx.Response(200,json={'id':'other-workspace'})
        return httpx.Response(500,json={})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused'
    assert len(calls)==3
    env=main.store.get('environment',task['environment_id'])
    assert env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')==expired()


def test_pause_with_login_timeout_keeps_recorded_failure(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        assert request.method=='POST' and request.url.path.endswith('/console/api/login')
        main.pause(task['id']);raise httpx.ReadTimeout('timeout',request=request)
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and calls==[('POST','/console/api/login')]
    env=main.store.get('environment',task['environment_id'])
    assert env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')==expired()


def test_pause_with_fresh_token_401_records_rejected_new_token(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        path=request.url.path
        if request.method=='POST' and path.endswith('/console/api/login'):return login_ok_response()
        if path.endswith('/console/api/apps'):return httpx.Response(200,json={'data':[]})
        if path.endswith('/workspaces/current/summary'):return httpx.Response(200,json={'id':'workspace-test'})
        if path.endswith('/workflow-runs/'+REMOTE):
            main.pause(task['id']);return httpx.Response(401,json={'error':'PRIVATE'})
        return httpx.Response(500,json={})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and 'PRIVATE' not in str(report)
    assert len(calls)==4 and calls[-1][1].endswith('/workflow-runs/'+REMOTE)
    env=main.store.get('environment',task['environment_id'])
    assert env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')=='new-access'


def test_pause_with_successful_fresh_token_get_does_not_record_auth_failure(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        path=request.url.path
        if request.method=='POST' and path.endswith('/console/api/login'):return login_ok_response()
        if path.endswith('/console/api/apps'):return httpx.Response(200,json={'data':[]})
        if path.endswith('/workspaces/current/summary'):return httpx.Response(200,json={'id':'workspace-test'})
        if path.endswith('/workflow-runs/'+REMOTE):
            main.pause(task['id']);return detail_response()
        return httpx.Response(500,json={})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and len(calls)==4
    assert all(not path.endswith('/node-executions') for _,path in calls)
    env=main.store.get('environment',task['environment_id'])
    assert not env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')=='new-access'


def test_pause_with_fresh_token_401_after_credential_change_preserves_old_connection(client,monkeypatch):
    task,_=recorded(client,login=True,token=expired())
    def handler(request):
        path=request.url.path
        if request.method=='POST' and path.endswith('/console/api/login'):return login_ok_response()
        if path.endswith('/console/api/apps'):return httpx.Response(200,json={'data':[]})
        if path.endswith('/workspaces/current/summary'):return httpx.Response(200,json={'id':'workspace-test'})
        if path.endswith('/workflow-runs/'+REMOTE):
            main.store.set_secret(task['environment_id'],'console_token','manual-token')
            main.pause(task['id']);return httpx.Response(401,json={'error':'PRIVATE'})
        return httpx.Response(500,json={})
    calls=transport(monkeypatch,handler)
    report=diagnose(client,task,True).json()
    assert report['trace_state']=='paused' and 'PRIVATE' not in str(report)
    assert len(calls)==4
    env=main.store.get('environment',task['environment_id'])
    assert not env.get('console_login_blocked') and main.store.secret(env['id'],'console_token')=='manual-token'
