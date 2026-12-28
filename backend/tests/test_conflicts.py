from test_api import restore_payload
import copy,json
import httpx
import pytest
from test_api import client,approved
from app import main
from app.conflicts import summary,validate_review,sources

@pytest.fixture(autouse=True)
def forbid_conflict_external_calls(monkeypatch):
 def forbidden(*args, **kwargs):
  pytest.fail('冲突隔离检查不得访问真实 HTTP 或调用真实模型')
 monkeypatch.setattr(httpx.HTTPTransport,'handle_request',forbidden)
 monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',forbidden)
 monkeypatch.setattr(main,'call_model',forbidden)

def prepared(client):
 task=approved(client)
 task=client.patch(f"/api/tasks/{task['id']}",json={'requirements':{'rules':'退款期限为 7 天；其他规则保留。','knowledge':'资料说退款期限为 30 天。'}}).json()
 return task

def review(task,count=1):
 rows=[]
 for i in range(count):
  rows.append({'id':'C'+str(i+1),'title':'退款期限分歧','sources':[{'kind':'requirement','id':'rules','quote':task['requirements']['rules']},{'kind':'requirement','id':'knowledge','quote':task['requirements']['knowledge']}],'question':'本次按什么规则处理退款？','recommended_option_id':'A','recommendation_reason':'请用户决定，不自动判真。','options':[{'id':'A','label':'保留 7 天规则','requirements_patch':{'rules':'退款期限为 7 天；其他规则保留。'},'experience':'采用 7 天窗口','cost':'无','manual_work':'需要核对资料'}, {'id':'B','label':'采用 30 天规则','requirements_patch':{'rules':'退款期限为 30 天；其他规则保留。'},'experience':'延长期限','cost':'可能增加退款成本，待核对','manual_work':'需更新资料'}]})
 return {'schema_version':1,'conflicts':rows,'notes':'仅检查提供的技术样例，不证明事实正确。'}

def save(client,task,value):
 return client.post(f"/api/tasks/{task['id']}/conflicts",json={'revision':task['revision'],'review':value})

def choose(client,task,**patch):
 state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 return client.post(f"/api/tasks/{task['id']}/conflicts/decide",json={'revision':task['revision'],'review_token':state['review_token'],'conflict_id':'C1','option_id':'B','acknowledge_review':True,'acknowledge_replacement':True,**patch})

def confirm(client,task,**patch):
 state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 return client.post(f"/api/tasks/{task['id']}/conflicts/confirm",json={'revision':task['revision'],'review_token':state['review_token'],'acknowledge_review':True,**patch})

def test_unresolved_conflicts_block_requirement_confirmation(client):
 task=prepared(client);value=save(client,task,review(task)).json()
 assert not value['requirements_confirmed'] and not value['configuration_confirmed'] and value['revision']==task['revision']+1
 assert confirm(client,value).status_code==422
 assert client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':value['revision'],'kind':'requirements'}).status_code==422
 for action in ('build','import','run'):assert client.post(f"/api/tasks/{task['id']}/{action}",json={'revision':value['revision']}).status_code==422

def test_explicit_choice_writes_exact_requirement_and_preserves_history(client):
 task=prepared(client);task['workflow_plan']={'schema_version':1,'nodes':[],'edges':[]};main.save_task(task)
 value=save(client,task,review(task)).json();response=choose(client,value);assert response.status_code==200,response.text
 updated=response.json();assert updated['requirements']['rules']=='退款期限为 30 天；其他规则保留。' and updated['plan_stale']
 assert not updated['requirements_confirmed'] and not updated['configuration_confirmed'] and not updated['artifact']
 decision=updated['conflict_decisions'][-1];assert decision['before']['rules']==task['requirements']['rules'] and decision['after']['rules']==updated['requirements']['rules']
 assert not summary(updated)['confirmed'] and confirm(client,updated).status_code==200
 assert client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':updated['revision'],'kind':'requirements'}).status_code==200
 report=client.get(f"/api/tasks/{task['id']}/report");assert '分歧与用户裁定' in report.text

@pytest.mark.parametrize('patch',[{'acknowledge_review':False},{'acknowledge_replacement':False},{'option_id':'invented'},{'review_token':'old'},{'revision':True},{'extra':'not-allowed'}])
def test_choice_requires_current_explicit_acknowledgements(client,patch):
 task=prepared(client);value=save(client,task,review(task)).json();response=choose(client,value,**patch);assert response.status_code in (409,422)
 assert main.get_task(task['id'])['requirements']['rules']==task['requirements']['rules']

