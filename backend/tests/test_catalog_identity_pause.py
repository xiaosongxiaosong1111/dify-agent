import base64,copy
import httpx,pytest
from test_api import client,approved,create_env
from test_task_budget import provider
from test_transports import transport_client
from app import dify,main
from app import configuration_proposals as module
from app.console_reauth import EMAIL,PASSWORD,BINDING

@pytest.fixture(autouse=True)
def forbid_catalog_external_calls(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('目录身份与暂停隔离检查不得访问真实 HTTP 或调用真实模型')
    monkeypatch.setattr(httpx.HTTPTransport,'handle_request',forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',forbidden)
    monkeypatch.setattr(main,'call_model',forbidden)

RULES=[{'name':'temperature','type':'float','min':0,'max':1},{'name':'max_tokens','type':'int','min':1,'max':4096},{'name':'thinking','type':'boolean','required':False}]

class Adapter:
    calls=[]
    def __init__(self,*a):pass
    async def models(self,kind):
        self.calls.append('models');return {'data':[{'provider':'test/provider','models':[{'model':'test-model','status':'active','model_properties':{'mode':'chat'}}]}]}
    async def model_parameters(self,*a):self.calls.append('parameters');return {'data':RULES}
    async def console_datasets(self,page,limit):
        self.calls.append('datasets');return {'data':[{'id':'kb_readable','name':'产品说明','document_count':2}],'has_more':False}

def candidate(**patch):
    patch=patch or {'temperature':.3,'max_tokens':1024}
    return {'schema_version':1,'configuration':patch,'reasons':[{'field':k,'reason':'按测试说明拟议，需用户检查。','experience':'输出变化，待验证。','cost':'依用量计费，单价未知。','manual_work':'核对样例。'} for k in patch],'open_issues':[],'notes':'只是技术配置候选，不是业务或真实资源验证。'}
def save(task,value):
    assert main.configuration_proposals.validate(task,value)['valid']
    main.configuration_proposals.save(task,value)
def state(client,task):return client.get(f"/api/tasks/{task['id']}/configuration-proposal").json()
def adopt(client,task,**kw):
    s=state(client,task);r=s['record']
    return client.post(f"/api/tasks/{task['id']}/configuration-proposal/adopt",json={'revision':task['revision'],'proposal_id':r['id'],'proposal_token':r['proposal_token'],'acknowledge_changes':True,**kw})
def discover(client,task):return client.post(f"/api/tasks/{task['id']}/configuration-proposal/resources",json={'revision':task['revision']})
def expired():
    payload=base64.urlsafe_b64encode(b'{"exp":1}').decode().rstrip('=')
    return 'eyJ0eXAiOiJKV1QifQ.'+payload+'.c2ln'

def test_same_page_duplicate_dataset_id_conflicts_without_echo_and_keeps_snapshot(client,monkeypatch):
    task=approved(client,env_id=create_env(client)['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    old=state(client,task)['snapshot']
    pages=[]
    class Duplicate(Adapter):
        async def console_datasets(self,page,limit):
            pages.append(page)
            return {'data':[{'id':'kb-dup-secret-id','name':'PRIVATE-NAME-ONE','document_count':1},
                            {'id':'kb-dup-secret-id','name':'PRIVATE-NAME-TWO','document_count':1}],'has_more':True}
    monkeypatch.setattr(module,'DifyClient',Duplicate)
    response=discover(client,task)
    assert response.status_code==409
    assert pages==[1]
    assert 'kb-dup-secret-id' not in response.text and 'PRIVATE-NAME' not in response.text
    current=state(client,task)
    assert current['snapshot']==old and current['snapshot']['datasets'][0]['id']=='kb_readable'
    assert current['discovery']['status']=='interrupted' and not main.configuration_proposals.busy(task['id'])

def test_cross_page_duplicate_dataset_id_stops_paging_and_preserves_partial_rows(client,monkeypatch):
    task=approved(client,env_id=create_env(client)['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    old=state(client,task)['snapshot']
    pages=[]
    class DuplicateAcrossPages(Adapter):
        async def console_datasets(self,page,limit):
            pages.append(page)
            if page==1:return {'data':[{'id':'kb_shared','name':'业务资料','document_count':2}],'has_more':True}
            if page==2:return {'data':[{'id':'kb_new_partial','name':'新目录','document_count':1},
                                        {'id':'kb_shared','name':'业务资料','document_count':2}],'has_more':True}
            return {'data':[{'id':'kb_third','name':'第三页'}],'has_more':False}
    monkeypatch.setattr(module,'DifyClient',DuplicateAcrossPages)
    response=discover(client,task)
    assert response.status_code==409 and pages==[1,2]
    assert 'kb_shared' not in response.text and 'kb_new_partial' not in response.text and '业务资料' not in response.text
    current=state(client,task)
    assert current['snapshot']==old and current['discovery']['status']=='interrupted'
    assert not main.configuration_proposals.busy(task['id'])

def test_same_name_different_dataset_ids_are_legally_selectable(client,monkeypatch):
    task=approved(client,env_id=create_env(client)['id'])
    class SameName(Adapter):
        async def console_datasets(self,page,limit):
            return {'data':[{'id':'kb_a','name':'业务资料','document_count':1},
                            {'id':'kb_b','name':'业务资料','document_count':2}],'has_more':False}
    monkeypatch.setattr(module,'DifyClient',SameName)
    response=discover(client,task)
    assert response.status_code==200,response.text
    assert [row['id'] for row in response.json()['snapshot']['datasets']]==['kb_a','kb_b']
    assert main.configuration_proposals.validate(task,candidate(dataset_ids=['kb_a','kb_b']))['valid']

def test_old_snapshot_with_duplicate_ids_is_not_current_and_cannot_generate_or_adopt(client,monkeypatch):
    task=approved(client,env_id=create_env(client)['id'])
    p=provider(client)
    task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'assistant_provider_id':p['id']}}).json()
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    save(task,candidate())
    snap=main.configuration_proposals.snapshot(task['id'])
    snap['datasets']=[copy.deepcopy(snap['datasets'][0]),copy.deepcopy(snap['datasets'][0])]
    main.store.put('configuration_resources',task['id'],snap)
    current=state(client,task)
    assert not current['snapshot_current'] and not current['can_adopt']
    assert len(current['snapshot']['datasets'])==2
    checked=main.configuration_proposals.validate(task,candidate())
    assert not checked['valid'] and any('配置依据' in item for item in checked['errors'])
    called=[]
    async def forbidden_model(*args,**kwargs):
        called.append(True);return '{}',{}
    monkeypatch.setattr(main,'call_model',forbidden_model)
    response=client.post(f"/api/tasks/{task['id']}/configuration-proposal/generate",json={'revision':task['revision']})
    assert response.status_code==422 and not called
    assert adopt(client,task).status_code==409
    final=state(client,task)
    assert final['record']['status']=='proposed' and final['snapshot']==snap
    assert main.store.get('configuration_resources',task['id'])==snap

def test_adopted_record_and_history_remain_when_old_snapshot_has_duplicate_ids(client,monkeypatch):
    task=approved(client,env_id=create_env(client)['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    save(task,candidate())
    response=adopt(client,task)
    assert response.status_code==200,response.text
    applied=response.json()
    before=state(client,applied)
    snap=main.configuration_proposals.snapshot(task['id'])
    snap['datasets']=[copy.deepcopy(snap['datasets'][0]),copy.deepcopy(snap['datasets'][0])]
    main.store.put('configuration_resources',task['id'],snap)
    after=state(client,applied)
    assert not after['snapshot_current'] and not after['can_adopt']
    assert after['record']==before['record'] and after['record']['status']=='adopted'
    assert after['history']==before['history']
    assert main.store.get('configuration_resources',task['id'])==snap
    assert adopt(client,applied).status_code==409

MODELS={'data':[{'provider':'test/provider','models':[{'model':'test-model','status':'active','model_properties':{'mode':'chat'}}]}]}
DATASETS={'data':[{'id':'kb_1','name':'资料','document_count':2}],'has_more':False}
MODELS_PATH='/console/api/workspaces/current/models/model-types/llm'
PARAMETERS_PATH='/console/api/workspaces/current/model-providers/test/provider/models/parameter-rules'

def real_environment(client,token=None):
    created=create_env(client);env_id=created['id']
    env=dict(main.store.get('environment',env_id))
    env['version']='1.17.1'
    env['console_workspace_id']='workspace-test'
    env[BINDING]={'base_url':env['base_url'],'version':'1.17.1','workspace_id':'workspace-test'}
    env['capabilities']={}
    env.pop('console_login_blocked',None);env.pop('console_failure_id',None)
    main.store.put_with_secrets('environment',env_id,env,{EMAIL:'user@test.local',PASSWORD:'PASSWORD-PRIVATE','console_token':expired() if token is None else token,'csrf_token':'old-csrf'})
    return main.store.get('environment',env_id)

def login_ok_response():
    response=httpx.Response(200,json={'result':'success'},headers=[('set-cookie','access_token=new-access; Path=/'),('set-cookie','csrf_token=new-csrf; Path=/')])
    response.request=httpx.Request('POST','https://dify.example/console/api/login')
    return response

def make_handler(*,pause_at=None,task_id=None,reject_old_token=None,fail_login=False):
    calls=[]
    def handler(request):
        path=request.url.path
        calls.append((request.method,path))
        if path=='/console/api/login':
            if pause_at=='login':main.pause(task_id)
            if fail_login:return httpx.Response(401,json={'result':'fail'})
            return login_ok_response()
        if path=='/console/api/apps':
            if pause_at=='probe':main.pause(task_id)
            return httpx.Response(200,json={'data':[]})
        if path=='/console/api/workspaces/current/summary':
            if pause_at=='workspace':main.pause(task_id)
            return httpx.Response(200,json={'id':'workspace-test'})
        if path==MODELS_PATH:
            if reject_old_token is not None and request.headers.get('authorization')=='Bearer '+reject_old_token:
                if pause_at=='401':main.pause(task_id)
                return httpx.Response(401,json={'error':'expired'})
            return httpx.Response(200,json=MODELS)
        if path==PARAMETERS_PATH:return httpx.Response(200,json={'data':RULES})
        if path=='/console/api/datasets':return httpx.Response(200,json=DATASETS)
        return httpx.Response(404,json={'error':'unexpected'})
    return handler,calls

@pytest.mark.parametrize('stage,expected',[
    ('login',['/console/api/login']),
    ('probe',['/console/api/login','/console/api/apps']),
    ('workspace',['/console/api/login','/console/api/apps','/console/api/workspaces/current/summary']),
])
def test_pause_during_reauth_stops_next_request_and_keeps_snapshot_and_busy(client,monkeypatch,stage,expected):
    env=real_environment(client)
    task=approved(client,env_id=env['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    old=state(client,task)['snapshot']
    before=main.get_task(task['id'])
    initial_generation=before.get('pause_generation',0)
    initial_token=main.store.secret(env['id'],'console_token')
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    handler,calls=make_handler(pause_at=stage,task_id=task['id'])
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==409
    assert [path for method,path in calls]==expected
    current=state(client,task)
    assert current['snapshot']==old and current['discovery']['status']=='interrupted'
    assert not main.configuration_proposals.busy(task['id'])
    after=main.get_task(task['id'])
    assert after['status']=='paused' and 'pause_generation' in after
    assert after['pause_generation']==initial_generation+1
    assert after['revision']==before['revision'] and after['configuration']==before['configuration']
    saved=main.store.get('environment',env['id'])
    assert saved.get('console_checked_at')==env.get('console_checked_at')
    assert main.store.secret(env['id'],'console_token')==initial_token

def test_pause_on_late_401_does_not_start_login_or_reauth(client,monkeypatch):
    env=real_environment(client,token='old-access')
    task=approved(client,env_id=env['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    old=state(client,task)['snapshot']
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    handler,calls=make_handler(pause_at='401',task_id=task['id'],reject_old_token='old-access')
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==409
    assert [path for method,path in calls]==[MODELS_PATH]
    assert state(client,task)['snapshot']==old and not main.configuration_proposals.busy(task['id'])
    assert main.store.secret(env['id'],'console_token')=='old-access'

def test_pause_during_401_workspace_check_stops_reread_before_commit(client,monkeypatch):
    env=real_environment(client,token='old-access')
    task=approved(client,env_id=env['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    old=state(client,task)['snapshot']
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    handler,calls=make_handler(pause_at='workspace',task_id=task['id'],reject_old_token='old-access')
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==409
    assert [path for method,path in calls]==[MODELS_PATH,'/console/api/login','/console/api/apps','/console/api/workspaces/current/summary']
    assert state(client,task)['snapshot']==old and not main.configuration_proposals.busy(task['id'])
    assert main.store.secret(env['id'],'console_token')=='old-access'
    assert main.store.get('environment',env['id']).get('console_checked_at')==env.get('console_checked_at')

def test_real_authentication_failure_still_uses_unified_record(client,monkeypatch):
    env=real_environment(client)
    initial_token=main.store.secret(env['id'],'console_token')
    task=approved(client,env_id=env['id'])
    handler,calls=make_handler(task_id=task['id'],fail_login=True)
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==200
    body=response.json()
    assert body['snapshot']['errors'] and not body['snapshot']['datasets']
    assert [path for method,path in calls]==['/console/api/login']
    current=main.store.get('environment',env['id'])
    assert current.get('console_login_blocked') is True and current.get('console_failure_id')
    assert main.store.secret(env['id'],'console_token')==initial_token
    assert main.configuration_proposals.snapshot(task['id'])==body['snapshot']
    assert not main.configuration_proposals.busy(task['id'])

def test_explicit_discovery_after_already_paused_task_succeeds(client,monkeypatch):
    env=real_environment(client)
    task=approved(client,env_id=env['id'])
    main.pause(task['id'])
    paused=main.get_task(task['id'])
    handler,calls=make_handler(task_id=task['id'])
    transport_client(monkeypatch,dify,handler)
    response=discover(client,paused)
    assert response.status_code==200,response.text
    body=response.json()
    assert body['snapshot_current'] and body['snapshot']['datasets'][0]['id']=='kb_1'
    assert body['discovery']['status']=='succeeded' and not main.configuration_proposals.busy(task['id'])
    assert main.get_task(task['id'])['pause_generation']==paused['pause_generation']
    assert [path for method,path in calls]==['/console/api/login','/console/api/apps','/console/api/workspaces/current/summary',MODELS_PATH,PARAMETERS_PATH,'/console/api/datasets']

def test_normal_expired_token_renews_once_and_reads_catalog(client,monkeypatch):
    env=real_environment(client)
    task=approved(client,env_id=env['id'])
    handler,calls=make_handler(task_id=task['id'])
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==200,response.text
    body=response.json();snap=body['snapshot']
    assert body['snapshot_current']
    assert snap['models'][0]['rules_status']=='observed'
    assert snap['datasets']==[{'id':'kb_1','name':'资料','document_count':2}]
    assert snap['errors']==[]
    assert [path for method,path in calls]==['/console/api/login','/console/api/apps','/console/api/workspaces/current/summary',MODELS_PATH,PARAMETERS_PATH,'/console/api/datasets']
    assert main.store.secret(env['id'],'console_token')=='new-access'
    assert body['discovery']['status']=='succeeded' and not main.configuration_proposals.busy(task['id'])
