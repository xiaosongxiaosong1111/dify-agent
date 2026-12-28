import copy,json
from decimal import Decimal
import httpx
import pytest
from fastapi import HTTPException
from test_api import client,approved
from test_assistant_routing import setup,enable
from test_lightweight_upgrade import upgrade
from test_case_proposals import candidate
from test_task_budget import provider
from app import main
from app import case_route_comparison as comparison_module
from app.case_route_comparison import input_sha256,compare
from app.providers import ProviderError

USAGE={'prompt_tokens':100,'completion_tokens':10,'total_tokens':110}
D1='1'*64
D2='2'*64


@pytest.fixture(autouse=True)
def forbid_comparison_external_calls(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('案例路由对比隔离检查不得访问真实 HTTP、Dify 或付费模型')
    monkeypatch.setattr(httpx.HTTPTransport,'handle_request',forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',forbidden)
    monkeypatch.setattr(main.DifyClient,'request',forbidden)
    monkeypatch.setattr(main,'call_model',forbidden)


def comparison_url(task):return f"/api/tasks/{task['id']}/budget/case-route-comparison"
def read(client,task,revision=None):
    return client.get(comparison_url(task),params={'revision':task['revision'] if revision is None else revision})
def generate(client,task):
    return client.post(f"/api/tasks/{task['id']}/case-proposal/generate",json={'revision':task['revision']})


def valid_model(calls=None):
    async def model(selected,key,messages,**kwargs):
        if calls is not None:calls.append((selected['id'],copy.deepcopy(messages)))
        return json.dumps(candidate()),USAGE
    return model


def run(identity,digest,role='main',status='succeeded',revision=2):
    return {'id':identity,'kind':'cases','revision':revision,'status':status,'case_input_sha256':digest,
            'routing':{'operation':'cases','selected_role':role,'policy_revision':1}}


def row(identity,operation_id='op-main',revision=2,kind='cases',**patch):
    value={'id':identity,'operation_id':operation_id,'revision':revision,'kind':kind,
           'provider_id':'fixture-service','model':'fixture-model','pricing':{'input_per_million_usd':1,'output_per_million_usd':2},
           'modality':'text','status':'settled','call_status':'returned','charged_usd':'0.1','reserved_usd':'0.3',
           'cost_basis':'reported_usage','usage':{'prompt_tokens':10,'completion_tokens':2,'total_tokens':12},'elapsed_seconds':0.1}
    value.update(patch)
    return value


def test_input_digest_uses_exact_role_content_with_fixed_schema_prefix():
    messages=[{'role':'system','content':'固定契约前缀'},{'role':'user','content':'{"a":1}'}]
    digest=input_sha256(messages)
    assert len(digest)==64 and all(ch in '0123456789abcdef' for ch in digest)
    assert digest==input_sha256(copy.deepcopy(messages))
    assert digest==input_sha256([{**messages[0],'extra':'ignored-provider-envelope'},messages[1]])
    assert digest!=input_sha256(list(reversed(messages)))
    assert digest!=input_sha256([{'role':'user','content':'固定契约前缀'},messages[1]])
    assert digest!=input_sha256([messages[0],{'role':'user','content':'{"a": 1}'}])
    with pytest.raises(ValueError):input_sha256([{'role':'user','content':['not text']}])


def test_same_input_main_and_light_generations_are_paired_without_leaking_context(client,monkeypatch):
    t,p,light=setup(client)
    calls=[]
    monkeypatch.setattr(main,'call_model',valid_model(calls))
    response=generate(client,t);assert response.status_code==200,response.text
    response=enable(client,t,light);assert response.status_code==200,response.text
    response=generate(client,t);assert response.status_code==200,response.text
    assert [pid for pid,_ in calls]==[p['id'],light['id']]
    assert calls[0][1]==calls[1][1]
    digest=input_sha256(calls[0][1])
    raw_task=copy.deepcopy(main.store.get('task',t['id']))
    raw_ledger=copy.deepcopy(main.store.get('task_budget',t['id']))
    ops=[entry for entry in raw_task['planning_runs'] if entry.get('kind')=='cases']
    assert len(ops)==2 and [entry['case_input_sha256'] for entry in ops]==[digest,digest]
    assert [entry['routing']['selected_role'] for entry in ops]==['main','light']
    def forbidden(*args,**kwargs):
        pytest.fail('对比读取不得写入、解密、调用模型或查询服务')
    monkeypatch.setattr(main.store,'put',forbidden)
    monkeypatch.setattr(main,'save_task',forbidden)
    monkeypatch.setattr(main.store,'secret',forbidden)
    assert read(client,t,t['revision']+1).status_code==409
    response=read(client,t);assert response.status_code==200,response.text
    value=response.json()
    assert value['schema_version']==1 and value['task_id']==t['id'] and value['task_revision']==t['revision']
    assert value['verification']=='saved_case_proposal_routes_only'
    assert all(value[key] is False for key in ('network_requested','ledger_changed','business_quality_verified','savings_verified'))
    assert value['excluded_history_present']==raw_ledger['excluded_history_present']
    assert value['unmatched_legacy_runs']==0 and value['excluded_case_entries']==0 and len(value['groups'])==1
    group=value['groups'][0]
    assert group['input_sha256']==digest and group['revision']==t['revision'] and group['paired'] is True
    for role,expected in [('main',Decimal('0.00012')),('light',Decimal('0.000012'))]:
        side=group[role]
        assert side['operations']==1 and side['succeeded']==1
        assert side['paused']==side['interrupted']==side['active']==side['extra_calls']==0
        metrics=side['metrics']
        assert (metrics['calls'],metrics['returned'],metrics['failed_or_interrupted'],metrics['pending'],metrics['outcome_unknown'])==(1,1,0,0,0)
        assert metrics['tokens']=={'input':{'known':100,'missing':0},'output':{'known':10,'missing':0},'total':{'known':110,'missing':0}}
        assert Decimal(metrics['estimated_usd'])==expected and Decimal(metrics['declared_bill_usd'])==0
        assert metrics['known_cost_count']==1 and metrics['unknown_cost_count']==0
    assert 'fake-light-key' not in response.text and 'not-a-real-key' not in response.text
    assert p['id'] not in response.text and light['id'] not in response.text
    assert 'light-model' not in response.text and '明确的测试规则' not in response.text and '正常文字请求' not in response.text
    assert main.store.get('task',t['id'])==raw_task and main.store.get('task_budget',t['id'])==raw_ledger


def test_comparison_without_history_returns_empty_groups_and_never_creates_ledger(client,monkeypatch):
    task=approved(client);p=provider(client)
    task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'assistant_provider_id':p['id']}}).json()
    real_ledger=copy.deepcopy(main.store.get('task_budget',task['id']))
    assert real_ledger is not None and real_ledger['entries']==[]
    original_get=main.store.get
    def missing_ledger(kind,identity):
        assert kind in {'task','task_budget'},'只读对比不得查询服务或其它任务数据'
        if kind=='task_budget' and identity==task['id']:return None
        return original_get(kind,identity)
    def forbidden(*args,**kwargs):
        pytest.fail('无历史对比不得写入、解密、调用模型或Dify')
    monkeypatch.setattr(main.store,'get',missing_ledger)
    monkeypatch.setattr(main.store,'put',forbidden)
    monkeypatch.setattr(main,'save_task',forbidden)
    monkeypatch.setattr(main.store,'secret',forbidden)
    response=read(client,task);assert response.status_code==200,response.text
    value=response.json()
    assert value['schema_version']==1 and value['task_id']==task['id'] and value['task_revision']==task['revision']
    assert value['verification']=='saved_case_proposal_routes_only'
    assert all(value[key] is False for key in ('network_requested','ledger_changed','business_quality_verified','savings_verified'))
    assert value['excluded_history_present'] is False and value['unmatched_legacy_runs']==0
    assert value['excluded_case_entries']==0 and value['groups']==[]
    assert original_get('task_budget',task['id'])==real_ledger


