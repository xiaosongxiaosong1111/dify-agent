import copy
import json
import pytest
from test_api import client
from test_intake import new,state,manual,review
from test_task_budget import provider
from test_conversation_state import plan
from app.intake import BASE,topics,validate_review
from app import main


@pytest.mark.parametrize('app_type',['advanced-chat','workflow','agent'])
@pytest.mark.parametrize('text',['多轮对话计数达到三次转人工','持久对话变量保存客户已选择套餐'])
def test_explicit_state_business_request_adds_topic_without_changing_app_type(client,app_type,text):
    t=new(client,app_type);t=client.patch(f"/api/tasks/{t['id']}",json={'requirements':{'rules':text}}).json()
    row=next(x for x in topics(t) if x['id']=='conversation_state')
    assert '重置' in row['question'] and '上限' in row['question'] and '不自动换类型' in row['question']
    assert main.get_task(t['id'])['app_type']==app_type
    assert not state(client,t)['can_confirm'] and not main.budgets.get(t['id'])['entries']


def test_non_state_text_task_does_not_acquire_persistent_state_questions(client):
    t=new(client);assert 'conversation_state' not in {r['id'] for r in topics(t)}


def test_draft_state_requires_special_review_and_old_review_is_stale_not_auto_upgraded(client):
    t=new(client,'advanced-chat');old=manual(client,t).json();assert state(client,old)['can_confirm']
    actual=main.get_task(t['id']);actual['workflow_plan']=plan();main.store.put('task',actual['id'],actual)
    value=state(client,actual);assert 'conversation_state' in {r['id'] for r in value['standard']}
    assert not value['can_confirm']
    missing=review(actual);missing['checks']=[r for r in missing['checks'] if r['topic']!='conversation_state']
    with pytest.raises(ValueError,match='逐项覆盖'):validate_review(actual,missing)
    before=copy.deepcopy(main.get_task(t['id']));state(client,actual);assert main.get_task(t['id'])==before


def test_explicit_state_gap_retains_recommendation_and_unresolved_gate(client):
    t=new(client,'advanced-chat');t=client.patch(f"/api/tasks/{t['id']}",json={'requirements':{'rules':'会话状态计数每轮加一'}}).json()
    value=review(t,gap='conversation_state');validate_review(t,value)
    assert value['checks'][-1]['status']=='needs_input' and value['questions'][0]['topic']=='conversation_state'
    assert not state(client,t)['can_confirm']


WAITING_SENTENCE='同一会话当前正在等待订单号时，下一轮完整trim后匹配编号才继续订单路径；孤立编号不查；新FAQ或范围外意图不继承等待状态。记忆最近5轮。'
WAITING_LONG='同一会话当前正在等待订单号时，下一轮完整trim后匹配编号才继续订单路径；补号后消费等待标记；状态建模按每会话标量/唯一writer；新FAQ或范围外意图不继承等待状态。记忆最近5轮。'
WAITING_EXPECTED=[*BASE,'memory','dialogue','conversation_state']


@pytest.mark.parametrize('app_type',['advanced-chat','workflow','agent'])
def test_waiting_lifecycle_triggers_state_without_changing_type(client,app_type):
    # 只含“同一会话...等待订单号”，不借助补号或每会话分支掩盖漏项。
    t=new(client,app_type)
    t=client.patch(f"/api/tasks/{t['id']}",json={'requirements':{'rules':WAITING_SENTENCE}}).json()
    assert 'conversation_state' in {row['id'] for row in topics(t)}
    assert main.get_task(t['id'])['app_type']==app_type


@pytest.mark.parametrize('text',[
    '状态建模按每会话标量/唯一writer。',
    '补号后消费等待标记。',
    '同一会话当前正在等待订单号。',
])
def test_explicit_waiting_lifecycle_phrases_trigger_state(client,text):
    t=new(client,'workflow')
    t=client.patch(f"/api/tasks/{t['id']}",json={'requirements':{'rules':text}}).json()
    assert 'conversation_state' in {row['id'] for row in topics(t)}


