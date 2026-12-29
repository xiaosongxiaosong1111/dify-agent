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
from app.case_proposals import digest as proposal_digest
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


def u_run(identity,digest,status='succeeded',revision=2,triggered=False,final_role=None,initial='fixture-light',target='fixture-main'):
    return {'id':identity,'kind':'cases','revision':revision,'status':status,'case_input_sha256':digest,
            'provider_id':target if triggered else initial,
            'routing':{'operation':'cases','selected_role':'light','policy_revision':1,
                       'upgrade':{'policy':'json_parse_once_known_usage','initial_provider_id':initial,'main_provider_id':target,'max_model_http_requests':2,'triggered':triggered},
                       'final_role':final_role if final_role is not None else ('main_upgrade' if triggered else 'light')}}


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
    upgrade_info=side['upgrade']
    assert (upgrade_info['triggered_operations'],upgrade_info['succeeded_after_upgrade'],upgrade_info['in_progress_after_upgrade'],upgrade_info['not_succeeded_after_upgrade'])==(1,1,0,0)
    assert upgrade_info['unrecorded_operations']==0 and upgrade_info['triggered_without_transfer_ledger']==0
    assert upgrade_info['transfer_metrics']['calls']==1 and upgrade_info['transfer_metrics']['returned']==1
    assert upgrade_info['transfer_metrics']['tokens']['total']=={'known':110,'missing':0}
    transfer_entry=next(entry for entry in upgraded if entry['provider_id']==p['id'])
    assert Decimal(upgrade_info['transfer_metrics']['estimated_usd'])==Decimal(transfer_entry['charged_usd'])
    assert (upgrade_info['upgrade_extra_calls'],upgrade_info['ordinary_retry_calls'],upgrade_info['unattributed_extra_calls'])==(1,0,0)
    assert 'NOT JSON PRIVATE-EXCERPT' not in response.text
    assert p['id'] not in response.text and light['id'] not in response.text