def test_saved_cases_run_without_digest_is_counted_as_legacy_and_not_mixed(client,monkeypatch):
    t,p,light=setup(client);monkeypatch.setattr(main,'call_model',valid_model())
    assert generate(client,t).status_code==200
    raw=copy.deepcopy(main.store.get('task',t['id']))
    op=next(entry for entry in reversed(raw['planning_runs']) if entry.get('kind')=='cases')
    op.pop('case_input_sha256');op.pop('routing',None)
    main.store.put('task',t['id'],raw)
    ledger=copy.deepcopy(main.store.get('task_budget',t['id']))
    assert any(entry.get('operation_id')==op['id'] for entry in ledger['entries'])
    response=read(client,t);assert response.status_code==200,response.text
    value=response.json()
    assert value['unmatched_legacy_runs']==1 and value['excluded_case_entries']==1 and value['groups']==[]
    assert main.store.get('task',t['id'])==raw and main.store.get('task_budget',t['id'])==ledger


def test_historical_revisions_are_retained_after_revision_bump_without_mixing(client,monkeypatch):
    t,p,light=setup(client);calls=[]
    monkeypatch.setattr(main,'call_model',valid_model(calls))
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    old_digest=input_sha256(calls[0][1])
    assert calls[0][1]==calls[1][1]
    updated=client.patch(f"/api/tasks/{t['id']}",json={'configuration':{'temperature':0.5}})
    assert updated.status_code==200,updated.text
    t2=updated.json()
    assert t2['revision']==t['revision']+1 and t2['requirements_confirmed']
    response=generate(client,t2);assert response.status_code==200,response.text
    new_digest=input_sha256(calls[2][1]);assert new_digest!=old_digest
    assert read(client,t,t['revision']).status_code==409
    response=read(client,t2);assert response.status_code==200,response.text
    value=response.json()
    assert value['task_revision']==t2['revision'] and len(value['groups'])==2
    newest,historical=value['groups']
    assert (newest['revision'],newest['input_sha256'])==(t2['revision'],new_digest)
    assert newest['main']['operations']==0 and newest['light']['operations']==1 and newest['light']['succeeded']==1
    assert newest['light']['metrics']['calls']==1 and not newest['paired']
    assert (historical['revision'],historical['input_sha256'])==(t['revision'],old_digest)
    assert historical['paired'] is True
    assert historical['main']['operations']==1 and historical['main']['metrics']['calls']==1
    assert historical['light']['operations']==1 and historical['light']['metrics']['calls']==1
    assert old_digest in response.text and new_digest in response.text