@pytest.mark.parametrize('mutate',[
 lambda r:r['conflicts'][0]['sources'][0].update(quote='伪造来源'),
 lambda r:r['conflicts'][0]['sources'][0].update(kind='material',id='another-task'),
 lambda r:r['conflicts'][0].update(sources=[r['conflicts'][0]['sources'][0]]*2),
 lambda r:r['conflicts'][0].update(sources=[None,None]),
 lambda r:r['conflicts'][0].update(recommended_option_id='other'),
 lambda r:r['conflicts'][0]['options'][0].update(requirements_patch={'app_type':'agent'}),
 lambda r:r['conflicts'][0]['options'][0].update(requirements_patch={}),
 lambda r:r['conflicts'][0]['options'][0].update(cost=''),
 lambda r:r['conflicts'][0]['options'][1].update(id='A'),
 lambda r:r['conflicts'][0].update(options='bad'),
 lambda r:r['conflicts'][0].update(id=[]),
 lambda r:r.update(schema_version=True),
 lambda r:r.update(notes=''),
])
def test_invalid_or_fabricated_sources_options_and_impacts_are_rejected(client,mutate):
 task=prepared(client);candidate=review(task);mutate(candidate)
 assert save(client,task,candidate).status_code==422
 assert main.get_task(task['id'])['revision']==task['revision']

def test_cannot_silently_drop_unresolved_conflict(client):
 task=prepared(client);value=save(client,task,review(task,2)).json();candidate=review(task)
 assert save(client,value,candidate).status_code==422

def test_other_conflicts_need_recheck_after_changing_rule(client):
 task=prepared(client);value=save(client,task,review(task,2)).json();updated=choose(client,value).json()
 assert summary(updated)['stale'] and len(updated['conflict_review']['review']['conflicts'])==1
 assert choose(client,updated,conflict_id='C2').status_code==409
 refreshed=review(updated);refreshed['conflicts'][0]['id']='C2'
 assert save(client,updated,refreshed).status_code==200

def test_source_changes_and_restore_do_not_revive_old_confirmation(client):
 task=prepared(client);value=save(client,task,review(task,0)).json();assert confirm(client,value).status_code==200
 changed=client.patch(f"/api/tasks/{task['id']}",json={'requirements':{'rules':'新规则'}}).json();assert summary(changed)['stale']
 reverted=client.patch(f"/api/tasks/{task['id']}",json={'requirements':{'rules':task['requirements']['rules']}}).json();assert not summary(reverted)['confirmed']
 historical=next(v for v in reverted['versions'] if v.get('conflict_review') and v['conflict_review'].get('confirmation'))
 restored=client.post(f"/api/tasks/{task['id']}/restore",json=restore_payload(client, task['id'], historical['id'])).json();assert restored['conflict_enabled'] and not summary(restored)['confirmed']

def test_metadata_only_revision_does_not_create_review_loop(client):
 task=prepared(client);value=save(client,task,review(task,0)).json();assert confirm(client,value).status_code==200
 changed=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'temperature':.3}}).json();assert summary(changed)['confirmed'] and not summary(changed)['stale']

def test_confirmed_history_source_is_real_and_task_local(client):
 task=approved(client);assert sources(task)
 version=task['versions'][-1]
 # Only versions whose revision has a matching requirement confirmation count.
 text=version['requirements']['rules'];found=('version',version['id']+':rules') in sources(task)
 assert found==any(c.get('kind')=='requirements' and c.get('revision')==version['revision'] for c in task.get('confirmations',[]))
 task['versions'].append({'id':'fake-version','revision':999,'requirements':{'rules':'未确认草稿'}})
 assert ('version','fake-version:rules') not in sources(task)

def test_conflict_and_coverage_confirmations_can_both_reach_build(client):
 from test_coverage import items
 task=prepared(client);value=save(client,task,review(task,0)).json();assert confirm(client,value).status_code==200
 value=client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':value['revision'],'kind':'requirements'}).json()
 response=client.post(f"/api/tasks/{task['id']}/coverage",json={'revision':value['revision'],'items':items(value)});assert response.status_code==200,response.text
 value=response.json();assert summary(value)['confirmed']
 state=client.get(f"/api/tasks/{task['id']}/coverage").json();assert client.post(f"/api/tasks/{task['id']}/coverage/confirm",json={'revision':value['revision'],'review_token':state['review_token'],'acknowledge_review':True,'acknowledge_exclusions':False}).status_code==200
 assert client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':value['revision'],'kind':'configuration'}).status_code==200
 response=client.post(f"/api/tasks/{task['id']}/build",json={'revision':value['revision']});assert response.status_code==200,response.text

