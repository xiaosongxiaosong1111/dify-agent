import httpx
import pytest
from test_api import client, approved, create_env
from app import main
from app import configuration_proposals as module

@pytest.fixture(autouse=True)
def forbid_type_change_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('配置类型差异测试不得访问真实 HTTP 或调用真实模型')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main.DifyClient, 'request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)

RULES=[{'name':'temperature','type':'float','min':0,'max':1},{'name':'max_tokens','type':'int','min':1,'max':4096},{'name':'thinking','type':'boolean','required':False}]
class Adapter:
 def __init__(self,*a):pass
 async def models(self,kind):return {'data':[{'provider':'test/provider','models':[{'model':'test-model','status':'active','model_properties':{'mode':'chat'}}]}]}
 async def model_parameters(self,*a):return {'data':RULES}
 async def console_datasets(self,page,limit):return {'data':[{'id':'kb_readable','name':'产品说明','document_count':2}], 'has_more':False}

def prepared(client,monkeypatch):
    env=create_env(client);t=approved(client,env_id=env['id']);monkeypatch.setattr(module,'DifyClient',Adapter)
    r=client.post(f"/api/tasks/{t['id']}/configuration-proposal/resources",json={'revision':t['revision']});assert r.status_code==200,r.text
    return t

def candidate(**patch):
    return {'schema_version':1,'configuration':patch,'reasons':[{'field':k,'reason':'按测试说明拟议，需用户检查。','experience':'输出变化，待验证。','cost':'依用量计费，单价未知。','manual_work':'核对样例。'} for k in patch],'open_issues':[],'notes':'只是技术配置候选，不是业务或真实资源验证。'}

def save(t,c):
    checked=main.configuration_proposals.validate(t,c);assert checked['valid'],checked
    main.configuration_proposals.save(t,c)

def proposal_state(client,t):return client.get(f"/api/tasks/{t['id']}/configuration-proposal").json()

def adopt(client,t):
    s=proposal_state(client,t);r=s['record']
    return client.post(f"/api/tasks/{t['id']}/configuration-proposal/adopt",json={'revision':t['revision'],'proposal_id':r['id'],'proposal_token':r['proposal_token'],'acknowledge_changes':True})

def patch_config(client,t,config):
    r=client.patch(f"/api/tasks/{t['id']}",json={'configuration':config,'expected_revision':t['revision']})
    assert r.status_code==200,r.text
    return r.json()

def test_patch_distinguishes_boolean_zero_and_false(client):
    t=approved(client);assert t['configuration_confirmed'] and t['requirements_confirmed']
    t=patch_config(client,t,{'model_parameters':{'thinking':0}})
    assert t['configuration']['model_parameters']=={'thinking':0} and type(t['configuration']['model_parameters']['thinking']) is int
    assert t['requirements_confirmed'] and not t['configuration_confirmed']
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'thinking':False}})
    assert t['revision']==revision+1
    assert t['configuration']['model_parameters']['thinking'] is False
    assert t['requirements_confirmed'] and not t['configuration_confirmed']
    assert main.get_task(t['id'])['configuration']['model_parameters']['thinking'] is False
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'thinking':False}})
    assert t['revision']==revision

def test_patch_distinguishes_boolean_one_and_true_and_combined_update(client):
    t=approved(client)
    t=patch_config(client,t,{'model_parameters':{'thinking':1}})
    assert t['configuration']['model_parameters']['thinking']==1 and type(t['configuration']['model_parameters']['thinking']) is int
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'thinking':True},'temperature':0.5})
    assert t['revision']==revision+1
    assert t['configuration']['model_parameters']['thinking'] is True
    assert t['configuration']['temperature']==0.5
    assert t['requirements_confirmed'] and not t['configuration_confirmed']

def test_patch_reverse_boolean_to_number_and_numeric_equivalence(client):
    t=approved(client)
    t=patch_config(client,t,{'model_parameters':{'thinking':False}})
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'thinking':0}})
    assert t['revision']==revision+1
    assert t['configuration']['model_parameters']['thinking']==0 and type(t['configuration']['model_parameters']['thinking']) is int
    assert t['requirements_confirmed'] and not t['configuration_confirmed']
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'thinking':0.0}})
    assert t['revision']==revision
    assert type(t['configuration']['model_parameters']['thinking']) is int
    t=patch_config(client,t,{'model_parameters':{'thinking':1}})
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'thinking':True}})
    assert t['revision']==revision+1 and t['configuration']['model_parameters']['thinking'] is True
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'thinking':False}})
    assert t['revision']==revision+1 and t['configuration']['model_parameters']['thinking'] is False