def test_light_upgrade_counts_whole_operation_under_starting_role_and_extra_call(client,monkeypatch):
    t,p,light=setup(client);calls=[]
    async def model(selected,key,messages,**kwargs):
        calls.append((selected['id'],copy.deepcopy(messages)))
        if selected['id']==light['id']:return 'NOT JSON PRIVATE-EXCERPT',USAGE
        return json.dumps(candidate()),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert upgrade(client,t,light).status_code==200
    response=generate(client,t);assert response.status_code==200,response.text
    assert [pid for pid,_ in calls]==[p['id'],light['id'],p['id']]
    assert calls[0][1]==calls[1][1]==calls[2][1]
    digest=input_sha256(calls[0][1])
    task=main.get_task(t['id'])
    ops=[entry for entry in task['planning_runs'] if entry.get('kind')=='cases']
    assert len(ops)==2 and all(entry.get('case_input_sha256')==digest for entry in ops)
    assert ops[1]['routing']['selected_role']=='light' and ops[1]['routing'].get('final_role')=='main_upgrade'
    ledger=main.budgets.get(t['id'])
    upgraded=[entry for entry in ledger['entries'] if entry.get('operation_id')==ops[1]['id']]
    assert len(upgraded)==2 and {entry['provider_id'] for entry in upgraded}=={light['id'],p['id']}
    assert all(entry['revision']==t['revision'] and entry['kind']=='cases' for entry in upgraded)
    response=read(client,t);assert response.status_code==200,response.text
    value=response.json();assert value['unmatched_legacy_runs']==0 and len(value['groups'])==1
    group=value['groups'][0]
    assert group['input_sha256']==digest and group['paired'] is True
    assert group['main']['operations']==1 and group['main']['succeeded']==1
    assert group['main']['metrics']['calls']==1 and group['main']['extra_calls']==0
    side=group['light']
    assert side['operations']==1 and side['succeeded']==1 and side['extra_calls']==1
    metrics=side['metrics']
    assert (metrics['calls'],metrics['returned'],metrics['failed_or_interrupted'],metrics['pending'])==(2,2,0,0)
    assert metrics['tokens']['total']=={'known':220,'missing':0}
    assert Decimal(metrics['estimated_usd'])==sum((Decimal(entry['charged_usd']) for entry in upgraded),Decimal(0))
    assert 'NOT JSON PRIVATE-EXCERPT' not in response.text
    assert p['id'] not in response.text and light['id'] not in response.text