@pytest.mark.parametrize('response_kind',['valid','omitted','missing_price','paused'])
def test_bounded_model_proposals_do_not_decide_or_apply_business_rules(client,monkeypatch,response_kind):
 task=prepared(client)
 if response_kind=='omitted':task=save(client,task,review(task)).json()
 provider={'name':'mock','provider':'openai-compatible','base_url':'https://api.deepseek.com','model':'model','api_key':'test-key'}
 if response_kind!='missing_price':provider['pricing']={'input_per_million_usd':1,'output_per_million_usd':1}
 p=client.post('/api/providers',json=provider).json();task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'assistant_provider_id':p['id']}}).json();calls=[]
 async def model(*args,**kwargs):
  calls.append(args[2])
  if response_kind=='paused':main.pause(task['id'])
  return json.dumps(review(task,0 if response_kind=='omitted' else 1)),{'prompt_tokens':50,'completion_tokens':80}
 monkeypatch.setattr(main,'call_model',model)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 current=main.get_task(task['id']);assert current['requirements']['rules']==task['requirements']['rules'] and not current.get('conflict_decisions')
 if response_kind=='valid':assert response.status_code==200 and current['conflict_review']['source']=='model' and not current['conflict_review']['confirmation']
 else:
  assert response.status_code==422 and current['status']=='paused'
  assert current['planning_runs'][-1]['stop_reason']=={'omitted':'needs_decision','missing_price':'pricing_unknown','paused':'user_pause'}[response_kind]
 if response_kind=='missing_price':assert not calls
 else:assert len(calls)==1


def document_and_reference(client):
 """Real local upload/adoption APIs; the DSL is a fixed, unexecuted fixture."""
 from test_planning import plan
 from app.workflow_plan import compile_workflow_plan
 task=prepared(client)
 document='退款政策：退款期限为 7 天；其他规则保留。'
 response=client.post(f"/api/tasks/{task['id']}/materials",files={'file':('退款政策.md',document.encode('utf-8'),'text/markdown')})
 assert response.status_code==200,response.text
 task=response.json();doc=task['materials'][-1]
 response=client.patch(f"/api/tasks/{task['id']}/materials/{doc['id']}",json={'revision':task['revision'],'reference_mode':'borrow'})
 assert response.status_code==200,response.text
 task=response.json();fixture=copy.deepcopy(task)
 fixture['workflow_plan']=plan("def main(query):\n    # 退款期限为 30 天；其他规则保留。\n    return {'result': query}\n")
 dsl=compile_workflow_plan(fixture)[0]
 response=client.post(f"/api/tasks/{task['id']}/reference-dsl/preview",json={'revision':task['revision'],'content':dsl,'filename':'退款参考.yaml'})
 assert response.status_code==200,response.text
 record=response.json()['record']
 assert record['summary']['verification']=='local_structure_only'
 response=client.post(f"/api/tasks/{task['id']}/reference-dsl/adopt",json={'revision':task['revision'],'preview_id':record['id'],'preview_token':record['preview_token'],'reference_mode':'borrow','acknowledge_limits':True})
 assert response.status_code==200,response.text
 task=response.json();reference=task['materials'][-1]
 assert reference['source_kind']=='reference_dsl' and reference['status']=='parsed'
 candidate=review(task)
 candidate['conflicts'][0]['sources']=[
  {'kind':'material','id':doc['id'],'quote':'退款期限为 7 天；其他规则保留。'},
  {'kind':'material','id':reference['id'],'quote':'退款期限为 30 天；其他规则保留。'},
 ]
 candidate['notes']='仅针对本地文档及参考 DSL 摘要中的固定退款规则，不证明完整语义识别或真实运行。'
 return task,candidate,document,dsl