@pytest.mark.parametrize('text',[
    '记忆最近5轮对话。',
    '查询订单。缺编号时回复请提供编号。',
    '等待订单号接口返回后本次查询继续处理。',
    '同一会话；等待订单号。',
    '同一会话\n等待订单号。',
    '请提供编号后本次处理。',
    '补号后清除本次请求的格式错误状态，立即结束。',
    '在同一会话演示接口. 等待订单号接口返回后完成本次查询。',
    '在同一会话演示说明; 等待订单号接口返回后完成本次查询。',
    '在同一会话演示接口! 等待订单号接口返回后完成本次查询。',
    '在同一会话演示接口? 等待订单号接口返回后完成本次查询。',
    '补号后清除格式错误. 等待状态。',
])
def test_memory_orders_and_single_turn_waiting_do_not_trigger_state(client,text):
    t=new(client,'advanced-chat')
    t=client.patch(f"/api/tasks/{t['id']}",json={'requirements':{'rules':text}}).json()
    assert 'conversation_state' not in {row['id'] for row in topics(t)}


def waiting_checks(failure):
    rows=[{'topic':key,'status':'needs_input','detail':'等待补号生命周期仍需用户确认。','evidence':[]} for key in WAITING_EXPECTED]
    if failure=='missing_state':
        return [row for row in rows if row['topic']!='conversation_state']
    if failure=='duplicate_state':
        return [row for row in rows if row['topic']!='tests']+[{'topic':'conversation_state','status':'needs_input','detail':'重复行。','evidence':[]}]
    if failure=='fake_evidence':
        assert rows[-1]['topic']=='conversation_state'
        rows[-1]={'topic':'conversation_state','status':'complete','detail':'模型自称已明确。','evidence':[{'kind':'message','id':'missing','quote':'不存在'}]}
    return rows


STATE_QUESTION={'topic':'conversation_state','question':'等待标记何时消费或清除？','recommendation':'补号后消费等待标记。','reason':'避免跨轮继承。','experience':'用户不必重复补号。','cost':'无额外模型调用。','manual_work':'需核对规则。'}
GOAL_QUESTION={'topic':'goal','question':'本次目标是什么？','recommendation':'公开合成售后问答。','reason':'明确范围。','experience':'先确认范围。','cost':'待核对。','manual_work':'请补充。'}


@pytest.mark.parametrize('failure',['missing_state','duplicate_state','fake_evidence',None])
def test_state_patch_trigger_keeps_exact_checks_and_never_retries(client,monkeypatch,failure):
    t=client.post('/api/tasks',json={'name':'等待补号准入','app_type':'advanced-chat'}).json()
    assert 'conversation_state' not in {row['id'] for row in topics(t)}
    p=provider(client)
    t=client.patch(f"/api/tasks/{t['id']}",json={'configuration':{'assistant_provider_id':p['id']}}).json()
    rows=waiting_checks(failure)
    questions=[STATE_QUESTION] if failure in (None,'duplicate_state') else [GOAL_QUESTION]
    value={'message':'公开合成等待业务已提出，仍需逐项确认。','requirements_patch':{'rules':WAITING_LONG},'intake_review':{'schema_version':1,'checks':rows,'questions':questions}}
    calls=[]
    async def model(*args,**kwargs):
        context=json.loads(args[2][1]['content'].split('当前任务资料：',1)[1])
        outline=context['intake_response_outline']
        assert 'conversation_state' not in outline['required_check_topics']
        assert 'conversation_state' in {row['id'] for row in outline['conditional_check_topics']}
        calls.append(1)
        return json.dumps(value,ensure_ascii=False),{'prompt_tokens':100,'completion_tokens':100}
    monkeypatch.setattr(main,'call_model',model)
    r=client.post(f"/api/tasks/{t['id']}/messages",json={'content':'请补充公开合成售后需求。'})
    assert r.status_code==200,r.text
    after=r.json();operation=client.get(f"/api/tasks/{t['id']}/interviews").json()['operations'][0]
    ledger=client.get(f"/api/tasks/{t['id']}/budget").json()
    assert calls==[1] and len(ledger['entries'])==1 and ledger['entries'][0]['status']=='settled'
    if failure:
        assert operation['status']=='failed' and operation['applied'] is False
        assert after['requirements']==t['requirements'] and not after.get('intake_review')
        assert len(after['interview_attempts'])==1 and not after['interview_attempts'][0]['applied']
        assert '未自动重试' in after['messages'][-1]['content']
        if failure=='missing_state':assert '当前标准为 11 项' in after['messages'][-1]['content']
    else:
        assert operation['status']=='applied'
        assert after['requirements']['rules']==WAITING_LONG
        assert {row['topic'] for row in after['intake_review']['review']['checks']}==set(WAITING_EXPECTED)
        assert not after['requirements_confirmed'] and not after['configuration_confirmed']