@pytest.mark.parametrize('known_usage',[True,False])
def test_failed_dispatch_preserves_known_or_unknown_usage_without_pairing(client,monkeypatch,known_usage):
    t,p,light=setup(client);assert enable(client,t,light).status_code==200
    async def model(selected,key,messages,**kwargs):
        raise ProviderError('PRIVATE-PROVIDER-ERROR',usage=USAGE if known_usage else None)
    monkeypatch.setattr(main,'call_model',model)
    response=generate(client,t);assert response.status_code==422,response.text
    task=main.get_task(t['id']);op=task['planning_runs'][-1]
    assert op['routing']['selected_role']=='light' and op['status']=='paused'
    entries=main.budgets.get(t['id'])['entries'];assert len(entries)==1
    entry=entries[0]
    assert entry['operation_id']==op['id'] and entry['kind']=='cases' and entry['revision']==t['revision']
    response=read(client,t);assert response.status_code==200,response.text
    value=response.json();assert value['unmatched_legacy_runs']==0 and len(value['groups'])==1
    group=value['groups'][0]
    assert group['input_sha256']==op['case_input_sha256'] and group['paired'] is False
    assert group['main']['operations']==0 and group['main']['metrics']['calls']==0
    side=group['light']
    assert side['operations']==1 and side['paused']==1 and side['succeeded']==0 and side['extra_calls']==0
    metrics=side['metrics']
    assert metrics['calls']==1 and metrics['returned']==0 and metrics['failed_or_interrupted']==1 and metrics['pending']==0
    if known_usage:
        assert metrics['known_cost_count']==1 and metrics['unknown_cost_count']==0
        assert Decimal(metrics['estimated_usd'])==Decimal('0.000012')
    else:
        assert metrics['known_cost_count']==0 and metrics['unknown_cost_count']==1
        assert Decimal(metrics['estimated_usd'])==0 and Decimal(metrics['held_usd'])>0
    assert 'PRIVATE-PROVIDER-ERROR' not in response.text
    assert 'fake-light-key' not in response.text and light['id'] not in response.text