@pytest.mark.parametrize('option_id,days',[('A',7),('B',30)])
def test_at03_document_reference_choice_is_explicit_and_persisted(client,option_id,days):
 from app.storage import Store
 task,candidate,document,dsl=document_and_reference(client)
 original=copy.deepcopy(task)
 response=save(client,task,candidate);assert response.status_code==200,response.text
 task=response.json();state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 assert state['record']['review']==candidate and state['verification']=='source_quote_and_user_decision_only'
 assert task['requirements']==original['requirements'] and not task.get('conflict_decisions')
 assert not task['requirements_confirmed'] and not task['configuration_confirmed']
 before=main.get_task(task['id'])
 assert confirm(client,task).status_code==422
 assert client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':task['revision'],'kind':'requirements'}).status_code==422
 for action in ('build','import','run'):
  assert client.post(f"/api/tasks/{task['id']}/{action}",json={'revision':task['revision']}).status_code==422
 assert main.get_task(task['id'])==before
 response=choose(client,task,option_id=option_id);assert response.status_code==200,response.text
 selected=response.json();decision=selected['conflict_decisions'][-1]
 assert decision['conflict']==candidate['conflicts'][0]
 assert decision['selected_option']==candidate['conflicts'][0]['options'][0 if option_id=='A' else 1]
 assert decision['source_revision']==task['revision'] and decision['result_revision']==selected['revision']==task['revision']+1
 assert decision['before']=={'rules':original['requirements']['rules']}
 assert decision['after']=={'rules':f'退款期限为 {days} 天；其他规则保留。'}
 assert selected['requirements']=={**original['requirements'],**decision['after']}
 assert selected['materials']==original['materials'] and selected['app_type']==original['app_type']
 assert not selected['requirements_confirmed'] and not selected['configuration_confirmed'] and not summary(selected)['confirmed']
 assert client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':selected['revision'],'kind':'requirements'}).status_code==422
 assert choose(client,selected,review_token=state['review_token']).status_code==409
 assert client.post(f"/api/tasks/{task['id']}/conflicts/decide",json={'revision':task['revision'],'review_token':state['review_token'],'conflict_id':'C1','option_id':option_id,'acknowledge_review':True,'acknowledge_replacement':True}).status_code==409
 assert confirm(client,selected).status_code==200
 response=client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':selected['revision'],'kind':'requirements'})
 assert response.status_code==200,response.text
 confirmed=response.json()
 main.store=Store(main.DATA_ROOT)
 persisted=client.get(f"/api/tasks/{task['id']}").json()
 assert persisted==confirmed and summary(persisted)['confirmed'] and persisted['requirements_confirmed']
 assert persisted['conflict_decisions']==[decision]
 folder=main.DATA_ROOT/task['id']/'materials'
 assert (folder/(task['materials'][0]['id']+'.md')).read_text(encoding='utf-8')==document
 assert (folder/(task['materials'][1]['id']+'.yaml')).read_text(encoding='utf-8')==dsl
 report=client.get(f"/api/tasks/{task['id']}/report")
 assert '分歧与用户裁定' in report.text
 assert all(ref['id'] in report.text for ref in candidate['conflicts'][0]['sources'])
 assert not persisted['artifact'] and not persisted['dify_app_id'] and not persisted['runs'] and not persisted.get('workflow_plan')


@pytest.mark.parametrize('invalid_source',['foreign_task','unparsed','fabricated_quote'])
def test_at03_document_reference_sources_must_be_read_and_task_local(client,invalid_source):
 task,candidate,_,_=document_and_reference(client)
 ref=candidate['conflicts'][0]['sources'][1]
 if invalid_source=='foreign_task':
  other,other_candidate,_,_=document_and_reference(client)
  ref['id']=other_candidate['conflicts'][0]['sources'][1]['id']
  assert ref['id']!=task['materials'][1]['id']
 elif invalid_source=='unparsed':
  response=client.post(f"/api/tasks/{task['id']}/materials",files={'file':('未解析.bin',b'not-readable','application/octet-stream')})
  assert response.status_code==200,response.text
  task=response.json();assert task['materials'][-1]['status']=='needs_input'
  ref['id']=task['materials'][-1]['id']
 else:ref['quote']='退款期限为 90 天。'
 before=main.get_task(task['id']);response=save(client,task,candidate)
 assert response.status_code==422 and '引文不是本任务当前资料或已确认历史中的原文' in response.text
 assert main.get_task(task['id'])==before


@pytest.mark.parametrize('change',['document_added','reference_mode'])
def test_at03_material_changes_invalidate_confirmed_resolution(client,change):
 task,candidate,_,_=document_and_reference(client)
 task=save(client,task,candidate).json();task=choose(client,task).json()
 assert confirm(client,task).status_code==200
 response=client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':task['revision'],'kind':'requirements'})
 assert response.status_code==200,response.text
 task=response.json();old_state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 if change=='document_added':
  response=client.post(f"/api/tasks/{task['id']}/materials",files={'file':('政策补充.md','退款期限重新待定。'.encode('utf-8'),'text/markdown')})
 else:
  response=client.patch(f"/api/tasks/{task['id']}/materials/{task['materials'][1]['id']}",json={'revision':task['revision'],'reference_mode':'preserve','preserve_items':'保留退款规则'})
 assert response.status_code==200,response.text
 changed=response.json();before=copy.deepcopy(changed)
 assert changed['revision']==task['revision']+1 and not changed['requirements_confirmed']
 assert summary(changed)['stale'] and not summary(changed)['confirmed']
 assert changed['conflict_decisions']==task['conflict_decisions']
 assert confirm(client,changed).status_code==409
 assert choose(client,changed,review_token=old_state['review_token']).status_code==409
 assert client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':changed['revision'],'kind':'requirements'}).status_code==422
 assert client.post(f"/api/tasks/{task['id']}/build",json={'revision':changed['revision']}).status_code==422
 assert main.get_task(task['id'])==before


