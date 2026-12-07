"""Public synthetic checks for intake source diagnostics (412); no live calls."""
import copy,json
import pytest
from test_api import client
from test_task_budget import provider
from app import main
from app.intake import ReviewContractError,model_review_outline,topics,validate_review

USER_TEXT='目标：把单条文本转成大写，仅处理这一次文本转换。'
GOAL='把单条文本转成大写，仅处理这一次文本转换。'
SECRET='sk-412-source-secret'

@pytest.fixture(autouse=True)
def forbid_model_calls(monkeypatch):
    def forbidden(*args,**kwargs):pytest.fail('412 checks must not call a real model')
    monkeypatch.setattr(main,'call_model',forbidden)

def blank(client):
    t=client.post('/api/tasks',json={'name':'来源反馈412','app_type':'workflow'}).json()
    assert t['intake_required'] and not any(t['requirements'].values())
    return t

def filled(client):
    t=blank(client)
    return client.patch(f"/api/tasks/{t['id']}",json={'requirements':{'goal':GOAL}}).json()

def proposed_with_goal(task):
    proposed=copy.deepcopy(task);proposed['requirements']['goal']=GOAL;return proposed

def review_value(task,goal_evidence):
    rows=[];questions=[]
    for row in topics(task):
        if row['id']=='goal':
            rows.append({'topic':'goal','status':'complete','detail':'用户本轮说明已明确目标。','evidence':[goal_evidence]})
        else:
            rows.append({'topic':row['id'],'status':'needs_input','detail':'尚待明确。','evidence':[]})
            if len(questions)<3:
                questions.append({'topic':row['id'],'question':row['question'],'recommendation':'请补充明确规则。','reason':'避免默认方案替代业务决定。','experience':'明确后才能按预期设计。','cost':'取决于选择，当前待核对。','manual_work':'补充说明或明确不适用。'})
    return {'schema_version':1,'checks':rows,'questions':questions}

def model_payload(current,evidence):
    proposed=proposed_with_goal(current)
    return {'message':'已按用户原始说明整理目标，请复核当前修订。','requirements_patch':{'goal':GOAL},'intake_review':review_value(proposed,evidence)}

def test_outline_source_rule_distinguishes_topic_ids_and_other_sources(client):
    rule=model_review_outline(blank(client))['source_rule']
    for text in ('required_check_topics','不是证据来源ID','intake_sources','requirements_patch','message ID','material_sources','decision','test_case','不是所有来源种类的唯一目录'):
        assert text in rule

def test_normal_interview_accepts_original_message_evidence(client,monkeypatch):
    t=blank(client);provider(client);calls=[];ids=[]
    async def model(*args,**kwargs):
        current=main.get_task(t['id']);calls.append(1)
        assert current['messages'][-1]['content']==USER_TEXT
        mid=str(len(current['messages'])-1);ids.append(mid)
        return json.dumps(model_payload(current,{'kind':'message','id':mid,'quote':USER_TEXT}),ensure_ascii=False),{'prompt_tokens':100,'completion_tokens':20}
    monkeypatch.setattr(main,'call_model',model)
    response=client.post(f"/api/tasks/{t['id']}/messages",json={'content':USER_TEXT})
    assert response.status_code==200,response.text
    saved=response.json()
    assert calls==[1] and len(ids)==1
    assert saved['requirements']['goal']==GOAL and saved['revision']==t['revision']+1
    assert not saved['requirements_confirmed']
    assert saved['intake_review']['source']=='model'
    goal=next(row for row in saved['intake_review']['review']['checks'] if row['topic']=='goal')
    assert goal['evidence']==[{'kind':'message','id':ids[0],'quote':USER_TEXT}]
    ledger=main.budgets.get(t['id'])
    assert len(ledger['entries'])==1 and ledger['entries'][0]['status']=='settled'