def test_patch_keeps_object_unordered_and_list_ordered(client):
    t=approved(client)
    t=patch_config(client,t,{'model_parameters':{'alpha':1,'beta':2}})
    revision=t['revision']
    t=patch_config(client,t,{'model_parameters':{'beta':2,'alpha':1}})
    assert t['revision']==revision
    revision=t['revision']
    t=patch_config(client,t,{'suggested_questions':['问题一','问题二']})
    assert t['revision']==revision+1
    revision=t['revision']
    t=patch_config(client,t,{'suggested_questions':['问题二','问题一']})
    assert t['revision']==revision+1
    assert t['configuration']['suggested_questions']==['问题二','问题一']

def test_proposal_zero_to_false_is_changed_adoptable_and_invalidates_confirmation(client,monkeypatch):
    t=prepared(client,monkeypatch)
    t=patch_config(client,t,{'model_parameters':{'thinking':0}})
    r=client.post(f"/api/tasks/{t['id']}/confirm",json={'kind':'configuration','revision':t['revision']})
    assert r.status_code==200,r.text
    t=r.json();assert t['configuration_confirmed'] and t['requirements_confirmed']
    save(t,candidate(model_parameters={'thinking':False}))
    s=proposal_state(client,t)
    assert s['can_adopt'] and len(s['diffs'])==1
    diff=s['diffs'][0]
    assert diff['field']=='model_parameters' and diff['before']=={'thinking':0} and diff['after']=={'thinking':False} and diff['changed'] is True
    r=adopt(client,t)
    assert r.status_code==200,r.text
    t2=r.json()
    assert t2['revision']==t['revision']+1
    assert t2['requirements_confirmed'] and not t2['configuration_confirmed']
    assert t2['configuration']['model_parameters']['thinking'] is False
    assert adopt(client,t2).status_code==409
    assert proposal_state(client,t2)['record']['status']=='adopted'

def test_proposal_one_to_true_with_temperature_reports_both_changed(client,monkeypatch):
    t=prepared(client,monkeypatch)
    t=patch_config(client,t,{'model_parameters':{'thinking':1}})
    save(t,candidate(model_parameters={'thinking':True},temperature=0.3))
    s=proposal_state(client,t)
    diffs={d['field']:d for d in s['diffs']}
    assert s['can_adopt']
    assert diffs['model_parameters']['before']=={'thinking':1} and diffs['model_parameters']['after']=={'thinking':True}
    assert diffs['model_parameters']['changed'] is True
    assert diffs['temperature']['before']==0.2 and diffs['temperature']['after']==0.3 and diffs['temperature']['changed'] is True
    r=adopt(client,t)
    assert r.status_code==200,r.text
    t2=r.json()
    assert t2['revision']==t['revision']+1
    assert t2['requirements_confirmed'] and not t2['configuration_confirmed']
    assert t2['configuration']['model_parameters']['thinking'] is True
    assert t2['configuration']['temperature']==0.3

def test_proposal_control_unchanged_values_numbers_and_rule_validation(client,monkeypatch):
    t=prepared(client,monkeypatch)
    t=patch_config(client,t,{'model_parameters':{'thinking':False}})
    save(t,candidate(model_parameters={'thinking':False}))
    s=proposal_state(client,t)
    assert s['diffs'][0]['changed'] is False and not s['can_adopt']
    assert adopt(client,t).status_code==409
    t2=prepared(client,monkeypatch)
    t2=patch_config(client,t2,{'model_parameters':{'thinking':False},'temperature':0})
    save(t2,candidate(model_parameters={'thinking':False},temperature=0.0))
    s2=proposal_state(client,t2)
    assert all(d['changed'] is False for d in s2['diffs']) and not s2['can_adopt']
    checked=main.configuration_proposals.validate(t2,candidate(model_parameters={'thinking':0}))
    assert not checked['valid']