def test_at03_model_sees_document_and_reference_but_cannot_choose(client,monkeypatch):
 task,candidate,_,_=document_and_reference(client)
 response=client.post('/api/providers',json={'name':'隔离模型替身','provider':'openai-compatible','base_url':'https://model.invalid/v1','model':'fixture-model','api_key':'fixture-only','pricing':{'input_per_million_usd':1,'output_per_million_usd':1}})
 assert response.status_code==201,response.text
 task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'assistant_provider_id':response.json()['id']}}).json()
 calls=[]
 async def model(*args,**kwargs):
  calls.append(copy.deepcopy(args[2]))
  return json.dumps(candidate,ensure_ascii=False),{'prompt_tokens':50,'completion_tokens':80}
 monkeypatch.setattr(main,'call_model',model)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==200,response.text
 proposed=response.json();assert len(calls)==1
 prompt=json.loads(calls[0][-1]['content'])
 available={(s['kind'],s['id']):s for s in prompt['sources']}
 for ref in candidate['conflicts'][0]['sources']:
  snippet=available[(ref['kind'],ref['id'])]
  assert ref['quote'] in snippet['text'] and not snippet['excerpt_truncated']
 assert proposed['conflict_review']['source']=='model' and proposed['conflict_review']['review']==candidate
 assert proposed['requirements']==task['requirements'] and proposed['materials']==task['materials']
 assert proposed['app_type']==task['app_type'] and not proposed.get('conflict_decisions')
 assert not proposed['conflict_review']['confirmation'] and not proposed['requirements_confirmed']
 assert not proposed['artifact'] and not proposed['dify_app_id'] and not proposed['runs']


def business_documents(client,reverse=False,same_material=False):
 """固定业务原文经本地上传进入；日期、上传顺序均不代表事实优先级。"""
 task=prepared(client)
 documents=[('2025退款制度.md','退款期限为 7 天；其他规则保留。'),('2026退款说明.md','退款期限为 30 天；其他规则保留。')]
 if same_material:documents=[('内部矛盾.md','\n'.join(text for _,text in documents))]
 elif reverse:documents.reverse()
 for name,text in documents:
  response=client.post(f"/api/tasks/{task['id']}/materials",files={'file':(name,text.encode('utf-8'),'text/markdown')})
  assert response.status_code==200,response.text
  task=response.json();material=task['materials'][-1]
  assert material['status']=='parsed' and material['text']==text
  response=client.patch(f"/api/tasks/{task['id']}/materials/{material['id']}",json={'revision':task['revision'],'reference_mode':'borrow'})
  assert response.status_code==200,response.text
  task=response.json()
 candidate=review(task)
 candidate['conflicts'][0]['sources']=[
  {'kind':'material','id':next(m['id'] for m in task['materials'] if text in m['text']),'quote':text}
  for text in ('退款期限为 7 天；其他规则保留。','退款期限为 30 天；其他规则保留。')
 ]
 candidate['notes']='固定业务资料中的期限矛盾，事实由用户裁定；不按日期或上传顺序判真。'
 return task,candidate,documents


