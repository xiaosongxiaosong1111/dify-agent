import base64,copy
import httpx,pytest
from test_api import client,approved,create_env
from test_task_budget import provider
from test_transports import transport_client
from app import dify,main
from app import configuration_proposals as module
from app.console_reauth import EMAIL,PASSWORD,BINDING

@pytest.fixture(autouse=True)
def forbid_model_identity_external_calls(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('模型目录身份隔离检查不得访问真实 HTTP 或调用真实模型')
    monkeypatch.setattr(httpx.HTTPTransport,'handle_request',forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',forbidden)
    monkeypatch.setattr(main,'call_model',forbidden)

RULES=[{'name':'temperature','type':'float','min':0,'max':1},{'name':'max_tokens','type':'int','min':1,'max':4096},{'name':'thinking','type':'boolean','required':False}]
MODELS={'data':[{'provider':'test/provider','models':[{'model':'test-model','status':'active','model_properties':{'mode':'chat'}}]}]}
DATASETS={'data':[{'id':'kb_1','name':'资料','document_count':2}],'has_more':False}
MODELS_PATH='/console/api/workspaces/current/models/model-types/llm'

class Adapter:
    def __init__(self,*a):pass
    async def models(self,kind):
        return {'data':[{'provider':'test/provider','models':[{'model':'test-model','status':'active','model_properties':{'mode':'chat'}}]}]}
    async def model_parameters(self,*a):return {'data':RULES}
    async def console_datasets(self,page,limit):
        return {'data':[{'id':'kb_readable','name':'产品说明','document_count':2}],'has_more':False}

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

def make_handler(*,models_payload=None,parameters=None):
    calls=[];models_payload=MODELS if models_payload is None else models_payload;parameters={'data':RULES} if parameters is None else parameters
    def handler(request):
        path=request.url.path
        calls.append((request.method,path))
        if path=='/console/api/login':return login_ok_response()
        if path=='/console/api/apps':return httpx.Response(200,json={'data':[]})
        if path=='/console/api/workspaces/current/summary':return httpx.Response(200,json={'id':'workspace-test'})
        if path==MODELS_PATH:return httpx.Response(200,json=models_payload)
        if path.endswith('/models/parameter-rules'):return httpx.Response(200,json=parameters)
        if path=='/console/api/datasets':return httpx.Response(200,json=DATASETS)
        return httpx.Response(404,json={'error':'unexpected'})
    return handler,calls

def count(calls,path):return sum(1 for _,item in calls if item==path)
def count_suffix(calls,suffix):return sum(1 for _,item in calls if item.endswith(suffix))

def task_with_snapshot(client,monkeypatch):
    env=real_environment(client)
    task=approved(client,env_id=env['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    return task

DUP_RULE_STRICT=[{'name':'temperature','type':'float','min':0,'max':0.1},{'name':'temperature','type':'float','min':0,'max':1},{'name':'max_tokens','type':'int','min':1,'max':4096}]
DUP_RULE_LENIENT=[{'name':'temperature','type':'float','min':0,'max':1},{'name':'temperature','type':'float','min':0,'max':0.1},{'name':'max_tokens','type':'int','min':1,'max':4096}]
DUP_RULE_SAME=[{'name':'temperature','type':'float','min':0,'max':1},{'name':'temperature','type':'float','min':0,'max':1},{'name':'max_tokens','type':'int','min':1,'max':4096}]
DUP_RULE_XSS=[{'name':'<script>SECRET-XSS-RULE</script>','type':'float'},{'name':'<script>SECRET-XSS-RULE</script>','type':'float'}]

@pytest.mark.parametrize('case,models_payload,secrets',[
    ('same-group',{'data':[{'provider':'test/provider','models':[
        {'model':'MODEL-SECRET-SAME','status':'active','model_properties':{'mode':'chat'}},
        {'model':'MODEL-SECRET-SAME','status':'active','model_properties':{'mode':'chat'}}]}]},['MODEL-SECRET-SAME']),
    ('cross-group',{'data':[
        {'provider':'test/SECRET-CROSS','models':[{'model':'MODEL-SECRET-CROSS','status':'active','model_properties':{'mode':'chat'}}]},
        {'provider':'test/SECRET-CROSS','models':[{'model':'MODEL-SECRET-CROSS','status':'active','model_properties':{'mode':'chat'}}]}]},['SECRET-CROSS','MODEL-SECRET-CROSS']),
    ('active-disabled-conflict',{'data':[{'provider':'test/SECRET-CONFLICT','models':[
        {'model':'MODEL-SECRET-CONFLICT','status':'active','model_properties':{'mode':'chat'}},
        {'model':'MODEL-SECRET-CONFLICT','status':'disabled','model_properties':{'mode':'chat'}}]}]},['SECRET-CONFLICT','MODEL-SECRET-CONFLICT']),
    ('both-disabled-filtered',{'data':[{'provider':'test/SECRET-DISABLED','models':[
        {'model':'MODEL-SECRET-DISABLED','status':'disabled','model_properties':{'mode':'chat'}},
        {'model':'MODEL-SECRET-DISABLED','status':'disabled','model_properties':{'mode':'chat'}}]}]},['SECRET-DISABLED','MODEL-SECRET-DISABLED']),
    ('beyond-six',{'data':[{'provider':'test/SECRET-LATE','models':[
        {'model':f'visible-{i}','status':'active','model_properties':{'mode':'chat'}} for i in range(6)]+[
        {'model':'MODEL-SECRET-LATE','status':'active','model_properties':{'mode':'chat'}},
        {'model':'MODEL-SECRET-LATE','status':'disabled','model_properties':{'mode':'chat'}}]}]},['SECRET-LATE','MODEL-SECRET-LATE']),
    ('malicious-echo',{'data':[{'provider':'test/provider','models':[
        {'model':'<script>alert("SECRET-XSS-TOKEN")</script>','status':'active','model_properties':{'mode':'chat'}},
        {'model':'<script>alert("SECRET-XSS-TOKEN")</script>','status':'active','model_properties':{'mode':'chat'}}]}]},['SECRET-XSS-TOKEN','<script>']),
],ids=['same-group','cross-group','active-disabled-conflict','both-disabled-filtered','beyond-six','malicious-echo'])
def test_duplicate_provider_model_identity_stops_discovery_and_keeps_snapshot(client,monkeypatch,case,models_payload,secrets):
    task=task_with_snapshot(client,monkeypatch)
    old=state(client,task)['snapshot']
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    handler,calls=make_handler(models_payload=models_payload)
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==409,response.text
    for secret in secrets:assert secret not in response.text
    assert count(calls,MODELS_PATH)==1 and count_suffix(calls,'/models/parameter-rules')==0 and count(calls,'/console/api/datasets')==0
    current=state(client,task)
    assert current['snapshot']==old
    assert current['discovery']['status']=='interrupted' and not main.configuration_proposals.busy(task['id'])

@pytest.mark.parametrize('rules,secrets',[
    (DUP_RULE_STRICT,['temperature']),
    (DUP_RULE_LENIENT,['temperature']),
    (DUP_RULE_SAME,['temperature']),
    (DUP_RULE_XSS,['SECRET-XSS-RULE','<script>']),
],ids=['strict-first','lenient-first','identical-values','malicious-name'])
def test_duplicate_parameter_rule_name_stops_discovery_in_either_order(client,monkeypatch,rules,secrets):
    task=task_with_snapshot(client,monkeypatch)
    old=state(client,task)['snapshot']
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    handler,calls=make_handler(parameters={'data':rules})
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==409,response.text
    for secret in secrets:assert secret not in response.text
    assert count(calls,MODELS_PATH)==1 and count_suffix(calls,'/models/parameter-rules')==1 and count(calls,'/console/api/datasets')==0
    current=state(client,task)
    assert current['snapshot']==old
    assert current['discovery']['status']=='interrupted' and not main.configuration_proposals.busy(task['id'])

def test_different_providers_same_model_name_are_legal(client,monkeypatch):
    env=real_environment(client);task=approved(client,env_id=env['id'])
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    models_payload={'data':[
        {'provider':'test/provider','models':[{'model':'test-model','status':'active','model_properties':{'mode':'chat'}}]},
        {'provider':'other/provider','models':[{'model':'test-model','status':'active','model_properties':{'mode':'chat'}}]}]}
    handler,calls=make_handler(models_payload=models_payload)
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==200,response.text
    snap=response.json()['snapshot']
    assert {(row['provider'],row['model']) for row in snap['models']}=={('test/provider','test-model'),('other/provider','test-model')}
    assert all(row['rules_status']=='observed' for row in snap['models']) and not snap['errors']
    assert count_suffix(calls,'/models/parameter-rules')==2
    checked=main.configuration_proposals.validate(task,candidate(dify_model_provider='other/provider',dify_model='test-model',temperature=.3,max_tokens=1024,model_parameters={}))
    assert checked['valid'],checked

def test_different_models_sharing_parameter_names_are_legal(client,monkeypatch):
    env=real_environment(client);task=approved(client,env_id=env['id'])
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    models_payload={'data':[{'provider':'test/provider','models':[
        {'model':'model-a','status':'active','model_properties':{'mode':'chat'}},
        {'model':'model-b','status':'active','model_properties':{'mode':'chat'}}]}]}
    handler,calls=make_handler(models_payload=models_payload)
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==200,response.text
    snap=response.json()['snapshot']
    assert [row['model'] for row in snap['models']]==['model-a','model-b']
    assert [[rule['name'] for rule in row['rules']] for row in snap['models']]==[['temperature','max_tokens','thinking']]*2
    assert count_suffix(calls,'/models/parameter-rules')==2
    checked=main.configuration_proposals.validate(task,candidate(dify_model_provider='test/provider',dify_model='model-b',temperature=.3,max_tokens=1024,model_parameters={}))
    assert checked['valid'],checked

def test_case_distinct_model_names_are_not_normalized(client,monkeypatch):
    env=real_environment(client);task=approved(client,env_id=env['id'])
    monkeypatch.setattr(module,'DifyClient',dify.DifyClient)
    models_payload={'data':[{'provider':'test/provider','models':[
        {'model':'Case-Model','status':'active','model_properties':{'mode':'chat'}},
        {'model':'case-model','status':'active','model_properties':{'mode':'chat'}}]}]}
    handler,calls=make_handler(models_payload=models_payload)
    transport_client(monkeypatch,dify,handler)
    response=discover(client,task)
    assert response.status_code==200,response.text
    assert {row['model'] for row in response.json()['snapshot']['models']}=={'Case-Model','case-model'}

@pytest.mark.parametrize('kind',['duplicate-models','duplicate-rules','malicious-duplicate-rules'])
def test_old_ambiguous_snapshot_not_current_cannot_generate_or_adopt(client,monkeypatch,kind):
    task=approved(client,env_id=create_env(client)['id'])
    p=provider(client)
    task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'assistant_provider_id':p['id']}}).json()
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    save(task,candidate())
    snap=main.configuration_proposals.snapshot(task['id'])
    if kind=='duplicate-models':snap['models']=[copy.deepcopy(snap['models'][0]),copy.deepcopy(snap['models'][0])]
    elif kind=='duplicate-rules':snap['models'][0]['rules']=[copy.deepcopy(snap['models'][0]['rules'][0]),copy.deepcopy(snap['models'][0]['rules'][0])]
    else:snap['models'][0]['rules']=copy.deepcopy(DUP_RULE_XSS)
    main.store.put('configuration_resources',task['id'],snap)
    current=state(client,task)
    assert not current['snapshot_current'] and not current['can_adopt']
    assert current['record']['status']=='proposed'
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

def test_adopted_record_and_history_remain_when_old_snapshot_has_duplicate_models(client,monkeypatch):
    task=approved(client,env_id=create_env(client)['id'])
    monkeypatch.setattr(module,'DifyClient',Adapter)
    assert discover(client,task).status_code==200
    save(task,candidate())
    response=adopt(client,task)
    assert response.status_code==200,response.text
    applied=response.json();before=state(client,applied)
    snap=main.configuration_proposals.snapshot(task['id'])
    snap['models']=[copy.deepcopy(snap['models'][0]),copy.deepcopy(snap['models'][0])]
    main.store.put('configuration_resources',task['id'],snap)
    after=state(client,applied)
    assert not after['snapshot_current'] and not after['can_adopt']
    assert after['record']==before['record'] and after['record']['status']=='adopted'
    assert after['history']==before['history']
    assert main.store.get('configuration_resources',task['id'])==snap
    assert adopt(client,applied).status_code==409

@pytest.mark.parametrize('rules',[DUP_RULE_STRICT,DUP_RULE_LENIENT,DUP_RULE_SAME],ids=['strict-first','lenient-first','identical-values'])
def test_check_rules_rejects_duplicate_names_without_last_item_override(rules):
    with pytest.raises(ValueError) as error:
        module.check_rules({'temperature':.3,'max_tokens':1024},rules)
    assert 'temperature' not in str(error.value)