def test_groups_isolate_digest_and_revision_and_count_only_matching_cases_entries():
    task={'id':'task-1','revision':2,'planning_runs':[run('m1',D1,'main',revision=2),run('l1',D1,'light',revision=2),run('m2',D2,'main',revision=2),run('old',D1,'light',revision=1),run('nodisp',D1,'main',status='paused',revision=2)]}
    ledger={'id':'task-1','excluded_history_present':True,'entries':[row('e1','m1'),row('e2','l1'),row('e3','m2'),row('e4','old',revision=1)]}
    before_task=copy.deepcopy(task);before_ledger=copy.deepcopy(ledger)
    value=compare(task,ledger)
    assert value['excluded_history_present'] is True and value['unmatched_legacy_runs']==0 and value['excluded_case_entries']==0
    assert [(group['revision'],group['input_sha256']) for group in value['groups']]==[(2,D1),(2,D2),(1,D1)]
    first,second,historical=value['groups']
    assert first['paired'] is True
    assert (first['main']['operations'],first['main']['succeeded'],first['main']['paused'])==(2,1,1)
    assert first['main']['metrics']['calls']==1 and first['main']['extra_calls']==0
    assert first['light']['operations']==1 and first['light']['metrics']['calls']==1
    assert second['paired'] is False and second['main']['operations']==1 and second['light']['operations']==0
    assert second['light']['metrics']['calls']==0 and second['light']['metrics']['tokens']['total']=={'known':0,'missing':0}
    assert historical['paired'] is False and historical['main']['operations']==0 and historical['main']['metrics']['calls']==0
    assert historical['light']['operations']==1 and historical['light']['succeeded']==1 and historical['light']['metrics']['calls']==1
    assert historical['light']['metrics']['tokens']['total']=={'known':12,'missing':0}
    assert task==before_task and ledger==before_ledger


def test_no_dispatch_or_in_flight_only_never_pairs_and_active_op_does_not_pair():
    task={'id':'task-1','revision':2,'planning_runs':[run('m',D1,'main'),run('l',D1,'light',status='running')]}
    ledger={'id':'task-1','entries':[row('e1','m',status='reserved',charged_usd=None,reserved_usd='0.3',usage=None,elapsed_seconds=None)]}
    group=compare(task,ledger)['groups'][0]
    assert group['paired'] is False
    assert group['main']['metrics']['calls']==1 and group['main']['metrics']['pending']==1 and group['main']['metrics']['returned']==0
    assert group['light']['operations']==1 and group['light']['active']==1
    assert group['light']['metrics']['calls']==0 and group['light']['metrics']['pending']==0
    ledger['entries'].append(row('e2','l',status='reserved',charged_usd=None,reserved_usd='0.2',usage=None,elapsed_seconds=None))
    group=compare(task,ledger)['groups'][0]
    assert group['paired'] is False and group['light']['metrics']['pending']==1
    ledger['entries'][0].update(status='settled',charged_usd='0.1',cost_basis='reported_usage',usage={'prompt_tokens':10,'completion_tokens':2,'total_tokens':12})
    group=compare(task,ledger)['groups'][0]
    assert group['paired'] is False
    ledger['entries'][1].update(status='settled',charged_usd='0.1',cost_basis='reported_usage',usage={'prompt_tokens':10,'completion_tokens':2,'total_tokens':12})
    group=compare(task,ledger)['groups'][0]
    assert group['paired'] is False  # active light op cannot make paired true even with a settled record
    assert group['light']['active']==1 and group['light']['metrics']['calls']==1 and group['light']['metrics']['returned']==1
    task['planning_runs'][1]['status']='succeeded'
    group=compare(task,ledger)['groups'][0]
    assert group['paired'] is True
    task['planning_runs'][0]['status']='running'
    group=compare(task,ledger)['groups'][0]
    assert group['paired'] is False  # active main op with settled record breaks pairing
    assert group['main']['active']==1 and group['main']['metrics']['calls']==1
    task['planning_runs'][0]['status']='succeeded'
    assert compare(task,ledger)['groups'][0]['paired'] is True