@pytest.mark.parametrize('reverse',[False,True],ids=['old_first','new_first'])
@pytest.mark.parametrize('option_id,days',[('A',7),('B',30)])
def test_at08_business_facts_wait_for_user_and_keep_both_originals(client,reverse,option_id,days):
 from app.storage import Store
 task,candidate,documents=business_documents(client,reverse)
 original=copy.deepcopy(task)
 response=save(client,task,candidate);assert response.status_code==200,response.text
 task=response.json();state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 assert state['record']['review']==candidate and state['verification']=='source_quote_and_user_decision_only'
 assert task['requirements']==original['requirements'] and task['materials']==original['materials']
 assert not task.get('conflict_decisions') and not summary(task)['confirmed']
 before=main.get_task(task['id'])
 assert confirm(client,task).status_code==422
 for kind in ('requirements','configuration'):
  assert client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':task['revision'],'kind':kind}).status_code==422
 for action in ('build','import','run'):
  assert client.post(f"/api/tasks/{task['id']}/{action}",json={'revision':task['revision']}).status_code==422
 assert main.get_task(task['id'])==before
 response=choose(client,task,option_id=option_id);assert response.status_code==200,response.text
 selected=response.json();decision=selected['conflict_decisions'][-1]
 assert selected['requirements']=={**original['requirements'],'rules':f'退款期限为 {days} 天；其他规则保留。'}
 assert selected['materials']==original['materials'] and selected['app_type']==original['app_type']
 assert decision['conflict']==candidate['conflicts'][0]
 assert decision['selected_option']==candidate['conflicts'][0]['options'][0 if option_id=='A' else 1]
 assert decision['before']=={'rules':original['requirements']['rules']} and decision['after']=={'rules':selected['requirements']['rules']}
 assert decision['source_revision']==task['revision'] and decision['result_revision']==selected['revision']==task['revision']+1
 assert not selected['requirements_confirmed'] and not selected['configuration_confirmed'] and not summary(selected)['confirmed']
 assert choose(client,selected,review_token=state['review_token']).status_code==409
 assert confirm(client,selected).status_code==200
 response=client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':selected['revision'],'kind':'requirements'})
 assert response.status_code==200,response.text
 confirmed=response.json();main.store=Store(main.DATA_ROOT)
 persisted=client.get(f"/api/tasks/{task['id']}").json()
 assert persisted==confirmed and summary(persisted)['confirmed'] and persisted['conflict_decisions']==[decision]
 folder=main.DATA_ROOT/task['id']/'materials'
 for material,(name,text) in zip(persisted['materials'],documents):
  assert material['name']==name and (folder/(material['id']+'.md')).read_text(encoding='utf-8')==text
 report=client.get(f"/api/tasks/{task['id']}/report")
 assert report.status_code==200 and all(ref['id'] in report.text for ref in candidate['conflicts'][0]['sources'])
 assert not persisted['artifact'] and not persisted['dify_app_id'] and not persisted['runs']


def test_at08_two_conflicting_facts_in_one_material_remain_distinct(client):
 task,candidate,_=business_documents(client,same_material=True)
 refs=candidate['conflicts'][0]['sources']
 assert refs[0]['id']==refs[1]['id'] and refs[0]['quote']!=refs[1]['quote']
 response=save(client,task,candidate);assert response.status_code==200,response.text
 saved=response.json()
 assert saved['conflict_review']['review']==candidate and saved['requirements']==task['requirements']
 assert not saved.get('conflict_decisions') and confirm(client,saved).status_code==422
 duplicate=copy.deepcopy(candidate);duplicate['conflicts'][0]['sources']=[refs[0],refs[0]]
 before=main.get_task(task['id']);response=save(client,saved,duplicate)
 assert response.status_code==422 and '不能重复同一引文' in response.text
 assert main.get_task(task['id'])==before


@pytest.mark.parametrize('invalid_source',['foreign_task','swapped_quote','unparsed'])
def test_at08_business_fact_sources_cannot_be_substituted(client,invalid_source):
 task,candidate,_=business_documents(client)
 ref=candidate['conflicts'][0]['sources'][0]
 if invalid_source=='foreign_task':
  _,other,_=business_documents(client)
  ref['id']=other['conflicts'][0]['sources'][0]['id']
 elif invalid_source=='swapped_quote':ref['quote']=candidate['conflicts'][0]['sources'][1]['quote']
 else:
  response=client.post(f"/api/tasks/{task['id']}/materials",files={'file':('未读.bin',b'fixture','application/octet-stream')})
  assert response.status_code==200,response.text
  task=response.json();assert task['materials'][-1]['status']=='needs_input'
  ref['id']=task['materials'][-1]['id']
 before=main.get_task(task['id']);response=save(client,task,candidate)
 assert response.status_code==422 and '引文不是本任务当前资料或已确认历史中的原文' in response.text
 assert main.get_task(task['id'])==before


