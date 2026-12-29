"""Read-only grouping of saved cases proposals by identical initial input digest."""
import hashlib,json,re
from decimal import InvalidOperation,localcontext
from fastapi import HTTPException
from .assistant_usage_groups import add as add_metric,metric,public

INPUT_SCHEMA_PREFIX='sierra.case-proposal.input.v1\n'
MAX_RUNS=2000
MAX_RECORDS=5000
MAX_GROUPS=100
MAX_PROPOSALS=2000
MAX_CANDIDATE_CHARS=80000
_MAX_ITEMS=12
_MAX_FOLLOWUPS=9
_MAX_ISSUES=12
_REQUIREMENT_FIELDS=('goal','audience','input','output','rules','knowledge','exceptions','tests')
_PROPOSAL_ORIGINAL_KEYS=('id','task_id','origin_revision','created_at','status','context_stamp','candidate','generation_origin')
_PROPOSAL_ADOPT_KEYS=('applied_revision','adopted_at','selected_item_ids','added_case_ids','acknowledge_review')
_PROPOSAL_REASONS=('not_paired','in_flight','no_success','multiple_success','missing_record','duplicate_record','legacy_record','mismatch','corrupt_record','ambiguous_inputs','limit_exceeded')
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


def _canonical(value):
    text=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
    text.encode('utf-8')
    return text


def _proposal_digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()


def _bounded_text(value,limit):
    if not isinstance(value,str) or not value or len(value)>limit or not value.isprintable():return False
    try:value.encode('utf-8')
    except UnicodeError:return False
    return True


def _valid_expectation(expectation):
    if not isinstance(expectation,dict):return False
    mode=expectation.get('mode')
    if mode=='manual':
        if set(expectation)!={'mode','description'}:return False
        description=expectation.get('description')
        return isinstance(description,str) and bool(description.strip())
    if mode in ('contains','equals','json_keys','json_schema'):
        if set(expectation)!={'mode','target','expected'}:return False
        target=expectation.get('target')
        if not isinstance(target,str) or not target.strip() or any(not part for part in target.split('.')):return False
        expected=expectation.get('expected')
        if mode=='contains':
            return (isinstance(expected,str) and bool(expected)) or (type(expected) is list and bool(expected) and all(isinstance(item,str) and item for item in expected))
        if mode=='json_keys':
            return type(expected) is list and bool(expected) and all(isinstance(item,str) and item for item in expected)
        if mode=='json_schema':
            from .json_inputs import schema
            try:schema(expected)
            except (ValueError,TypeError,KeyError):return False
        return True
    return False