def test_normal_failure_and_saved_preview_share_safe_feedback(client,monkeypatch):
    t=blank(client);provider(client);calls=[]
    async def model(*args,**kwargs):
        current=main.get_task(t['id']);calls.append(1)
        return json.dumps(model_payload(current,{'kind':'requirement','id':'goal','quote':GOAL}),ensure_ascii=False),{'prompt_tokens':100,'completion_tokens':20}
    monkeypatch.setattr(main,'call_model',model)
    response=client.post(f"/api/tasks/{t['id']}/messages",json={'content':USER_TEXT})
    assert response.status_code==200,response.text
    saved=response.json()
    assert calls==[1]
    assert saved['requirements']==t['requirements'] and saved['revision']==t['revision']
    assert saved['intake_required'] and not saved['requirements_confirmed'] and saved.get('intake_review') is None
    note=saved['messages'][-1]['content']
    for text in ('需求来源引文不存在','来源缺失','目标与范围','逐项人工复核','仍须正常确认','非模型验证','已保存非空requirement','自动重发'):
        assert text in note
    assert SECRET not in note
    attempt=saved['interview_attempts'][-1]
    assert attempt['applied'] is False and '需求来源引文不存在' in attempt['reason'] and '逐项人工复核' in attempt['reason']
    budget=copy.deepcopy(main.store.get('task_budget',t['id']))
    assert len(budget['entries'])==1 and budget['entries'][0]['status']=='settled'
    current=client.get(f"/api/tasks/{t['id']}").json()
    assert current['interview_attempts']==saved['interview_attempts'] and current['revision']==saved['revision']
    before=copy.deepcopy(current)
    preview=client.post(f"/api/tasks/{t['id']}/saved-intake-candidates/0/preview",json={'revision':current['revision']})
    assert preview.status_code==422,preview.text
    detail=preview.json()['detail']
    for text in ('保存候选按当前规则仍未通过','需求来源引文不存在','来源缺失','目标与范围','逐项人工复核','非模型验证','已保存非空requirement','自动重发'):
        assert text in detail
    assert SECRET not in detail and calls==[1]
    assert main.get_task(t['id'])==before
    assert main.store.get('task_budget',t['id'])==budget
    assert client.post(f"/api/tasks/{t['id']}/confirm",json={'revision':saved['revision'],'kind':'requirements'}).status_code==422

def test_source_diagnostics_split_and_do_not_reflect_model_values(client):
    missing=blank(client);missing_proposed=proposed_with_goal(missing)
    with pytest.raises(ReviewContractError) as exc:
        validate_review(missing_proposed,review_value(missing_proposed,{'kind':'requirement','id':'goal','quote':GOAL}),evidence_task=missing)
    reason=str(exc.value)
    for text in ('需求来源引文不存在','来源缺失','目标与范围','逐项人工复核'):
        assert text in reason
    assert '已保存非空requirement' in reason and '非本轮requirements_patch' in reason
    assert GOAL not in reason
    existing=filled(client)
    for quote,marker in [('','引文为空'),('x'*3001,'引文超过3000字'),(SECRET,'引文不逐字')]:
        with pytest.raises(ReviewContractError) as exc:
            validate_review(existing,review_value(existing,{'kind':'requirement','id':'goal','quote':quote}),evidence_task=existing)
        reason=str(exc.value)
        assert '需求来源引文不存在' in reason and marker in reason and '逐项人工复核' in reason
        assert '已保存非空requirement' in reason
        assert '来源缺失' not in reason and SECRET not in reason
    with pytest.raises(ReviewContractError) as exc:
        validate_review(existing,review_value(existing,{'kind':SECRET,'id':SECRET,'quote':SECRET}),evidence_task=existing)
    reason=str(exc.value)
    assert '需求来源引文不存在' in reason and '来源缺失' in reason and '逐项人工复核' in reason
    assert SECRET not in reason

def test_normal_note_does_not_reflect_existing_source_secret_quote(client,monkeypatch):
    t=filled(client);provider(client);calls=[]
    async def model(*args,**kwargs):
        current=main.get_task(t['id']);calls.append(1)
        return json.dumps({'message':'请核对来源。','requirements_patch':{},'intake_review':review_value(current,{'kind':'requirement','id':'goal','quote':SECRET})},ensure_ascii=False),{'prompt_tokens':100,'completion_tokens':20}
    monkeypatch.setattr(main,'call_model',model)
    response=client.post(f"/api/tasks/{t['id']}/messages",json={'content':'请核对来源。'})
    assert response.status_code==200,response.text
    saved=response.json();note=saved['messages'][-1]['content']
    assert calls==[1] and SECRET not in note
    for text in ('引文不逐字','逐项人工复核','非模型验证'):
        assert text in note
    assert saved['requirements']==t['requirements'] and saved['revision']==t['revision']
    ledger=main.budgets.get(t['id'])
    assert len(ledger['entries'])==1 and ledger['entries'][0]['status']=='settled'
