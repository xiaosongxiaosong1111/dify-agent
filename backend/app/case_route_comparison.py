"""Read-only grouping of saved cases proposals by identical initial input digest."""
import hashlib,json
from decimal import InvalidOperation,localcontext
from fastapi import HTTPException
from .assistant_usage_groups import add as add_metric,metric,public

INPUT_SCHEMA_PREFIX='sierra.case-proposal.input.v1\n'
MAX_RUNS=2000
MAX_RECORDS=5000
MAX_GROUPS=100
_ROLES=('main','light')
_STATUS_COUNTS={'succeeded':'succeeded','paused':'paused','interrupted':'interrupted','running':'active','ready_to_confirm':'active'}
_TERMINAL={'succeeded','paused','interrupted'}
_UPGRADE_FINAL_ROLES=('light','main_upgrade')
_BAD='已保存的样例建议或账本缺少可核对的同任务／同修订结构化标识，存在异常字段、重复关联或超出有界范围；未输出部分统计、原文或服务标识。'
_DUPLICATE='已保存的操作或调用标识重复，不能安全分组或逐条计入；未输出部分统计、原文或服务标识。'


class _Dirty(Exception):pass
class _Duplicate(Exception):pass


def input_sha256(messages):
    if not isinstance(messages,list):raise ValueError('消息列表无效')
    rows=[]
    for message in messages:
        if not isinstance(message,dict):raise ValueError('消息结构无效')
        role=message.get('role');content=message.get('content')
        if not isinstance(role,str) or not isinstance(content,str):raise ValueError('消息角色或正文无效')
        rows.append({'role':role,'content':content})
    body=json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    return hashlib.sha256((INPUT_SCHEMA_PREFIX+body).encode('utf-8')).hexdigest()


def _identity(value):
    if not isinstance(value,str) or not value or len(value)>100 or not value.isprintable():raise _Dirty()
    value.encode('utf-8')
    return value


def _digest(value):
    if not isinstance(value,str) or len(value)!=64 or any(ch not in '0123456789abcdef' for ch in value):raise _Dirty()
    return value


def _upgrade():
    return {'unrecorded_operations':0,'triggered_operations':0,'succeeded_after_upgrade':0,
            'in_progress_after_upgrade':0,'not_succeeded_after_upgrade':0,
            'triggered_without_transfer_ledger':0,'transfer_metrics':metric(),
            'upgrade_extra_calls':0,'ordinary_retry_calls':0,'unattributed_extra_calls':0}


def _side():
    return {'operations':0,'succeeded':0,'paused':0,'interrupted':0,'active':0,'extra_calls':0,'metrics':metric(),'upgrade':_upgrade()}


def _public_upgrade(value):
    counts=('unrecorded_operations','triggered_operations','succeeded_after_upgrade',
            'in_progress_after_upgrade','not_succeeded_after_upgrade','triggered_without_transfer_ledger',
            'upgrade_extra_calls','ordinary_retry_calls','unattributed_extra_calls')
    return {**{key:value[key] for key in counts},'transfer_metrics':public(value['transfer_metrics'])}


def _public_side(side):
    return {**{key:side[key] for key in ('operations','succeeded','paused','interrupted','active','extra_calls')},'metrics':public(side['metrics']),'upgrade':_public_upgrade(side['upgrade'])}


def _provider_matches(entry,expected):
    value=entry.get('provider_id')
    if not isinstance(value,str) or not value or len(value)>100 or not value.isprintable():return False
    try:value.encode('utf-8')
    except UnicodeError:return False
    return value==expected