def test_orphan_cases_ledger_rows_are_excluded_not_counted_and_unmatched_legacy_kept():
    task={'id':'task-1','revision':2,'planning_runs':[run('m',D1,'main'),{'id':'legacy','kind':'cases','revision':2,'status':'succeeded'}]}
    private='PRIVATE-RAW-CONTENT'
    ledger={'id':'task-1','excluded_history_present':False,'entries':[row('good','m'),row('orphan','missing-op'),row('legacy-link','legacy'),row('empty-op',None),row('other-plan','other-plan',kind='plan',private=private),row('other-interview','m-other',kind='interview',private=private)]}
    before_task=copy.deepcopy(task);before_ledger=copy.deepcopy(ledger)
    value=compare(task,ledger)
    assert value['unmatched_legacy_runs']==1 and value['excluded_case_entries']==3 and len(value['groups'])==1
    group=value['groups'][0]
    assert group['main']['operations']==1 and group['main']['metrics']['calls']==1 and group['main']['metrics']['returned']==1
    assert group['light']['operations']==0 and not group['paired']
    text=json.dumps(value,ensure_ascii=False)
    assert private not in text and 'fixture-service' not in text and 'fixture-model' not in text
    assert task==before_task and ledger==before_ledger


@pytest.mark.parametrize('patch',[{'kind':'plan'},{'revision':1},{'revision':'2'},{'revision':3}])
def test_selected_operation_entry_with_wrong_kind_or_revision_rejects_whole_result(patch):
    task={'id':'task-1','revision':2,'planning_runs':[run('m',D1,'main')]}
    ledger={'id':'task-1','excluded_history_present':False,'entries':[row('good','m'),row('bad','m',**patch)]}
    before_task=copy.deepcopy(task);before_ledger=copy.deepcopy(ledger)
    with pytest.raises(HTTPException) as error:compare(task,ledger)
    assert error.value.status_code in {409,422}
    assert 'bad' not in error.value.detail and 'plan' not in error.value.detail
    assert task==before_task and ledger==before_ledger


def test_metrics_reuse_full_metric_fields_for_bills_unknown_tokens_and_failures():
    task={'id':'task-1','revision':2,'planning_runs':[run('m',D1,'main'),run('l',D1,'light')]}
    ledger={'entries':[row('a','m',charged_usd='0.2',call_status='failed_or_interrupted',usage=None,elapsed_seconds=None),
        row('b','l',status='unknown',call_status='failed_or_interrupted',charged_usd=None,reserved_usd=None,usage=None,elapsed_seconds=None),
        row('c','l',status='reconciled',call_status='returned',charged_usd='0.4',cost_basis='user_declared_bill',usage={'prompt_tokens':3,'completion_tokens':4})]}
    group=compare(task,ledger)['groups'][0]
    assert group['paired'] is True
    main_metrics=group['main']['metrics']
    assert (main_metrics['calls'],main_metrics['failed_or_interrupted'],main_metrics['known_cost_count'],main_metrics['unknown_cost_count'])==(1,1,1,0)
    assert main_metrics['tokens']=={'input':{'known':0,'missing':1},'output':{'known':0,'missing':1},'total':{'known':0,'missing':1}}
    light_metrics=group['light']['metrics']
    assert (light_metrics['calls'],light_metrics['returned'],light_metrics['failed_or_interrupted'],light_metrics['pending'],light_metrics['outcome_unknown'])==(2,1,1,0,0)
    assert Decimal(light_metrics['declared_bill_usd'])==Decimal('0.4') and light_metrics['unknown_cost_count']==1 and light_metrics['held_unknown_count']==1
    assert light_metrics['tokens']=={'input':{'known':3,'missing':1},'output':{'known':4,'missing':1},'total':{'known':0,'missing':2}}
    assert light_metrics['elapsed_missing']==1 and group['light']['extra_calls']==1