def test_light_upgrade_local_name_does_not_shadow_helper(client,monkeypatch):
    t,p,light=setup(client);calls=[]
    async def model(selected,key,messages,**kwargs):
        calls.append(selected['id'])
        if selected['id']==light['id']:return 'NOT JSON',USAGE
        return json.dumps(candidate()),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert upgrade(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    value=read(client,t).json()
    upgrade_info=value['groups'][0]['light']['upgrade']
    assert upgrade_info['triggered_operations']==1 and upgrade_info['succeeded_after_upgrade']==1
    assert upgrade_info['unrecorded_operations']==0


def test_normal_route_same_service_retry_is_recognized_without_upgrade_metadata(client,monkeypatch):
    t,p,light=setup(client);calls=[]
    monkeypatch.setattr(main,'get_settings',lambda:{'max_retries':2,'max_minutes':1,'max_cost_usd':1})
    async def model(selected,key,messages,**kwargs):
        calls.append((selected['id'],copy.deepcopy(messages)))
        if selected['id']==light['id'] and len(calls)==2:return 'NOT JSON PRIVATE-EXCERPT',USAGE
        return json.dumps(candidate()),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    response=generate(client,t);assert response.status_code==200,response.text
    assert [pid for pid,_ in calls]==[p['id'],light['id'],light['id']]
    assert calls[0][1]==calls[1][1]
    digest=input_sha256(calls[0][1])
    task=main.get_task(t['id']);ops=[entry for entry in task['planning_runs'] if entry.get('kind')=='cases']
    assert len(ops)==2 and all(entry.get('case_input_sha256')==digest for entry in ops)
    assert ops[1]['routing']=={'operation':'cases','selected_role':'light','policy_revision':1}
    assert ops[1]['provider_id']==light['id']
    entries=[entry for entry in main.budgets.get(t['id'])['entries'] if entry.get('operation_id')==ops[1]['id']]
    assert len(entries)==2 and {entry['provider_id'] for entry in entries}=={light['id']}
    response=read(client,t);assert response.status_code==200,response.text
    group=response.json()['groups'][0]
    side=group['light']
    assert side['operations']==1 and side['succeeded']==1 and side['extra_calls']==1
    assert (side['metrics']['calls'],side['metrics']['returned'])==(2,2)
    upgrade_info=side['upgrade']
    assert (upgrade_info['unrecorded_operations'],upgrade_info['triggered_operations'])==(0,0)
    assert (upgrade_info['upgrade_extra_calls'],upgrade_info['ordinary_retry_calls'],upgrade_info['unattributed_extra_calls'])==(0,1,0)
    assert upgrade_info['transfer_metrics']['calls']==0
    main_upgrade=group['main']['upgrade']
    assert (main_upgrade['unrecorded_operations'],main_upgrade['ordinary_retry_calls'],main_upgrade['unattributed_extra_calls'])==(0,0,0)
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


def test_upgrade_success_and_cost_subtotal_reuse_metric_without_double_count():
    task={'id':'task-1','revision':2,'planning_runs':[u_run('l',D1,triggered=True)]}
    ledger={'entries':[row('a','l',provider_id='fixture-light',charged_usd='0.1'),
                       row('b','l',provider_id='fixture-main',charged_usd='0.2')]}
    side=compare(task,ledger)['groups'][0]['light']
    upgrade=side['upgrade']
    assert side['operations']==1 and side['succeeded']==1 and side['extra_calls']==1
    assert side['metrics']['calls']==2 and Decimal(side['metrics']['estimated_usd'])==Decimal('0.3')
    assert (upgrade['triggered_operations'],upgrade['succeeded_after_upgrade'],upgrade['in_progress_after_upgrade'],upgrade['not_succeeded_after_upgrade'])==(1,1,0,0)
    assert upgrade['unrecorded_operations']==0 and upgrade['triggered_without_transfer_ledger']==0
    assert upgrade['transfer_metrics']['calls']==1 and upgrade['transfer_metrics']['returned']==1
    assert Decimal(upgrade['transfer_metrics']['estimated_usd'])==Decimal('0.2')
    assert upgrade['transfer_metrics']['tokens']['total']=={'known':12,'missing':0}
    assert (upgrade['upgrade_extra_calls'],upgrade['ordinary_retry_calls'],upgrade['unattributed_extra_calls'])==(1,0,0)


def test_upgrade_failure_and_in_flight_and_unbooked_are_separated():
    failed_task={'id':'task-1','revision':2,'planning_runs':[u_run('l',D1,status='paused',triggered=True)]}
    failed_ledger={'entries':[row('a','l',provider_id='fixture-light',charged_usd='0.1'),
                              row('b','l',provider_id='fixture-main',charged_usd='0.2',call_status='failed_or_interrupted')]}
    up=compare(failed_task,failed_ledger)['groups'][0]['light']['upgrade']
    assert (up['triggered_operations'],up['succeeded_after_upgrade'],up['in_progress_after_upgrade'],up['not_succeeded_after_upgrade'])==(1,0,0,1)
    assert up['transfer_metrics']['calls']==1 and up['transfer_metrics']['failed_or_interrupted']==1
    assert Decimal(up['transfer_metrics']['estimated_usd'])==Decimal('0.2')
    assert (up['upgrade_extra_calls'],up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(1,0,0)

    unbooked_task={'id':'task-1','revision':2,'planning_runs':[u_run('l',D1,status='running',triggered=True)]}
    unbooked={'entries':[row('a','l',provider_id='fixture-light')]}
    side=compare(unbooked_task,unbooked)['groups'][0]['light']
    up=side['upgrade']
    assert (up['triggered_operations'],up['in_progress_after_upgrade'],up['triggered_without_transfer_ledger'])==(1,1,1)
    assert up['transfer_metrics']['calls']==0 and up['transfer_metrics']['returned']==0
    assert side['extra_calls']==0 and up['upgrade_extra_calls']==0

    inflight={'entries':[row('a','l',provider_id='fixture-light'),
                         row('b','l',provider_id='fixture-main',status='reserved',charged_usd=None,reserved_usd='0.3')]}
    side=compare(unbooked_task,inflight)['groups'][0]['light']
    up=side['upgrade']
    assert (up['triggered_operations'],up['in_progress_after_upgrade'],up['triggered_without_transfer_ledger'])==(1,1,0)
    assert up['transfer_metrics']['calls']==1 and up['transfer_metrics']['pending']==1
    assert Decimal(up['transfer_metrics']['held_usd'])==Decimal('0.3')
    assert (up['upgrade_extra_calls'],up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(1,0,0)


def test_ordinary_retry_and_legacy_unknown_and_main_extra_are_not_confused():
    retry_task={'id':'task-1','revision':2,'planning_runs':[u_run('l',D1,triggered=False)]}
    retry_ledger={'entries':[row('a','l',provider_id='fixture-light'),row('b','l',provider_id='fixture-light')]}
    up=compare(retry_task,retry_ledger)['groups'][0]['light']['upgrade']
    assert up['triggered_operations']==0 and up['unrecorded_operations']==0 and up['transfer_metrics']['calls']==0
    assert (up['upgrade_extra_calls'],up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(0,1,0)

    legacy_task={'id':'task-1','revision':2,'planning_runs':[run('l',D1,'light')]}
    legacy_ledger={'entries':[row('a','l',provider_id='fixture-light'),row('b','l',provider_id='fixture-main')]}
    up=compare(legacy_task,legacy_ledger)['groups'][0]['light']['upgrade']
    assert up['unrecorded_operations']==1 and up['triggered_operations']==0 and up['transfer_metrics']['calls']==0
    assert (up['upgrade_extra_calls'],up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(0,0,1)

    main_task={'id':'task-1','revision':2,'planning_runs':[run('m',D1,'main')]}
    main_ledger={'entries':[row('a','m',provider_id='fixture-service'),row('b','m',provider_id='fixture-service')]}
    up=compare(main_task,main_ledger)['groups'][0]['main']['upgrade']
    assert up['triggered_operations']==0 and up['ordinary_retry_calls']==0 and up['unattributed_extra_calls']==1
    assert up['unrecorded_operations']==1

    normal_main={'id':'task-1','revision':2,'planning_runs':[{**run('m',D1,'main'),'provider_id':'fixture-service'}]}
    up=compare(normal_main,main_ledger)['groups'][0]['main']['upgrade']
    assert (up['unrecorded_operations'],up['triggered_operations'],up['upgrade_extra_calls'])==(0,0,0)
    assert (up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(1,0)
    assert up['transfer_metrics']['calls']==0
    mismatch={'entries':[row('a','m',provider_id='fixture-service'),row('b','m',provider_id='fixture-other')]}
    up=compare(normal_main,mismatch)['groups'][0]['main']['upgrade']
    assert (up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(0,1)
    missing={'entries':[row('a','m',provider_id='fixture-service'),row('b','m',provider_id='fixture-service')]}
    missing['entries'][1].pop('provider_id')
    up=compare(normal_main,missing)['groups'][0]['main']['upgrade']
    assert (up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(0,1)

    normal_light={'id':'task-1','revision':2,'planning_runs':[{**run('l',D1,'light'),'provider_id':'fixture-light'}]}
    up=compare(normal_light,{'entries':[row('a','l',provider_id='fixture-light'),row('b','l',provider_id='fixture-light')]})['groups'][0]['light']['upgrade']
    assert (up['unrecorded_operations'],up['ordinary_retry_calls'],up['unattributed_extra_calls'])==(0,1,0)


def test_contradictory_or_malformed_upgrade_evidence_is_rejected_without_raw_leak():
    base_task={'id':'task-1','revision':2,'planning_runs':[u_run('l',D1,triggered=True)]}
    base_ledger={'entries':[row('a','l',provider_id='fixture-light'),row('b','l',provider_id='fixture-main')]}
    assert compare(copy.deepcopy(base_task),copy.deepcopy(base_ledger))['groups'][0]['light']['upgrade']['succeeded_after_upgrade']==1

    def rejected(task_change=None,ledger_change=None):
        task=copy.deepcopy(base_task);ledger=copy.deepcopy(base_ledger)
        if task_change:task_change(task['planning_runs'][0])
        if ledger_change:ledger_change(ledger)
        with pytest.raises(HTTPException) as error:compare(task,ledger)
        assert error.value.status_code in {409,422}
        assert 'fixture-light' not in error.value.detail and 'fixture-main' not in error.value.detail

    rejected(lambda op:op['routing'].__setitem__('final_role','light'))
    rejected(lambda op:op['routing']['upgrade'].__setitem__('triggered',False))
    rejected(lambda op:op['routing']['upgrade'].__setitem__('triggered','yes'))
    rejected(lambda op:op['routing']['upgrade'].pop('main_provider_id'))
    rejected(lambda op:op['routing']['upgrade'].__setitem__('main_provider_id','fixture-light'))
    rejected(lambda op:op['routing'].__setitem__('selected_role','main'))
    rejected(lambda op:op['routing'].pop('final_role'))
    rejected(lambda op:op['routing'].pop('upgrade'))
    rejected(lambda op:op['routing'].__setitem__('upgrade',None))
    rejected(lambda op:op.__setitem__('provider_id','fixture-other'))
    rejected(lambda op:op.__setitem__('provider_id','fixture-light'))
    rejected(lambda op:op.pop('provider_id'))
    rejected(lambda op:op.__setitem__('provider_id',None))
    rejected(ledger_change=lambda ledger:ledger['entries'].pop())
    rejected(ledger_change=lambda ledger:ledger['entries'][1].__setitem__('provider_id','fixture-other'))
    rejected(ledger_change=lambda ledger:ledger['entries'][1].pop('provider_id'))

    nontriggered={'id':'task-1','revision':2,'planning_runs':[u_run('l',D1,triggered=False)]}
    with pytest.raises(HTTPException) as error:
        compare(nontriggered,{'entries':[row('a','l',provider_id='fixture-light'),row('b','l',provider_id='fixture-main')]})
    assert error.value.status_code in {409,422} and 'fixture-main' not in error.value.detail
    changed=copy.deepcopy(nontriggered);changed['planning_runs'][0]['provider_id']='fixture-main'
    with pytest.raises(HTTPException) as error:compare(changed,{'entries':[row('a','l',provider_id='fixture-light')]})
    assert error.value.status_code in {409,422} and 'fixture-main' not in error.value.detail
    missing=copy.deepcopy(nontriggered);missing['planning_runs'][0].pop('provider_id')
    with pytest.raises(HTTPException) as error:compare(missing,{'entries':[row('a','l',provider_id='fixture-light')]})
    assert error.value.status_code in {409,422}


def manual(description):return {'mode':'manual','description':description}
def item_case(name,query,expectation=None,followups=None):
    case=copy.deepcopy(candidate()['items'][0]['case'])
    case['name']=name;case['input']={'query':query}
    case['expectation']=expectation or manual('检查回答是否遵守已确认规则，不补造资料事实。')
    if followups is not None:case['followups']=copy.deepcopy(followups)
    return case
def candidate_cases(cases,open_issues=None):
    value=candidate();base=value['items'][0];items=[]
    for index,case in enumerate(cases,1):
        item=copy.deepcopy(base);item['id']=f'normal{index}';item['category']='conversation' if case.get('followups') else 'normal';item['case']=copy.deepcopy(case);items.append(item)
    value['items']=items
    if open_issues is not None:value['open_issues']=copy.deepcopy(open_issues)
    return value
def setup_app(client,app_type):
    t=approved(client,app_type=app_type);p=provider(client)
    t=client.patch(f"/api/tasks/{t['id']}",json={'configuration':{'assistant_provider_id':p['id']}}).json()
    light=client.post('/api/providers',json={'name':'轻量用途技术模型','provider':'custom','base_url':'https://light.example.com/v1','model':'light-model','role':'light','api_key':'fake-light-key','pricing':{'input_per_million_usd':.1,'output_per_million_usd':.2}}).json()
    return t,p,light


def test_candidate_comparison_reports_rule_changes_open_issues_without_echo_or_ledger_write(client,monkeypatch):
    t,p,light=setup(client);calls=[]
    main_value=candidate_cases([item_case('PRIVATE-NAME-MAIN','PRIVATE-INPUT-SHARED',manual('PRIVATE-RULE-MAIN'))],
                               [{'question':'PRIVATE-QUESTION-MAIN','recommendation':'PRIVATE-RECOMMEND-MAIN'}])
    light_value=candidate_cases([item_case('PRIVATE-NAME-LIGHT','PRIVATE-INPUT-SHARED',manual('PRIVATE-RULE-LIGHT'))],
                                [{'question':'Q2','recommendation':'R2'},{'question':'Q3','recommendation':'R3'}])
    async def model(selected,key,messages,**kwargs):
        calls.append((selected['id'],copy.deepcopy(messages)))
        return json.dumps(main_value if selected['id']==p['id'] else light_value),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    assert calls[0][1]==calls[1][1]
    raw_task=copy.deepcopy(main.store.get('task',t['id']));raw_ledger=copy.deepcopy(main.store.get('task_budget',t['id']))
    raw_proposals=copy.deepcopy([r for r in main.store.list('case_proposal') if r.get('task_id')==t['id']])
    assert len(raw_proposals)==2
    def forbidden(*args,**kwargs):pytest.fail('同输入建议内容对比不得写入、解密、调用模型或Dify')
    monkeypatch.setattr(main.store,'put',forbidden);monkeypatch.setattr(main,'save_task',forbidden);monkeypatch.setattr(main.store,'secret',forbidden)
    response=read(client,t);assert response.status_code==200,response.text
    value=response.json();group=value['groups'][0];comparison=group['candidate_comparison']
    assert comparison=={'status':'compared','reason':None,'main_samples':1,'light_samples':1,
                        'only_main':0,'only_light':0,'same_input_same_rule':0,'same_input_rule_changed':1,
                        'main_open_issues':1,'light_open_issues':2,'main_route':'main','light_route':'light'}
    assert group['paired'] is True and group['main']['metrics']['tokens']['total']=={'known':110,'missing':0}
    assert group['light']['metrics']['tokens']['total']=={'known':110,'missing':0}
    for private in ('PRIVATE-NAME-MAIN','PRIVATE-NAME-LIGHT','PRIVATE-INPUT-SHARED','PRIVATE-RULE-MAIN','PRIVATE-RULE-LIGHT',
                    'PRIVATE-QUESTION-MAIN','PRIVATE-RECOMMEND-MAIN','PRIVATE-QUESTION','明确的测试规则',
                    p['id'],light['id'],'light-model','fake-light-key','not-a-real-key',
                    raw_proposals[0]['id'],raw_proposals[1]['id']):
        assert private not in response.text
    assert value['business_quality_verified'] is False and value['savings_verified'] is False
    assert main.store.get('task',t['id'])==raw_task and main.store.get('task_budget',t['id'])==raw_ledger
    assert [r for r in main.store.list('case_proposal') if r.get('task_id')==t['id']]==raw_proposals


def test_candidate_comparison_ignores_name_and_item_id_and_matches_rule(client,monkeypatch):
    t,p,light=setup(client)
    main_value=candidate_cases([item_case('原名称','同一输入问题')]);main_value['items'][0]['id']='main-display-id'
    light_value=candidate_cases([item_case('改名后的显示名称','同一输入问题')]);light_value['items'][0]['id']='light-display-id'
    async def model(selected,key,messages,**kwargs):
        return json.dumps(main_value if selected['id']==p['id'] else light_value),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    comparison=read(client,t).json()['groups'][0]['candidate_comparison']
    assert comparison['status']=='compared' and comparison['same_input_same_rule']==1
    assert comparison['same_input_rule_changed']==0 and comparison['only_main']==comparison['only_light']==0
    assert comparison['main_open_issues']==comparison['light_open_issues']==0


def test_candidate_comparison_counts_only_main_and_only_light_inputs(client,monkeypatch):
    t,p,light=setup(client)
    shared=manual('共用规则')
    main_value=candidate_cases([item_case('主A','共享输入',shared),item_case('主B','PRIVATE-ONLY-MAIN-INPUT',shared)])
    light_value=candidate_cases([item_case('轻A','共享输入',shared),item_case('轻C','PRIVATE-ONLY-LIGHT-INPUT',shared)])
    async def model(selected,key,messages,**kwargs):
        return json.dumps(main_value if selected['id']==p['id'] else light_value),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    response=read(client,t);assert response.status_code==200,response.text
    comparison=response.json()['groups'][0]['candidate_comparison']
    assert (comparison['main_samples'],comparison['light_samples'])==(2,2)
    assert (comparison['only_main'],comparison['only_light'])==(1,1)
    assert (comparison['same_input_same_rule'],comparison['same_input_rule_changed'])==(1,0)
    assert 'PRIVATE-ONLY-MAIN-INPUT' not in response.text and 'PRIVATE-ONLY-LIGHT-INPUT' not in response.text


def test_candidate_comparison_compares_followup_expectations_in_order(client,monkeypatch):
    t,p,light=setup_app(client,'advanced-chat')
    main_case=item_case('多轮样例','多轮首轮问题',manual('首轮相同规则'),[{'input':{'query':'后续轮次问题'},'expectation':manual('PRIVATE-FOLLOWUP-MAIN')}])
    light_case=item_case('多轮样例改名','多轮首轮问题',manual('首轮相同规则'),[{'input':{'query':'后续轮次问题'},'expectation':manual('PRIVATE-FOLLOWUP-LIGHT')}])
    main_value=candidate_cases([main_case]);light_value=candidate_cases([light_case])
    async def model(selected,key,messages,**kwargs):
        return json.dumps(main_value if selected['id']==p['id'] else light_value),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    response=read(client,t);assert response.status_code==200,response.text
    comparison=response.json()['groups'][0]['candidate_comparison']
    assert comparison['status']=='compared'
    assert (comparison['same_input_same_rule'],comparison['same_input_rule_changed'])==(0,1)
    assert 'PRIVATE-FOLLOWUP-MAIN' not in response.text and 'PRIVATE-FOLLOWUP-LIGHT' not in response.text


def test_candidate_comparison_matches_upgraded_main_route_identity(client,monkeypatch):
    t,p,light=setup(client);calls=[]
    async def model(selected,key,messages,**kwargs):
        calls.append((selected['id'],copy.deepcopy(messages)))
        if selected['id']==light['id']:return 'NOT JSON PRIVATE-EXCERPT',USAGE
        count=sum(1 for pid,_ in calls if pid==p['id'])
        return json.dumps(candidate_cases([item_case('主样例','同一请求',manual(f'主预期{count}'))])),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert upgrade(client,t,light).status_code==200
    response=generate(client,t);assert response.status_code==200,response.text
    assert [pid for pid,_ in calls]==[p['id'],light['id'],p['id']]
    assert calls[0][1]==calls[1][1]==calls[2][1]
    read_response=read(client,t);assert read_response.status_code==200,read_response.text
    value=read_response.json();group=value['groups'][0]
    assert group['input_sha256']==input_sha256(calls[0][1]) and group['paired'] is True
    comparison=group['candidate_comparison']
    assert comparison['status']=='compared' and comparison['reason'] is None
    assert (comparison['main_route'],comparison['light_route'])==('main','light_upgrade')
    assert (comparison['same_input_same_rule'],comparison['same_input_rule_changed'])==(0,1)
    assert 'NOT JSON PRIVATE-EXCERPT' not in read_response.text and '主预期1' not in read_response.text and '主预期2' not in read_response.text
    assert p['id'] not in read_response.text and light['id'] not in read_response.text


def test_candidate_comparison_after_adoption_verifies_original_fields_and_keeps_history(client,monkeypatch):
    t,p,light=setup(client)
    main_value=candidate_cases([item_case('主名称','同一请求')]);light_value=candidate_cases([item_case('轻名称','同一请求')])
    async def model(selected,key,messages,**kwargs):
        return json.dumps(main_value if selected['id']==p['id'] else light_value),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    before=read(client,t).json()['groups'][0]['candidate_comparison']
    assert before['status']=='compared' and before['same_input_same_rule']==1
    record=client.get(f"/api/tasks/{t['id']}/case-proposal").json()['record']
    original_token=record['proposal_token']
    response=client.post(f"/api/tasks/{t['id']}/case-proposal/adopt",json={'revision':t['revision'],'proposal_id':record['id'],
        'proposal_token':original_token,'item_ids':['normal1'],'acknowledge_review':True})
    assert response.status_code==200,response.text
    adopted=response.json();assert adopted['revision']==t['revision']+1 and len(adopted['test_cases'])==1
    stored=next(r for r in main.store.list('case_proposal') if r['id']==record['id'])
    assert stored['status']=='adopted' and stored['proposal_token']==original_token
    # Later-added adoption fields are not part of the original token and are ignored.
    stored['selected_item_ids']=['changed-after-adoption']
    main.store.put('case_proposal',stored['id'],stored)
    after_response=read(client,t,adopted['revision']);assert after_response.status_code==200,after_response.text
    value=after_response.json();assert value['task_revision']==adopted['revision']
    group=value['groups'][0]
    assert group['revision']==t['revision'] and group['paired'] is True
    comparison=group['candidate_comparison']
    assert comparison['status']=='compared' and comparison['same_input_same_rule']==1
    assert comparison['main_samples']==comparison['light_samples']==1


def full_run(identity,digest,role='main',status='succeeded',revision=2,provider=None,model='fixture-model',routing=None):
    value=run(identity,digest,role,status,revision)
    value['provider_id']=provider if provider is not None else ('fixture-main' if role=='main' else 'fixture-light')
    value['model']=model
    if routing is not None:value['routing']=routing
    return value


def proposal_record(task_id,revision,operation,candidate_value=None,*,record_id=None,status='proposed',origin='auto',token=None):
    if origin=='auto':origin={key:copy.deepcopy(operation.get(key)) for key in ('id','provider_id','model','routing')}
    record={'id':record_id or f"proposal-{operation['id']}",'task_id':task_id,'origin_revision':revision,
            'created_at':'2026-01-01T00:00:00Z','status':'proposed','context_stamp':'c'*64,
            'candidate':copy.deepcopy(candidate_value if candidate_value is not None else candidate()),
            'generation_origin':copy.deepcopy(origin)}
    record['proposal_token']=proposal_digest(record)
    if status=='adopted':
        record.update(status='adopted',applied_revision=revision+1,adopted_at='2026-01-02T00:00:00Z',
                      selected_item_ids=['normal1'],added_case_ids=['case-x'],acknowledge_review=True)
    if token is not None:record['proposal_token']=token
    return record


def paired_direct():
    task={'id':'task-1','revision':2,'planning_runs':[
        full_run('main-op',D1,'main',provider='fixture-main'),
        full_run('light-op',D1,'light',provider='fixture-light')]}
    ledger={'id':'task-1','excluded_history_present':False,'entries':[
        row('main-entry','main-op',provider_id='fixture-main'),
        row('light-entry','light-op',provider_id='fixture-light')]}
    return task,ledger


def paired_proposals(task,main_value=None,light_value=None):
    return [proposal_record('task-1',2,task['planning_runs'][0],main_value),
            proposal_record('task-1',2,task['planning_runs'][1],light_value)]


def test_candidate_comparison_direct_compares_counts_without_mutating_inputs():
    task,ledger=paired_direct()
    main_value=candidate_cases([item_case('主一','共享A',manual('同规则')),item_case('主二','PRIVATE-ONLY主',manual('同规则'))],
                               [{'question':'Q1','recommendation':'R1'}])
    light_value=candidate_cases([item_case('轻一','共享A',manual('同规则')),item_case('轻二','共享B',manual('不同规则'))],
                                [{'question':'Q2','recommendation':'R2'},{'question':'Q3','recommendation':'R3'}])
    proposals=paired_proposals(task,main_value,light_value)
    before=(copy.deepcopy(task),copy.deepcopy(ledger),copy.deepcopy(proposals))
    value=compare(task,ledger,proposals=proposals)
    group=value['groups'][0];comparison=group['candidate_comparison']
    assert comparison=={'status':'compared','reason':None,'main_samples':2,'light_samples':2,
                        'only_main':1,'only_light':1,'same_input_same_rule':1,'same_input_rule_changed':0,
                        'main_open_issues':1,'light_open_issues':2,'main_route':'main','light_route':'light'}
    assert (task,ledger,proposals)==before
    assert value['business_quality_verified'] is False and value['savings_verified'] is False
    text=json.dumps(value,ensure_ascii=False)
    assert 'PRIVATE-ONLY主' not in text and '共享' not in text and 'fixture-main' not in text and 'fixture-light' not in text
    assert 'fixture-model' not in text and 'proposal-main-op' not in text and 'proposal-light-op' not in text


def ambiguous_candidate():
    value=candidate_cases([item_case('duplicate-a','重复输入',manual('规则一')),item_case('duplicate-b','重复输入',manual('规则二'))])
    value['items'][0]['id']='duplicate_a';value['items'][1]['id']='duplicate_b'
    return value


@pytest.mark.parametrize('reason,mutate',[
    ('ambiguous_inputs',lambda rec:(rec.__setitem__('candidate',ambiguous_candidate()),
                                   rec.__setitem__('proposal_token',proposal_digest({k:v for k,v in rec.items() if k!='proposal_token'})))),
    ('duplicate_record',None),
    ('missing_record',None),
    ('legacy_record',None),
    ('corrupt_record',None),
    ('mismatch',None),
])
def test_candidate_comparison_not_compared_reasons_keep_existing_usage(reason,mutate):
    task,ledger=paired_direct()
    main_value=candidate_cases([item_case('主','共享输入')]);light_value=candidate_cases([item_case('轻','共享输入')])
    proposals=paired_proposals(task,main_value,light_value)
    if reason=='duplicate_record':proposals.append(proposal_record('task-1',2,task['planning_runs'][0],main_value,record_id='duplicate-main'))
    elif reason=='missing_record':proposals.pop(0)
    elif reason=='legacy_record':proposals[0]=proposal_record('task-1',2,task['planning_runs'][0],main_value,origin=None)
    elif reason=='corrupt_record':
        proposals[0]['candidate']['items'][0]['case']['expectation']['description']='未更新原摘要'
    elif reason=='mismatch':proposals[0]['generation_origin']['provider_id']='fixture-other'
    elif reason=='ambiguous_inputs':mutate(proposals[0])
    value=compare(task,ledger,proposals=proposals)
    group=value['groups'][0];comparison=group['candidate_comparison']
    assert comparison['status']=='not_compared' and comparison['reason']==reason
    for key in ('main_samples','light_samples','only_main','only_light','same_input_same_rule','same_input_rule_changed',
                'main_open_issues','light_open_issues','main_route','light_route'):
        assert comparison[key] is None
    assert group['main']['metrics']['calls']==1 and group['light']['metrics']['calls']==1
    assert group['main']['metrics']['tokens']['total']=={'known':12,'missing':0}
    assert group['light']['metrics']['tokens']['total']=={'known':12,'missing':0}
    assert 'fixture-other' not in json.dumps(value,ensure_ascii=False)


def test_candidate_comparison_missing_legacy_duplicate_mismatch_corrupt_variants():
    task,ledger=paired_direct()
    main_value=candidate_cases([item_case('主','共享输入')]);light_value=candidate_cases([item_case('轻','共享输入')])
    main_record=proposal_record('task-1',2,task['planning_runs'][0],main_value)
    light_record=proposal_record('task-1',2,task['planning_runs'][1],light_value)
    def check(records,expected):
        value=compare(task,ledger,proposals=records)
        assert value['groups'][0]['candidate_comparison']['status']=='not_compared'
        assert value['groups'][0]['candidate_comparison']['reason']==expected
    check([light_record],'missing_record')
    legacy=proposal_record('task-1',2,task['planning_runs'][0],main_value,origin=None)
    check([legacy,light_record],'legacy_record')
    check([main_record,proposal_record('task-1',2,task['planning_runs'][0],main_value,record_id='other-main'),light_record],'duplicate_record')
    for changes in ({'task_id':'other-task'},{'origin_revision':1}):
        changed=copy.deepcopy(main_record);changed.update(changes)
        check([changed,light_record],'mismatch')
    for origin_change in ({'provider_id':'fixture-other'},{'model':'other-model'},{'routing':{'operation':'cases','selected_role':'main','policy_revision':2}}):
        changed=copy.deepcopy(main_record);changed['generation_origin'].update(origin_change)
        check([changed,light_record],'mismatch')
    bad_token=copy.deepcopy(main_record);bad_token['proposal_token']='0'*64
    check([bad_token,light_record],'corrupt_record')
    bad_candidate=proposal_record('task-1',2,task['planning_runs'][0],{'schema_version':1,'items':[],'open_issues':[],'notes':''})
    check([bad_candidate,light_record],'corrupt_record')
    extra=copy.deepcopy(main_record);extra['unexpected-later-field']=True
    check([extra,light_record],'corrupt_record')
    # Adopted records verify against original fields only; altering later-added fields does not break verification.
    adopted=proposal_record('task-1',2,task['planning_runs'][0],main_value,status='adopted')
    adopted['selected_item_ids']=['later-change-ignored']
    assert compare(task,ledger,proposals=[adopted,light_record])['groups'][0]['candidate_comparison']['status']=='compared'
    wrong_token_record=proposal_record('task-1',2,task['planning_runs'][0],main_value)
    wrong_token_record.update(status='adopted',applied_revision=3,adopted_at='2026-01-02T00:00:00Z',
                              selected_item_ids=['normal1'],added_case_ids=['case-x'],acknowledge_review=True)
    wrong_token_record['proposal_token']=proposal_digest({k:v for k,v in wrong_token_record.items() if k!='proposal_token'})
    check([wrong_token_record,light_record],'corrupt_record')


def test_candidate_comparison_not_paired_in_flight_no_or_multiple_success_and_limit():
    task,ledger=paired_direct()
    proposals=paired_proposals(task)
    only_main={'id':'task-1','revision':2,'planning_runs':[task['planning_runs'][0]]}
    only_main_ledger={'id':'task-1','entries':[row('main-entry','main-op',provider_id='fixture-main')]}
    assert compare(only_main,only_main_ledger,proposals=proposals)['groups'][0]['candidate_comparison']['reason']=='not_paired'
    assert compare(only_main,only_main_ledger,proposals=proposals)['groups'][0]['candidate_comparison']['status']=='not_compared'

    active=copy.deepcopy(task);active['planning_runs'].append(full_run('light-active',D1,'light',status='running',provider='fixture-light'))
    value=compare(active,ledger,proposals=proposals)
    group=value['groups'][0]
    assert group['candidate_comparison']['reason']=='in_flight' and group['light']['active']==1
    assert group['light']['metrics']['calls']==1

    pending_ledger=copy.deepcopy(ledger)
    pending_ledger['entries'].append(row('light-reserved','light-op',provider_id='fixture-light',status='reserved',
                                         charged_usd=None,reserved_usd='0.3',usage=None,elapsed_seconds=None))
    value=compare(task,pending_ledger,proposals=proposals)
    group=value['groups'][0]
    assert group['candidate_comparison']['reason']=='in_flight' and group['light']['metrics']['pending']==1

    no_success=copy.deepcopy(task)
    for operation in no_success['planning_runs']:operation['status']='paused'
    value=compare(no_success,ledger,proposals=proposals)
    group=value['groups'][0]
    assert group['paired'] is True and group['candidate_comparison']['reason']=='no_success'
    assert group['main']['succeeded']==group['light']['succeeded']==0

    multiple=copy.deepcopy(task)
    multiple['planning_runs'].append(full_run('main-second',D1,'main',provider='fixture-main'))
    multiple_ledger=copy.deepcopy(ledger)
    multiple_ledger['entries'].append(row('main-second-entry','main-second',provider_id='fixture-main'))
    value=compare(multiple,multiple_ledger,proposals=proposals)
    group=value['groups'][0]
    assert group['candidate_comparison']['reason']=='multiple_success' and group['main']['succeeded']==2
    assert group['main']['metrics']['calls']==2 and group['light']['metrics']['calls']==1

    original_limit=comparison_module.MAX_PROPOSALS
    try:
        comparison_module.MAX_PROPOSALS=1
        value=compare(task,ledger,proposals=proposals)
        assert value['groups'][0]['candidate_comparison']['reason']=='limit_exceeded'
        assert value['groups'][0]['main']['metrics']['calls']==1
    finally:
        comparison_module.MAX_PROPOSALS=original_limit


def test_api_route_ignores_foreign_task_proposals_and_malformed_foreign_origins(client,monkeypatch):
    t,p,light=setup(client)
    value=candidate_cases([item_case('主样例','同一问题')])
    async def model(selected,key,messages,**kwargs):
        return json.dumps(value),USAGE
    monkeypatch.setattr(main,'call_model',model)
    assert generate(client,t).status_code==200
    assert enable(client,t,light).status_code==200
    assert generate(client,t).status_code==200
    raw_task=copy.deepcopy(main.store.get('task',t['id']))
    case_ops=[run for run in raw_task['planning_runs'] if run.get('kind')=='cases']
    assert len(case_ops)==2
    foreign=[]
    for index in range(2001):
        record={'id':f'foreign-proposal-{index}','task_id':'foreign-task','origin_revision':2,
                'status':'proposed','generation_origin':{'id':case_ops[0]['id'] if index==1 else [] if index==0 else f'foreign-op-{index}'},
                'proposal_token':'0'*64,'candidate':{}}
        foreign.append(('case_proposal',record['id'],record))
    main.store.put_many(foreign)
    response=read(client,t);assert response.status_code==200,response.text
    payload=response.json();assert payload['groups'][0]['paired'] is True
    comparison=payload['groups'][0]['candidate_comparison']
    assert comparison['status']=='compared' and comparison['same_input_same_rule']==1
    assert comparison['main_samples']==comparison['light_samples']==1
    own=[r for r in main.store.list('case_proposal') if r.get('task_id')==t['id']]
    assert len(own)==2 and all(r['generation_origin']['id'] in {op['id'] for op in case_ops} for r in own)
    assert 'foreign-proposal' not in response.text and 'foreign-task' not in response.text