def test_at08_model_recommendation_keeps_facts_unresolved_until_user_decides(client,monkeypatch):
 task,candidate,_=business_documents(client)
 # 推荐新资料的 30 天，用户仍可明确选择旧资料的 7 天。
 candidate['conflicts'][0]['recommended_option_id']='B'
 candidate['conflicts'][0]['recommendation_reason']='建议 30 天但适用范围待用户核对，不以资料日期判断事实。'
 response=client.post('/api/providers',json={'name':'隔离业务事实模型','provider':'openai-compatible','base_url':'https://model.invalid/v1','model':'fixture-model','api_key':'fixture-only','pricing':{'input_per_million_usd':1,'output_per_million_usd':1}})
 assert response.status_code==201,response.text
 task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'assistant_provider_id':response.json()['id']}}).json()
 calls=[]
 async def model(*args,**kwargs):
  calls.append(copy.deepcopy(args[2]))
  return json.dumps(candidate,ensure_ascii=False),{'prompt_tokens':50,'completion_tokens':80}
 monkeypatch.setattr(main,'call_model',model)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==200,response.text
 proposed=response.json();assert len(calls)==1
 prompt=json.loads(calls[0][-1]['content']);available={(s['kind'],s['id']):s for s in prompt['sources']}
 for ref in candidate['conflicts'][0]['sources']:
  source=available[(ref['kind'],ref['id'])]
  assert source['text']==ref['quote'] and not source['excerpt_truncated']
 assert proposed['conflict_review']['source']=='model' and proposed['conflict_review']['review']==candidate
 assert proposed['requirements']==task['requirements'] and proposed['materials']==task['materials']
 assert not proposed.get('conflict_decisions') and not proposed['conflict_review']['confirmation']
 assert not proposed['requirements_confirmed'] and not proposed['configuration_confirmed']
 assert confirm(client,proposed).status_code==422
 response=choose(client,proposed,option_id='A');assert response.status_code==200,response.text
 selected=response.json()
 assert selected['requirements']['rules']==candidate['conflicts'][0]['options'][0]['requirements_patch']['rules']
 assert selected['conflict_decisions'][-1]['selected_option']['id']=='A'
 assert selected['materials']==task['materials'] and not summary(selected)['confirmed']
 assert not selected['artifact'] and not selected['dify_app_id'] and not selected['runs']


def upload_conflict_text(client,task,name,text):
 response=client.post(f"/api/tasks/{task['id']}/materials",files={'file':(name,text.encode('utf-8'),'text/markdown')})
 assert response.status_code==200,response.text
 updated=response.json();material=updated['materials'][-1]
 assert material['status']=='parsed' and material['name']==name and material['text']==text
 return updated,material


def configure_conflict_model(client,task,output,monkeypatch):
 response=client.post('/api/providers',json={'name':'隔离冲突引文模型','provider':'openai-compatible','base_url':'https://model.invalid/v1','model':'fixture-model','api_key':'fixture-only','pricing':{'input_per_million_usd':1,'output_per_million_usd':1}})
 assert response.status_code==201,response.text
 provider=response.json()
 task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'assistant_provider_id':provider['id']}}).json()
 calls=[]
 async def model(*args,**kwargs):
  calls.append(copy.deepcopy(args[2]))
  return json.dumps(output,ensure_ascii=False),{'prompt_tokens':50,'completion_tokens':80}
 monkeypatch.setattr(main,'call_model',model)
 return task,calls


def conflict_with_sources(task,refs):
 candidate=review(task);candidate['conflicts'][0]['sources']=refs
 return candidate


@pytest.mark.parametrize('case',['after_truncation','cross_boundary'])
def test_model_conflict_quote_must_be_inside_sent_excerpt(client,monkeypatch,case):
 task=prepared(client)
 if case=='after_truncation':
  text='前段事实。'+'甲'*6000+'尾部事实。';quote='尾部事实。'
 else:
  text='甲'*5995+'乙'*50;quote=text[5990:6010]
 task,material=upload_conflict_text(client,task,'长资料.md',text)
 candidate=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':material['id'],'quote':quote},
 ])
 assert validate_review(task,candidate)['valid']
 task,calls=configure_conflict_model(client,task,candidate,monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==422 and len(calls)==1
 prompt=json.loads(calls[0][-1]['content'])
 snippet=next(s for s in prompt['sources'] if s['kind']=='material' and s['id']==material['id'])
 assert snippet['excerpt_truncated'] and quote not in snippet['text']
 assert '冲突 1' in response.text and material['id'] in response.text and '引文不在本次发送给模型的来源节选内' in response.text and quote not in response.text
 current=main.get_task(task['id'])
 assert not current.get('conflict_review') and not current.get('conflict_decisions')
 assert current['requirements']==task['requirements']


def test_manual_conflict_review_still_uses_full_source_text(client):
 task=prepared(client)
 text='前段事实。'+'甲'*6000+'尾部事实。'
 task,material=upload_conflict_text(client,task,'长资料.md',text)
 candidate=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':material['id'],'quote':'尾部事实。'},
 ])
 response=save(client,task,candidate)
 assert response.status_code==200,response.text
 saved=response.json()
 assert saved['conflict_review']['source']=='manual' and saved['conflict_review']['review']==candidate


