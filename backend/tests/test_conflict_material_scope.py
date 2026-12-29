import copy,json
import httpx
import pytest
from test_api import client
from app import main
from app.storage import Store
from app.conflicts import material_scope
from test_conflicts import (
 prepared,review,save,choose,confirm,upload_conflict_text,
 configure_conflict_model,conflict_with_sources,
)


@pytest.fixture(autouse=True)
def forbid_scope_external_calls(monkeypatch):
 def forbidden(*args, **kwargs):
  pytest.fail('材料范围隔离检查不得访问真实 HTTP 或调用真实模型')
 monkeypatch.setattr(httpx.HTTPTransport,'handle_request',forbidden)
 monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',forbidden)
 monkeypatch.setattr(main,'call_model',forbidden)


def model_conflict_with_material(client,monkeypatch):
 task=prepared(client)
 task,material=upload_conflict_text(client,task,'政策资料.md','资料说退款期限为 30 天。')
 candidate=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':material['id'],'quote':'资料说退款期限为 30 天。'},
 ])
 task,calls=configure_conflict_model(client,task,candidate,monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==200,response.text
 return response.json(),material


def test_model_scope_records_empty_conflict_same_name_chinese_and_no_body(client,monkeypatch):
 task=prepared(client)
 text='退款说明：退款期限为 7 天。'
 task,first=upload_conflict_text(client,task,'同名政策.md',text)
 task,second=upload_conflict_text(client,task,'同名政策.md',text)
 assert first['id']!=second['id'] and first['name']==second['name']=='同名政策.md'
 task,calls=configure_conflict_model(client,task,review(task,0),monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==200,response.text
 proposed=response.json();record=proposed['conflict_review']
 assert record['source']=='model' and record['review']['conflicts']==[]
 scope=record['material_scope']
 assert scope['schema_version']==1 and scope['kind']=='model_material_scope'
 assert scope['input_revision']==task['revision']
 assert scope['check_revision']==proposed['revision']==record['origin_revision']==scope['input_revision']+1
 assert scope['carried_by'] is None
 rows=scope['materials'];assert len(rows)==2
 assert [row['id'] for row in rows]==[first['id'],second['id']]
 assert [row['name'] for row in rows]==['同名政策.md','同名政策.md']
 assert rows[0]['sha256'] and rows[0]['sha256']==rows[1]['sha256']
 assert rows[0]['status']==rows[1]['status']=='complete'
 assert all(row['total_chars']==len(text) and row['sent_chars']==len(text) for row in rows)
 assert all(row['reference_mode'] is None for row in rows)
 summary=scope['summary']
 assert summary['materials_total']==2 and summary['complete']==2 and summary['unparsed']==0
 assert all(row['id'] not in task['requirements'] for row in rows)
 serialized=json.dumps(scope,ensure_ascii=False)
 for forbidden in (text,'退款期限为 7 天','明确的测试规则','conflict-contract','prompt','fixture-only','test-key'):
  assert forbidden not in serialized
 assert first['id'] in serialized and second['id'] in serialized
 persisted=Store(main.store.root).get('task',task['id'])
 assert persisted['conflict_review']['material_scope']==scope
 state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 assert state['record']['material_scope']==scope
 assert confirm(client,proposed).status_code==200


def test_model_scope_reports_truncation_and_budget_omission(client,monkeypatch):
 task=prepared(client)
 long_text='甲'*7000
 task,long_material=upload_conflict_text(client,task,'长资料.md',long_text)
 requirements_size=sum(len(value) for value in task['requirements'].values() if isinstance(value,str) and value.strip())
 filler_size=24000-requirements_size-6000
 assert filler_size>0
 fillers=[]
 for index in range(10):
  if filler_size<=0:break
  size=min(6000,filler_size)
  task,filler=upload_conflict_text(client,task,f'填充{index}.md','填'*size)
  fillers.append(filler);filler_size-=size
 assert filler_size==0
 omitted_text='遗漏事实。'
 task,omitted=upload_conflict_text(client,task,'遗漏资料.md',omitted_text)
 task,calls=configure_conflict_model(client,task,review(task,0),monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==200,response.text
 prompt=json.loads(calls[0][-1]['content'])
 allowed={(s['kind'],s['id']) for s in prompt['sources']}
 assert ('material',omitted['id']) not in allowed and ('requirement','rules') in allowed
 scope=response.json()['conflict_review']['material_scope']
 rows={row['id']:row for row in scope['materials']}
 assert rows[long_material['id']]['status']=='truncated'
 assert rows[long_material['id']]['total_chars']==7000 and rows[long_material['id']]['sent_chars']==6000
 assert rows[omitted['id']]['status']=='not_included'
 assert rows[omitted['id']]['sent_chars']==0 and rows[omitted['id']]['total_chars']==len(omitted_text)
 for filler in fillers:
  assert rows[filler['id']]['status']=='complete' and rows[filler['id']]['sent_chars']==rows[filler['id']]['total_chars']
 summary=scope['summary']
 assert summary['materials_total']==len(task['materials'])
 assert summary['truncated']==1 and summary['truncated_chars']==1000
 assert summary['not_included']==1 and summary['not_included_chars']==len(omitted_text)
 assert summary['complete']==len(fillers) and summary['rows_omitted']==0
 serialized=json.dumps(scope,ensure_ascii=False)
 assert long_text[:50] not in serialized and omitted_text not in serialized and '填填填填' not in serialized
 assert 'rules' not in [row['id'] for row in scope['materials']]


def test_scope_survives_material_deletion_and_stale_keeps_original_record(client,monkeypatch):
 task=prepared(client)
 task,kept=upload_conflict_text(client,task,'保留资料.md','保留事实。')
 task,removed=upload_conflict_text(client,task,'将删除资料.md','删除前事实。')
 task,calls=configure_conflict_model(client,task,review(task,0),monkeypatch)
 response=client.post(f"/api/tasks/{task['id']}/conflicts/generate",json={'revision':task['revision']})
 assert response.status_code==200,response.text
 saved=response.json();original_scope=copy.deepcopy(saved['conflict_review']['material_scope'])
 check_revision=original_scope['check_revision']
 response=client.delete(f"/api/tasks/{task['id']}/materials/{removed['id']}",params={'revision':saved['revision']})
 assert response.status_code==200,response.text
 state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 assert state['stale'] is True
 record=state['record']
 assert record['source']=='model' and record['material_scope']==original_scope
 rows={row['id']:row for row in record['material_scope']['materials']}
 assert kept['id'] in rows and removed['id'] in rows
 assert rows[removed['id']]['name']=='将删除资料.md' and rows[removed['id']]['status']=='complete'
 response=client.post(f"/api/tasks/{task['id']}/materials",files={'file':('后来资料.md','后来事实。'.encode('utf-8'),'text/markdown')})
 assert response.status_code==200,response.text
 added=response.json()['materials'][-1]
 state2=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 assert state2['record']['material_scope']==original_scope
 assert state2['record']['material_scope']['check_revision']==check_revision
 assert added['id'] not in [row['id'] for row in state2['record']['material_scope']['materials']]


def test_decision_carries_original_scope_without_new_model_check(client,monkeypatch):
 proposed,_=model_conflict_with_material(client,monkeypatch)
 original=copy.deepcopy(proposed['conflict_review']['material_scope'])
 chosen=choose(client,proposed,option_id='B')
 assert chosen.status_code==200,chosen.text
 record=chosen.json()['conflict_review']
 assert record['source']=='user_decision'
 assert record['material_scope']['carried_by']=='user_decision'
 assert record['material_scope']['input_revision']==original['input_revision']
 assert record['material_scope']['check_revision']==original['check_revision']
 assert record['material_scope']['materials']==original['materials']
 assert record['material_scope']['summary']==original['summary']


def test_dismissal_carries_original_scope_without_new_model_check(client,monkeypatch):
 proposed,material=model_conflict_with_material(client,monkeypatch)
 original=copy.deepcopy(proposed['conflict_review']['material_scope'])
 response=client.delete(f"/api/tasks/{proposed['id']}/materials/{material['id']}",params={'revision':proposed['revision']})
 assert response.status_code==200,response.text
 removed=response.json()
 state=client.get(f"/api/tasks/{proposed['id']}/conflicts").json()
 assert any(c['conflict_id']=='C1' for c in state['dismissal_candidates'])
 response=client.post(f"/api/tasks/{proposed['id']}/conflicts/dismiss",json={'revision':removed['revision'],'review_token':state['review_token'],'conflict_id':'C1','reason':'来源已删除，明确撤销此条失效冲突。','acknowledge_review':True,'acknowledge_dismissal':True})
 assert response.status_code==200,response.text
 record=response.json()['conflict_review']
 assert record['source']=='explicit_source_dismissal'
 assert record['material_scope']['carried_by']=='explicit_source_dismissal'
 assert record['material_scope']['input_revision']==original['input_revision']
 assert record['material_scope']['check_revision']==original['check_revision']
 assert record['material_scope']['materials']==original['materials']
 assert record['material_scope']['summary']==original['summary']


def test_manual_scope_absent_and_legacy_model_record_not_backfilled(client):
 task=prepared(client)
 task,material=upload_conflict_text(client,task,'资料.md','资料事实。')
 manual=conflict_with_sources(task,[
  {'kind':'requirement','id':'rules','quote':task['requirements']['rules']},
  {'kind':'material','id':material['id'],'quote':'资料事实。'},
 ])
 response=save(client,task,manual)
 assert response.status_code==200,response.text
 saved=response.json()
 assert saved['conflict_review']['source']=='manual' and 'material_scope' not in saved['conflict_review']
 state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 assert 'material_scope' not in state['record']
 store=Store(main.store.root)
 legacy=copy.deepcopy(store.get('task',task['id']))
 legacy['conflict_review']['source']='model'
 legacy['conflict_review'].pop('material_scope',None)
 store.put('task',legacy['id'],legacy)
 reloaded=Store(main.store.root).get('task',task['id'])
 assert 'material_scope' not in reloaded['conflict_review']
 state=client.get(f"/api/tasks/{task['id']}/conflicts").json()
 assert state['record']['source']=='model' and 'material_scope' not in state['record']


def test_material_scope_builder_limits_rows_names_and_statuses_without_body():
 materials=[
  {'id':'m-unparsed','name':'未读.pdf','status':'needs_input'},
  {'id':'m-empty','name':'空.txt','status':'parsed','text':'   '},
 ]
 long_name='长名称'*100
 for i in range(55):
  materials.append({'id':f'm-{i}','name':long_name,'filename':long_name,'sha256':'a'*64,'reference_mode':'borrow','status':'parsed','text':'正文'*10})
 sent=[{'kind':'requirement','id':'rules','text':'需求正文'}]+[
  {'kind':'material','id':f'm-{i}','text':'正文'*10,'excerpt_truncated':False} for i in range(55)
 ]
 scope=material_scope(materials,sent,check_revision=7)
 assert scope['input_revision'] is None and scope['check_revision']==7 and scope['carried_by'] is None
 assert scope['max_rows']==50 and scope['max_name_chars']==120
 summary=scope['summary']
 assert summary['materials_total']==57 and summary['complete']==55 and summary['unparsed']==1 and summary['empty']==1
 assert summary['rows_stored']==50 and summary['rows_omitted']==7 and summary['names_truncated']==55
 assert len(scope['materials'])==50
 assert scope['materials'][0]['status']=='unparsed' and scope['materials'][1]['status']=='empty'
 assert scope['materials'][2]['name_truncated'] is True and len(scope['materials'][2]['name'])==120
 assert all(row['id']!='rules' for row in scope['materials'])
 serialized=json.dumps(scope,ensure_ascii=False)
 assert '正文' not in serialized and '需求正文' not in serialized
 path_scope=material_scope([
  {'id':'m-path','filename':'目录/子目录\\政策文件.md','name':'fallback.md','status':'parsed','text':'资料'},
  {'id':'m-path2','name':'另一目录/备用\\说明.md','status':'parsed','text':'资料'},
 ], [{'kind':'material','id':'m-path','text':'资料'},{'kind':'material','id':'m-path2','text':'资料'}], input_revision=2)
 assert [row['name'] for row in path_scope['materials']]==['政策文件.md','说明.md']
 assert path_scope['input_revision']==2 and path_scope['check_revision'] is None
 path_text=json.dumps(path_scope,ensure_ascii=False)
 assert '目录' not in path_text and '备用' not in path_text and '/' not in path_text and '\\' not in path_text