def _parse_candidate(candidate):
    try:
        if not isinstance(candidate,dict) or set(candidate)!={'schema_version','items','open_issues','notes'}:
            return 'corrupt_record',None
        if type(candidate['schema_version']) is not int or candidate['schema_version']!=1:return 'corrupt_record',None
        if not isinstance(candidate['notes'],str) or len(candidate['notes'])>4000:return 'corrupt_record',None
        if len(_canonical(candidate))>MAX_CANDIDATE_CHARS:return 'corrupt_record',None
        issues=candidate['open_issues']
        if not isinstance(issues,list) or len(issues)>_MAX_ISSUES:return 'corrupt_record',None
        for issue in issues:
            if not isinstance(issue,dict) or set(issue)!={'question','recommendation'}:return 'corrupt_record',None
            if any(not isinstance(value,str) or not 0<len(value.strip())<=2000 for value in issue.values()):return 'corrupt_record',None
        items=candidate['items']
        if not isinstance(items,list) or not 1<=len(items)<=_MAX_ITEMS:return 'corrupt_record',None
        parsed=[];seen_ids=set();seen_inputs=set();duplicate=False
        for item in items:
            if not isinstance(item,dict) or set(item)!={'id','category','purpose','source','node_ids','case'}:
                return 'corrupt_record',None
            item_id=item['id']
            if not isinstance(item_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',item_id) or item_id in seen_ids:
                return 'corrupt_record',None
            seen_ids.add(item_id)
            if item['category'] not in ('normal','branch','exception','conversation'):return 'corrupt_record',None
            purpose=item['purpose']
            if not isinstance(purpose,str) or not 0<len(purpose.strip())<=2000:return 'corrupt_record',None
            source=item['source']
            if not isinstance(source,dict) or set(source)!={'field','quote'}:return 'corrupt_record',None
            if source['field'] not in _REQUIREMENT_FIELDS or not isinstance(source['quote'],str) or not 0<len(source['quote'].strip())<=2000:
                return 'corrupt_record',None
            refs=item['node_ids']
            if not isinstance(refs,list) or len(refs)>20 or any(not isinstance(ref,str) for ref in refs) or len(set(refs))!=len(refs):
                return 'corrupt_record',None
            case=item['case']
            if not isinstance(case,dict):return 'corrupt_record',None
            keys=set(case)
            if not {'name','input','required','expectation'}<=keys or keys-{'name','input','required','expectation','followups'}:
                return 'corrupt_record',None
            name=case['name']
            if not isinstance(name,str) or not name.strip() or len(name)>200:return 'corrupt_record',None
            if case['required'] is not True or not isinstance(case['input'],dict):return 'corrupt_record',None
            followups=case.get('followups',[])
            if 'followups' in case and (not isinstance(followups,list) or not 1<=len(followups)<=_MAX_FOLLOWUPS):
                return 'corrupt_record',None
            if (item['category']=='conversation')!=bool(case.get('followups')):return 'corrupt_record',None
            if not _valid_expectation(case['expectation']):return 'corrupt_record',None
            inputs=[case['input']];followup_rules=[]
            for turn in followups:
                if not isinstance(turn,dict) or set(turn)!={'input','expectation'}:return 'corrupt_record',None
                if not isinstance(turn['input'],dict) or not _valid_expectation(turn['expectation']):return 'corrupt_record',None
                inputs.append(turn['input']);followup_rules.append(turn['expectation'])
            input_key=_canonical(inputs)
            rule_key=_canonical({'required':case['required'],'expectation':case['expectation'],'followups':followup_rules})
            if input_key in seen_inputs:duplicate=True
            seen_inputs.add(input_key)
            parsed.append((input_key,rule_key))
        if duplicate:return 'ambiguous_inputs',None
        return None,{'items':parsed,'open_issues':len(issues)}
    except (TypeError,ValueError,KeyError,UnicodeError,OverflowError,RecursionError):
        return 'corrupt_record',None


def _verify_proposal(record,operation,task_id,revision):
    try:
        if not isinstance(record,dict):return 'corrupt_record',None
        keys=set(record);base=set(_PROPOSAL_ORIGINAL_KEYS)
        if not base<=keys or not keys<=base|{'proposal_token'}|set(_PROPOSAL_ADOPT_KEYS):return 'corrupt_record',None
        status=record.get('status')
        if status not in ('proposed','adopted'):return 'corrupt_record',None
        if status=='proposed' and keys&set(_PROPOSAL_ADOPT_KEYS):return 'corrupt_record',None
        token=record.get('proposal_token')
        if not isinstance(token,str) or len(token)!=64 or any(ch not in '0123456789abcdef' for ch in token):return 'corrupt_record',None
        if not _bounded_text(record.get('id'),100):return 'corrupt_record',None
        if record.get('task_id')!=task_id:return 'mismatch',None
        if type(record.get('origin_revision')) is not int or record.get('origin_revision')!=revision:return 'mismatch',None
        if not _bounded_text(record.get('created_at'),200) or not _bounded_text(record.get('context_stamp'),200):return 'corrupt_record',None
        origin=record.get('generation_origin')
        if origin is None:return 'legacy_record',None
        if not isinstance(origin,dict) or set(origin)!={'id','provider_id','model','routing'}:return 'corrupt_record',None
        if origin.get('id')!=operation.get('id'):return 'mismatch',None
        op_provider=operation.get('provider_id');op_model=operation.get('model')
        if not _bounded_text(op_provider,100) or not _bounded_text(op_model,200):return 'mismatch',None
        if origin.get('provider_id')!=op_provider or origin.get('model')!=op_model:return 'mismatch',None
        routing=origin.get('routing');operation_routing=operation.get('routing')
        if not isinstance(routing,dict) or not isinstance(operation_routing,dict):return 'mismatch',None
        if _canonical(routing)!=_canonical(operation_routing):return 'mismatch',None
        if routing.get('selected_role') not in _ROLES:return 'mismatch',None
        original={key:('proposed' if key=='status' else record[key]) for key in _PROPOSAL_ORIGINAL_KEYS}
        if _proposal_digest(original)!=token:return 'corrupt_record',None
        reason,parsed=_parse_candidate(record.get('candidate'))
        if reason:return reason,None
        return None,parsed
    except (TypeError,ValueError,KeyError,UnicodeError,OverflowError,RecursionError):
        return 'corrupt_record',None


def _proposal_index(proposals,task_id):
    by_origin={};legacy_revisions=set();malformed_revisions=set()
    for record in proposals:
        if not isinstance(record,dict):continue
        origin=record.get('generation_origin');revision=record.get('origin_revision')
        if isinstance(origin,dict) and isinstance(origin.get('id'),str) and origin['id']:
            by_origin.setdefault(origin['id'],[]).append(record)
        elif origin is None:
            if record.get('task_id')==task_id and type(revision) is int:legacy_revisions.add(revision)
        elif record.get('task_id')==task_id and type(revision) is int:
            malformed_revisions.add(revision)
    return by_origin,legacy_revisions,malformed_revisions


def _side_proposal(operation,role,revision,task_id,index):
    matches=index[0].get(operation.get('id'),[])
    if len(matches)>1:return 'duplicate_record',None
    if not matches:
        if revision in index[2]:return 'corrupt_record',None
        if revision in index[1]:return 'legacy_record',None
        return 'missing_record',None
    reason,parsed=_verify_proposal(matches[0],operation,task_id,revision)
    if reason:return reason,None
    routing=operation.get('routing')
    upgrade=routing.get('upgrade') if isinstance(routing,dict) else None
    triggered=isinstance(upgrade,dict) and upgrade.get('triggered') is True
    route='light_upgrade' if role=='light' and triggered else ('main' if role=='main' else 'light')
    return None,{'items':dict(parsed['items']),'open_issues':parsed['open_issues'],'route':route}


def _not_compared(reason):
    return {'status':'not_compared','reason':reason,'main_samples':None,'light_samples':None,
            'only_main':None,'only_light':None,'same_input_same_rule':None,'same_input_rule_changed':None,
            'main_open_issues':None,'light_open_issues':None,'main_route':None,'light_route':None}


def _candidate_comparison(group_ops,sides,paired,revision,task_id,index):
    if not paired:return _not_compared('not_paired')
    if any(sides[role]['active']>0 or sides[role]['metrics']['pending']>0 for role in _ROLES):
        return _not_compared('in_flight')
    main_ops=[operation for operation in group_ops['main'] if operation.get('status')=='succeeded']
    light_ops=[operation for operation in group_ops['light'] if operation.get('status')=='succeeded']
    if not main_ops or not light_ops:return _not_compared('no_success')
    if len(main_ops)>1 or len(light_ops)>1:return _not_compared('multiple_success')
    if index is None:return _not_compared('limit_exceeded')
    reason,main_data=_side_proposal(main_ops[0],'main',revision,task_id,index)
    if reason:return _not_compared(reason)
    reason,light_data=_side_proposal(light_ops[0],'light',revision,task_id,index)
    if reason:return _not_compared(reason)
    main_items=main_data['items'];light_items=light_data['items']
    common=set(main_items)&set(light_items)
    same=sum(1 for key in common if main_items[key]==light_items[key])
    return {'status':'compared','reason':None,
            'main_samples':len(main_items),'light_samples':len(light_items),
            'only_main':len(set(main_items)-common),'only_light':len(set(light_items)-common),
            'same_input_same_rule':same,'same_input_rule_changed':len(common)-same,
            'main_open_issues':main_data['open_issues'],'light_open_issues':light_data['open_issues'],
            'main_route':main_data['route'],'light_route':light_data['route']}


def _compare(task,ledger,task_id,proposals):
    if not isinstance(task,dict) or not isinstance(ledger,dict):raise _Dirty()
    task_identity=_identity(task.get('id'))
    if task_id is None:task_id=task_identity
    elif _identity(task_id)!=task_identity:raise _Dirty()
    if 'id' in ledger and ledger['id']!=task_id:raise _Dirty()
    excluded=ledger.get('excluded_history_present',False)
    if type(excluded) is not bool:raise _Dirty()
    revision=task.get('revision')
    if type(revision) is not int or revision<1:raise _Dirty()
    if proposals is None:proposals=[]
    if not isinstance(proposals,list):proposals=[]
    proposal_index=None if len(proposals)>MAX_PROPOSALS else _proposal_index(proposals,task_id)
    runs=task.get('planning_runs',[])
    if not isinstance(runs,list) or len(runs)>MAX_RUNS:raise _Dirty()
    entries=ledger.get('entries',[])
    if not isinstance(entries,list) or len(entries)>MAX_RECORDS:raise _Dirty()
    seen_runs=set();legacy=0;selected={};groups={};evidence={};group_ops={}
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
            groups[key]={name:_side() for name in _ROLES};evidence[key]=set();group_ops[key]={name:[] for name in _ROLES}
        if status=='succeeded':group_ops[key][role].append(run)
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
        sides=groups[key];paired='main' in evidence[key] and 'light' in evidence[key]
        try:comparison=_candidate_comparison(group_ops[key],sides,paired,op_revision,task_id,proposal_index)
        except (TypeError,ValueError,KeyError,UnicodeError,OverflowError,RecursionError):comparison=_not_compared('corrupt_record')
        result.append({'input_sha256':digest,'revision':op_revision,'paired':paired,
                       'main':_public_side(sides['main']),'light':_public_side(sides['light']),
                       'candidate_comparison':comparison})
    return {'schema_version':1,'task_id':task_id,'task_revision':revision,
            'verification':'saved_case_proposal_routes_only','network_requested':False,'ledger_changed':False,
            'business_quality_verified':False,'savings_verified':False,
            'excluded_history_present':excluded,
            'unmatched_legacy_runs':legacy,'excluded_case_entries':excluded_case_entries,'groups':result}


def compare(task,ledger,*,task_id=None,proposals=None):
    try:
        with localcontext() as context:
            context.prec=512
            return _compare(task,ledger,task_id,proposals)
    except _Duplicate:
        raise HTTPException(409,_DUPLICATE) from None
    except (_Dirty,ValueError,TypeError,KeyError,UnicodeError,OverflowError,InvalidOperation):
        raise HTTPException(422,_BAD) from None