def _upgrade_meta(routing,run,role):
    has_upgrade='upgrade' in routing;has_final='final_role' in routing
    provider=_identity(run.get('provider_id')) if run.get('provider_id') is not None else None
    if role=='main':
        if has_upgrade or has_final:raise _Dirty()
        return None if provider is None else {'kind':'same_route','provider':provider}
    if not has_upgrade and not has_final:
        return None if provider is None else {'kind':'same_route','provider':provider}
    if not has_upgrade or not has_final:raise _Dirty()
    upgrade=routing.get('upgrade')
    if not isinstance(upgrade,dict):raise _Dirty()
    triggered=upgrade.get('triggered')
    if type(triggered) is not bool:raise _Dirty()
    initial=_identity(upgrade.get('initial_provider_id'))
    target=_identity(upgrade.get('main_provider_id'))
    final_role=routing.get('final_role')
    if final_role not in _UPGRADE_FINAL_ROLES:raise _Dirty()
    if triggered!=(final_role=='main_upgrade'):raise _Dirty()
    if provider is None:raise _Dirty()
    if triggered:
        if initial==target or provider!=target:raise _Dirty()
    elif provider!=initial:raise _Dirty()
    return {'kind':'upgrade','triggered':triggered,'initial':initial,'target':target}


def _compare(task,ledger,task_id):
    if not isinstance(task,dict) or not isinstance(ledger,dict):raise _Dirty()
    task_identity=_identity(task.get('id'))
    if task_id is None:task_id=task_identity
    elif _identity(task_id)!=task_identity:raise _Dirty()
    if 'id' in ledger and ledger['id']!=task_id:raise _Dirty()
    excluded=ledger.get('excluded_history_present',False)
    if type(excluded) is not bool:raise _Dirty()
    revision=task.get('revision')
    if type(revision) is not int or revision<1:raise _Dirty()
    runs=task.get('planning_runs',[])
    if not isinstance(runs,list) or len(runs)>MAX_RUNS:raise _Dirty()
    entries=ledger.get('entries',[])
    if not isinstance(entries,list) or len(entries)>MAX_RECORDS:raise _Dirty()
    seen_runs=set();legacy=0;selected={};groups={};evidence={}
    for run in runs:
        if not isinstance(run,dict):raise _Dirty()
        identity=_identity(run.get('id'))
        if identity in seen_runs:raise _Duplicate()
        seen_runs.add(identity)
        if run.get('kind')!='cases':continue
        op_revision=run.get('revision')
        if type(op_revision) is not int or op_revision<1 or op_revision>revision:raise _Dirty()
        if run.get('case_input_sha256') is None:legacy+=1;continue
        digest=_digest(run.get('case_input_sha256'))
        routing=run.get('routing')
        if not isinstance(routing,dict):raise _Dirty()
        if 'operation' in routing and routing.get('operation')!='cases':raise _Dirty()
        role=routing.get('selected_role')
        if role not in _ROLES:raise _Dirty()
        meta=_upgrade_meta(routing,run,role)
        status=run.get('status')
        if status not in _STATUS_COUNTS:raise _Dirty()
        key=(op_revision,digest)
        if key not in groups:
            if len(groups)>=MAX_GROUPS:raise _Dirty()
            groups[key]={name:_side() for name in _ROLES};evidence[key]=set()
        side=groups[key][role];side['operations']+=1;side[_STATUS_COUNTS[status]]+=1
        if meta is None:
            side['upgrade']['unrecorded_operations']+=1
        elif meta['kind']=='upgrade' and meta['triggered']:
            side['upgrade']['triggered_operations']+=1
            state=_STATUS_COUNTS[status]
            if state=='succeeded':side['upgrade']['succeeded_after_upgrade']+=1
            elif state=='active':side['upgrade']['in_progress_after_upgrade']+=1
            else:side['upgrade']['not_succeeded_after_upgrade']+=1
        selected[identity]={'key':key,'role':role,'terminal':status in _TERMINAL,'meta':meta,'status':status,'initial_calls':0,'target_calls':0,'same_route_ok':True}
    seen_entries=set();op_calls={};excluded_case_entries=0
    for entry in entries:
        if not isinstance(entry,dict):raise _Dirty()
        identity=_identity(entry.get('id'))
        if identity in seen_entries:raise _Duplicate()
        seen_entries.add(identity)
        operation_id=entry.get('operation_id')
        if isinstance(operation_id,str) and operation_id in selected:
            info=selected[operation_id]
            entry_kind=entry.get('kind');entry_revision=entry.get('revision')
            if entry_kind!='cases' or type(entry_revision) is not int or entry_revision!=info['key'][0]:raise _Dirty()
            add_metric(groups[info['key']][info['role']]['metrics'],entry)
            meta=info['meta']
            if meta is not None:
                if meta['kind']=='same_route':
                    if info['same_route_ok'] and not _provider_matches(entry,meta['provider']):info['same_route_ok']=False
                else:
                    provider=_identity(entry.get('provider_id'))
                    if meta['triggered']:
                        if provider==meta['initial']:info['initial_calls']+=1
                        elif provider==meta['target']:
                            info['target_calls']+=1
                            add_metric(groups[info['key']][info['role']]['upgrade']['transfer_metrics'],entry)
                        else:raise _Dirty()
                    else:
                        if provider!=meta['initial']:raise _Dirty()
                        info['initial_calls']+=1
            op_calls[operation_id]=op_calls.get(operation_id,0)+1
            if info['terminal'] and entry.get('status')!='reserved':evidence[info['key']].add(info['role'])
            continue
        if entry.get('kind')!='cases':continue
        entry_revision=entry.get('revision')
        if type(entry_revision) is not int or entry_revision<1 or entry_revision>revision:raise _Dirty()
        excluded_case_entries+=1
    for operation_id,info in selected.items():
        calls=op_calls.get(operation_id,0)
        extra=max(0,calls-1)
        side=groups[info['key']][info['role']]
        side['extra_calls']+=extra
        upgrade=side['upgrade'];meta=info['meta']
        if meta is None:
            upgrade['unattributed_extra_calls']+=extra
            continue
        if meta['kind']=='same_route':
            if info['same_route_ok']:
                retry=max(0,calls-1)
                upgrade['ordinary_retry_calls']+=retry
                upgrade['unattributed_extra_calls']+=extra-retry
            else:
                upgrade['unattributed_extra_calls']+=extra
            continue
        initial_calls=info['initial_calls'];target_calls=info['target_calls']
        if meta['triggered']:
            if target_calls==0:
                upgrade['triggered_without_transfer_ledger']+=1
                if info['status']=='succeeded':raise _Dirty()
            transfer_extra=1 if initial_calls>0 and target_calls>0 else 0
            retry=max(0,initial_calls-1)+max(0,target_calls-1)
            upgrade['upgrade_extra_calls']+=transfer_extra
            upgrade['ordinary_retry_calls']+=retry
            upgrade['unattributed_extra_calls']+=extra-transfer_extra-retry
        else:
            retry=max(0,initial_calls-1)
            upgrade['ordinary_retry_calls']+=retry
            upgrade['unattributed_extra_calls']+=extra-retry
    result=[]
    for key in sorted(groups,key=lambda item:(-item[0],item[1])):
        op_revision,digest=key
        sides=groups[key]
        result.append({'input_sha256':digest,'revision':op_revision,'paired':'main' in evidence[key] and 'light' in evidence[key],
                       'main':_public_side(sides['main']),'light':_public_side(sides['light'])})
    return {'schema_version':1,'task_id':task_id,'task_revision':revision,
            'verification':'saved_case_proposal_routes_only','network_requested':False,'ledger_changed':False,
            'business_quality_verified':False,'savings_verified':False,
            'excluded_history_present':excluded,
            'unmatched_legacy_runs':legacy,'excluded_case_entries':excluded_case_entries,'groups':result}


def compare(task,ledger,*,task_id=None):
    try:
        with localcontext() as context:
            context.prec=512
            return _compare(task,ledger,task_id)
    except _Duplicate:
        raise HTTPException(409,_DUPLICATE) from None
    except (_Dirty,ValueError,TypeError,KeyError,UnicodeError,OverflowError,InvalidOperation):
        raise HTTPException(422,_BAD) from None