def test_model_conflict_quotes_within_excerpt_remain_allowed_for_same_material(client,monkeypatch):
 task=prepared(client)
 text='前段一。前段二。'+'甲'*7000
 task,material=upload_conflict_text(client,task,'长资料.md',text)
 candidate=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':material['id'],'quote':'前段一。'},
  {'kind':'material','id':material['id'],'quote':'前段二。'},
 ])
 assert validate_review(task,candidate)['valid']
 task,calls=configure_conflict_model(client,task,candidate,monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==200,response.text
 proposed=response.json()
 assert proposed['conflict_review']['source']=='model' and proposed['conflict_review']['review']==candidate
 prompt=json.loads(calls[0][-1]['content'])
 snippet=next(s for s in prompt['sources'] if s['kind']=='material' and s['id']==material['id'])
 assert snippet['excerpt_truncated'] and '前段一。前段二。' in snippet['text']


def test_model_conflict_omitted_source_after_24k_budget_is_rejected(client,monkeypatch):
 task=prepared(client)
 for index in range(4):
  task,_=upload_conflict_text(client,task,f'长资料{index}.md','填'*6000)
 task,target=upload_conflict_text(client,task,'遗漏资料.md','遗漏事实。'+'乙'*6500)
 candidate=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':target['id'],'quote':'遗漏事实。'},
 ])
 assert validate_review(task,candidate)['valid']
 task,calls=configure_conflict_model(client,task,candidate,monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==422 and len(calls)==1
 prompt=json.loads(calls[0][-1]['content'])
 assert ('material',target['id']) not in {(s['kind'],s['id']) for s in prompt['sources']}
 assert '冲突 1' in response.text and target['id'] in response.text and '未包含在本次发送给模型的来源节选中' in response.text and '遗漏事实。' not in response.text
 current=main.get_task(task['id'])
 assert not current.get('conflict_review') and not current.get('conflict_decisions')
 assert current['requirements']==task['requirements']


def test_model_conflict_same_name_different_id_mismatch_is_rejected(client,monkeypatch):
 task=prepared(client)
 quote='前段事实。';pair=quote+'甲'*1000
 requirements_size=sum(len(value) for value in task['requirements'].values() if isinstance(value,str) and value.strip())
 filler_size=24000-requirements_size-len(pair)
 assert filler_size>0
 for index in range(4):
  size=min(6000,filler_size)
  if size<=0:break
  task,_=upload_conflict_text(client,task,f'填充{index}.md','填'*size)
  filler_size-=size
 assert filler_size==0
 task,first=upload_conflict_text(client,task,'同名政策.md',pair)
 task,second=upload_conflict_text(client,task,'同名政策.md',pair)
 assert first['name']==second['name']=='同名政策.md' and first['id']!=second['id']
 candidate=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':second['id'],'quote':quote},
 ])
 assert validate_review(task,candidate)['valid']
 task,calls=configure_conflict_model(client,task,candidate,monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==422 and len(calls)==1
 prompt=json.loads(calls[0][-1]['content'])
 sent={(s['kind'],s['id']):s for s in prompt['sources']}
 assert ('material',first['id']) in sent and quote in sent[('material',first['id'])]['text']
 assert ('material',second['id']) not in sent
 assert '冲突 1' in response.text and second['id'] in response.text and '未包含在本次发送给模型的来源节选中' in response.text and quote not in response.text
 current=main.get_task(task['id'])
 assert not current.get('conflict_review') and not current.get('conflict_decisions')
 assert current['requirements']==task['requirements']


def test_rejected_model_conflict_review_keeps_existing_decisions(client,monkeypatch):
 task=prepared(client)
 text='前段事实。'+'甲'*6000+'尾部事实。'
 task,material=upload_conflict_text(client,task,'长资料.md',text)
 manual=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':material['id'],'quote':'尾部事实。'},
 ])
 saved=save(client,task,manual);assert saved.status_code==200,saved.text
 chosen=choose(client,saved.json()).json()
 assert len(chosen['conflict_decisions'])==1
 before_review=copy.deepcopy(chosen['conflict_review'])
 before_decisions=copy.deepcopy(chosen['conflict_decisions'])
 before_requirements=copy.deepcopy(chosen['requirements'])
 task,calls=configure_conflict_model(client,chosen,copy.deepcopy(manual),monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==422 and len(calls)==1
 current=main.get_task(task['id'])
 assert current['conflict_decisions']==before_decisions
 assert current['conflict_review']==before_review
 assert current['requirements']==before_requirements


def test_conflicts_get_carries_task_id_without_changing_summary_fields(client):
 task=prepared(client)
 value=save(client,task,review(task)).json()
 response=client.get(f"/api/tasks/{task['id']}/conflicts")
 assert response.status_code==200,response.text
 body=response.json();expected=summary(main.get_task(task['id']))
 assert body['task_id']==task['id'] and body['revision']==value['revision']
 assert {key:item for key,item in body.items() if key!='task_id'}==expected
 assert body['record']['review']['conflicts'][0]['id']=='C1'