def test_missing_or_unknown_role_or_non_cases_routing_is_rejected_without_model_name_guessing():
    for routing in (None,{'operation':'cases'},{'operation':'cases','selected_role':'model-name-guess'}):
        entry=run('m',D1,'main');entry['routing']=routing
        with pytest.raises(HTTPException) as error:
            compare({'id':'task-1','revision':2,'planning_runs':[entry]},{'entries':[]})
        assert error.value.status_code in {409,422} and 'model-name-guess' not in error.value.detail
    entry=run('m',D1,'main');entry['routing']={'operation':'plan','selected_role':'main'}
    with pytest.raises(HTTPException) as error:
        compare({'id':'task-1','revision':2,'planning_runs':[entry]},{'entries':[]})
    assert error.value.status_code in {409,422} and 'plan' not in error.value.detail
    legacy={'id':'old','kind':'cases','revision':2,'status':'succeeded'}
    value=compare({'id':'t','revision':2,'planning_runs':[legacy]},{'entries':[]})
    assert value['unmatched_legacy_runs']==1 and value['excluded_case_entries']==0 and value['groups']==[]


def test_dirty_duplicate_and_oversize_records_fail_safely_without_raw_values(monkeypatch):
    task={'id':'task-1','revision':2,'planning_runs':[run('m',D1,'main')]}
    with pytest.raises(HTTPException) as error:
        compare({'id':'task-1','revision':2,'planning_runs':[run('private-id',D1),run('private-id',D2)]},{'entries':[]})
    assert error.value.status_code==409 and 'private-id' not in error.value.detail
    with pytest.raises(HTTPException) as error:
        compare(task,{'entries':[row('private-entry','m'),row('private-entry','m')]})
    assert error.value.status_code==409 and 'private-entry' not in error.value.detail
    with pytest.raises(HTTPException) as error:
        compare({'id':'task-1','revision':2,'planning_runs':[{**run('m',D1),'case_input_sha256':'private-digest'}]},{'entries':[]})
    assert error.value.status_code==422 and 'private-digest' not in error.value.detail
    with pytest.raises(HTTPException) as error:
        compare(task,{'entries':[row('e','m',charged_usd='private-amount')]})
    assert error.value.status_code==422 and 'private-amount' not in error.value.detail
    with pytest.raises(HTTPException) as error:
        compare(task,{'entries':[row('e','m',status='future-private-status')]})
    assert error.value.status_code==422 and 'future-private-status' not in error.value.detail
    with pytest.raises(HTTPException) as error:
        compare(task,{'entries':[]},task_id='other-task')
    assert error.value.status_code==422 and 'other-task' not in error.value.detail
    with pytest.raises(HTTPException) as error:
        compare(task,{'id':'other-ledger','entries':[]})
    assert error.value.status_code==422 and 'other-ledger' not in error.value.detail
    with pytest.raises(HTTPException):
        compare(task,{'id':'task-1','excluded_history_present':'yes','entries':[]})
    with pytest.raises(HTTPException):
        compare({'id':'task-1','revision':2,'planning_runs':[run('future',D1,revision=3)]},{'entries':[]})
    with pytest.raises(HTTPException):
        compare(task,{'entries':[row('future-entry','unknown',revision=3)]})
    monkeypatch.setattr(comparison_module,'MAX_RUNS',1)
    with pytest.raises(HTTPException) as error:
        compare({'id':'task-1','revision':2,'planning_runs':[run('a',D1),run('b',D2)]},{'entries':[]})
    assert error.value.status_code==422
    monkeypatch.setattr(comparison_module,'MAX_RUNS',2000)
    monkeypatch.setattr(comparison_module,'MAX_RECORDS',1)
    with pytest.raises(HTTPException) as error:
        compare(task,{'entries':[row('e1','m'),row('e2','m')]})
    assert error.value.status_code==422
    monkeypatch.setattr(comparison_module,'MAX_RECORDS',5000)
    monkeypatch.setattr(comparison_module,'MAX_GROUPS',1)
    with pytest.raises(HTTPException) as error:
        compare({'id':'task-1','revision':2,'planning_runs':[run('a',D1),run('b',D2)]},{'entries':[]})
    assert error.value.status_code==422
