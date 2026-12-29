"""Evidence-backed conflict proposals and explicit requirement replacement decisions."""
from .contract_loading import load_contract
import copy,json,re
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,StrictBool,StrictInt,StrictStr,Field,model_validator
from .coverage import digest,SOURCE_FIELDS


class Revision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:StrictInt


class ReviewRequest(Revision):
    review:dict


class ConfirmRequest(Revision):
    review_token:str
    acknowledge_review:StrictBool


class DecisionRequest(ConfirmRequest):
    conflict_id:str
    option_id:str
    acknowledge_replacement:StrictBool


class DismissRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:StrictInt
    review_token:str
    conflict_id:str
    reason:StrictStr=Field(max_length=3000)
    acknowledge_review:StrictBool
    acknowledge_dismissal:StrictBool

    @model_validator(mode='before')
    @classmethod
    def reject_uncodable_payload(cls,data):
        try:json.dumps(data,ensure_ascii=False,allow_nan=False).encode('utf-8')
        except UnicodeError:raise HTTPException(422,'撤销请求含无法编码的孤立代理字符，请修正文字后重新提交。') from None
        except (ValueError,TypeError,RecursionError):raise HTTPException(422,'撤销请求含无法完整编码的数值或结构，请修正后重新提交。') from None
        return data


def context(task):
    return {'app_type':task['app_type'],'requirements':task['requirements'],'materials':task.get('materials',[])}


def sources(task):
    result={('requirement',key):value for key,value in task['requirements'].items() if value.strip()}
    for m in task.get('materials',[]):
        if m.get('status')=='parsed' and isinstance(m.get('text'),str) and m['text'].strip():result[('material',m['id'])]=m['text']
    confirmed={c.get('revision') for c in task.get('confirmations',[]) if c.get('kind')=='requirements'}
    # Old confirmed facts remain available as evidence; only this task's history.
    for version in task.get('versions',[]):
        if version.get('revision') in confirmed:
            for key,value in version.get('requirements',{}).items():
                if isinstance(value,str) and value.strip():result[('version',version['id']+':'+key)]=value
    return result


def _valid_source_ref(ref):
    return isinstance(ref,dict) and set(ref)=={'kind','id','quote'} and all(isinstance(ref[k],str) for k in ('kind','id','quote'))


def _rows_sources_by_id(rows):
    if not isinstance(rows,list):return None
    indexed={}
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str):return None
        refs=row.get('sources')
        if not isinstance(refs,list) or any(not _valid_source_ref(ref) for ref in refs):return None
        indexed[row['id']]=refs
    return indexed


def compare_conflict_sources(previous_rows,current_rows):
    previous=_rows_sources_by_id(previous_rows)
    current=_rows_sources_by_id(current_rows)
    if previous is None or current is None:return None
    result=[]
    for cid,new_refs in current.items():
        if cid not in previous:continue
        old_refs=previous[cid]
        old_keys={(ref['kind'],ref['id'],ref['quote']) for ref in old_refs}
        new_keys={(ref['kind'],ref['id'],ref['quote']) for ref in new_refs}
        if old_keys==new_keys:continue
        removed=[];added=[];seen=set()
        for ref in old_refs:
            key=(ref['kind'],ref['id'],ref['quote'])
            if key not in new_keys and key not in seen:seen.add(key);removed.append({'kind':ref['kind'],'id':ref['id'],'quote':ref['quote']})
        seen=set()
        for ref in new_refs:
            key=(ref['kind'],ref['id'],ref['quote'])
            if key not in old_keys and key not in seen:seen.add(key);added.append({'kind':ref['kind'],'id':ref['id'],'quote':ref['quote']})
        old_groups={};new_groups={}
        for ref in old_refs:
            quotes=old_groups.setdefault((ref['kind'],ref['id']),[])
            if ref['quote'] not in quotes:quotes.append(ref['quote'])
        for ref in new_refs:
            quotes=new_groups.setdefault((ref['kind'],ref['id']),[])
            if ref['quote'] not in quotes:quotes.append(ref['quote'])
        quote_changes=[]
        for (kind,sid),old_quotes in old_groups.items():
            new_quotes=new_groups.get((kind,sid))
            if new_quotes is not None and set(old_quotes)!=set(new_quotes):
                quote_changes.append({'kind':kind,'id':sid,'previous_quotes':old_quotes,'current_quotes':new_quotes})
        result.append({'conflict_id':cid,'removed':removed,'added':added,'quote_changes':quote_changes,'no_common_source':not (set(old_groups)&set(new_groups))})
    return result


def source_changes(task):
    record=task.get('conflict_review')
    if not isinstance(record,dict):return None
    ref=record.get('source_changes_ref')
    if ref is None:return None
    def unavailable(reason):
        return {'schema_version':1,'kind':'conflict_source_changes','available':False,'reason':reason,'carried_by':None,'previous_check':None,'current_check':None,'rows':[]}
    expected={'schema_version','kind','previous_version_id','previous_revision','previous_check_revision','previous_check_source','current_check_revision','current_check_source','carried_by'}
    if not isinstance(ref,dict) or set(ref)!=expected:return unavailable('来源变动记录格式无法识别，未显示；不推断旧来源或旧引文。')
    if type(ref['schema_version']) is not int or ref['schema_version']!=1 or ref['kind']!='conflict_source_changes':return unavailable('来源变动记录版本或类型无法识别，未显示；不推断旧来源或旧引文。')
    if not isinstance(ref['previous_version_id'],str) or not ref['previous_version_id']:return unavailable('来源变动记录缺少保存时的历史版本引用，未显示；不推断旧来源或旧引文。')
    for key in ('previous_revision','previous_check_revision','current_check_revision'):
        if type(ref[key]) is not int:return unavailable('来源变动记录的修订号无法识别，未显示；不推断旧来源或旧引文。')
    for key in ('previous_check_source','current_check_source'):
        if not isinstance(ref[key],str) or not ref[key]:return unavailable('来源变动记录的检查来源无法识别，未显示；不推断旧来源或旧引文。')
    carried=ref['carried_by']
    if carried not in (None,'user_decision','explicit_source_dismissal'):return unavailable('来源变动记录的沿用方式无法识别，未显示；不推断旧来源或旧引文。')
    if carried is None:
        if record.get('origin_revision')!=ref['current_check_revision'] or record.get('source')!=ref['current_check_source']:
            return unavailable('来源变动记录与当前检查修订或来源不符，未显示；不推断旧来源或旧引文。')
    elif record.get('source')!=carried:
        return unavailable('来源变动记录的沿用来源与当前记录不符，未显示；不推断旧来源或旧引文。')
    versions=task.get('versions')
    if not isinstance(versions,list):return unavailable('当前任务未提供历史版本记录，无法核对保存时的来源，未显示；不推断旧来源或旧引文。')
    matches=[version for version in versions if isinstance(version,dict) and version.get('id')==ref['previous_version_id']]
    if len(matches)!=1:return unavailable('历史版本记录缺失或ID重复，无法唯一核对保存时的来源，未显示；不推断旧来源或旧引文。')
    version=matches[0]
    if version.get('revision')!=ref['previous_revision']:return unavailable('历史版本修订与保存时记录不符，未显示；不推断旧来源或旧引文。')
    snapshot=version.get('conflict_review')
    if not isinstance(snapshot,dict) or snapshot.get('origin_revision')!=ref['previous_check_revision'] or snapshot.get('source')!=ref['previous_check_source']:
        return unavailable('历史版本中的冲突检查记录与保存时记录不符，未显示；不推断旧来源或旧引文。')
    snapshot_review=snapshot.get('review')
    previous_rows=snapshot_review.get('conflicts') if isinstance(snapshot_review,dict) else None
    current_review=record.get('review')
    current_rows=current_review.get('conflicts') if isinstance(current_review,dict) else None
    rows=compare_conflict_sources(previous_rows,current_rows)
    if rows is None:return unavailable('保存前后的冲突来源结构无法识别，未显示；不推断旧来源或旧引文。')
    return {
        'schema_version':1,'kind':'conflict_source_changes','available':True,'reason':None,'carried_by':carried,
        'previous_check':{'revision':ref['previous_check_revision'],'source':ref['previous_check_source']},
        'current_check':{'revision':ref['current_check_revision'],'source':ref['current_check_source']},
        'rows':rows,
    }


def dismissal_candidates(task):
    record=task.get('conflict_review')
    review=(record or {}).get('review')
    rows=(review or {}).get('conflicts')
    if not isinstance(rows,list):return []
    present={m.get('id') for m in task.get('materials',[]) if isinstance(m,dict)}
    candidates=[]
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str):continue
        refs=row.get('sources')
        if not isinstance(refs,list):continue
        missing={ref['id'] for ref in refs if isinstance(ref,dict) and ref.get('kind')=='material' and isinstance(ref.get('id'),str) and ref['id'] not in present}
        if missing:candidates.append({'conflict_id':row['id'],'missing_material_ids':sorted(missing)})
    return candidates


SCOPE_MAX_ROWS=50
SCOPE_MAX_NAME=120
SCOPE_MAX_ID=120
SCOPE_MAX_FIELD=64


def _scope_text(value,limit):
    if not isinstance(value,str):return None,False
    text=value.strip()
    if not text:return None,False
    return (text[:limit],True) if len(text)>limit else (text,False)


def material_scope(materials,sent_sources,*,input_revision=None,check_revision=None):
    """Bounded metadata only: what material text lengths were actually sent in this model check."""
    items=[m for m in materials if isinstance(m,dict)] if isinstance(materials,list) else []
    sent={}
    if isinstance(sent_sources,list):
        for snippet in sent_sources:
            sid=snippet.get('id') if isinstance(snippet,dict) else None
            if isinstance(snippet,dict) and snippet.get('kind')=='material' and isinstance(sid,str) and sid and isinstance(snippet.get('text'),str):
                sent[sid]=len(snippet['text'])
    id_counts={}
    for m in items:
        mid=m.get('id')
        if isinstance(mid,str):id_counts[mid]=id_counts.get(mid,0)+1
    summary={'materials_total':len(items),'complete':0,'truncated':0,'not_included':0,'unparsed':0,'empty':0,'duplicate_id':0,'truncated_chars':0,'not_included_chars':0,'names_truncated':0,'rows_stored':0,'rows_omitted':0}
    rows=[]
    for m in items:
        mid=m.get('id') if isinstance(m.get('id'),str) and m.get('id') else None
        raw_name=m.get('filename') if isinstance(m.get('filename'),str) and m.get('filename').strip() else m.get('name')
        if isinstance(raw_name,str):
            parts=[part for part in re.split(r'[/\\]',raw_name.strip()) if part]
            raw_name=parts[-1] if parts else raw_name
        name,name_truncated=_scope_text(raw_name,SCOPE_MAX_NAME)
        if name_truncated:summary['names_truncated']+=1
        raw_id=m.get('id') if isinstance(m.get('id'),str) else None
        id_truncated=bool(raw_id is not None and len(raw_id)>SCOPE_MAX_ID)
        stored_id=raw_id[:SCOPE_MAX_ID] if raw_id is not None else None
        sha_raw=m.get('sha256')
        sha=sha_raw.strip()[:SCOPE_MAX_FIELD] if isinstance(sha_raw,str) and sha_raw.strip() else None
        mode_raw=m.get('reference_mode')
        reference_mode=mode_raw.strip()[:SCOPE_MAX_FIELD] if isinstance(mode_raw,str) and mode_raw.strip() else None
        status_raw=m.get('status')
        recorded_status=status_raw.strip()[:SCOPE_MAX_FIELD] if isinstance(status_raw,str) and status_raw.strip() else None
        text=m.get('text')
        text_len=len(text) if isinstance(text,str) else 0
        if recorded_status!='parsed':
            state='unparsed';sent_chars=0
        elif not isinstance(text,str) or not text.strip():
            state='empty';sent_chars=0
        elif mid is not None and id_counts.get(mid,0)>1:
            state='duplicate_id';sent_chars=0
        elif mid is not None and mid in sent:
            sent_chars=sent[mid]
            state='complete' if sent_chars>=text_len else 'truncated'
        else:
            state='not_included';sent_chars=0
        if state=='truncated':
            summary['truncated']+=1;summary['truncated_chars']+=max(0,text_len-sent_chars)
        elif state=='not_included':
            summary['not_included']+=1;summary['not_included_chars']+=text_len
        else:summary[state]+=1
        if len(rows)<SCOPE_MAX_ROWS:
            rows.append({'id':stored_id,'id_truncated':id_truncated,'name':name,'name_truncated':name_truncated,'sha256':sha,'reference_mode':reference_mode,'material_status':recorded_status,'status':state,'total_chars':text_len,'sent_chars':sent_chars})
    summary['rows_stored']=len(rows)
    summary['rows_omitted']=len(items)-len(rows)
    return {'schema_version':1,'kind':'model_material_scope','input_revision':input_revision,'check_revision':check_revision,'carried_by':None,'max_rows':SCOPE_MAX_ROWS,'max_name_chars':SCOPE_MAX_NAME,'materials':rows,'summary':summary}


def validate_review(task,review):
    try:
        json.dumps(review,ensure_ascii=False,allow_nan=False).encode('utf-8')
    except UnicodeError:
        return {'valid':False,'errors':['冲突检查含无法编码的孤立代理字符，请修正文字后重新提交。']}
    except (ValueError,TypeError,RecursionError):
        return {'valid':False,'errors':['冲突检查含非有限数值、无效键或过深嵌套，无法完整核对，请修正后重新提交。']}
    errors=[]
    if not isinstance(review,dict) or set(review)!={'schema_version','conflicts','notes'} or type(review.get('schema_version')) is not int or review['schema_version']!=1:
        return {'valid':False,'errors':['冲突检查须包含 schema_version=1、conflicts 和 notes。']}
    rows=review['conflicts'];notes=review['notes']
    if not isinstance(rows,list) or len(rows)>20 or not isinstance(notes,str) or not notes.strip() or len(notes)>3000:
        return {'valid':False,'errors':['冲突最多 20 项；检查说明须非空且最多 3000 字。']}
    available=sources(task);seen=set()
    text_fields=('title','question','recommendation_reason')
    for i,row in enumerate(rows,1):
        prefix=f'冲突 {i}'
        if not isinstance(row,dict) or set(row)!={'id','title','sources','question','options','recommended_option_id','recommendation_reason'}:errors.append(prefix+' 字段不完整或有未知字段。');continue
        cid=row['id']
        if not isinstance(cid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',cid) or cid in seen:errors.append(prefix+' ID 须唯一、非空，且只含字母／数字／下划线／连字符。')
        else:seen.add(cid)
        for field in text_fields:
            if not isinstance(row[field],str) or not row[field].strip() or len(row[field])>3000:errors.append(prefix+' 的标题、问题和推荐理由须非空且最多 3000 字。')
        refs=row['sources'];quoted=set()
        if not isinstance(refs,list) or not 2<=len(refs)<=6:errors.append(prefix+' 须有 2—6 条可核对的来源。')
        else:
            for ref in refs:
                if not isinstance(ref,dict) or set(ref)!={'kind','id','quote'} or not all(isinstance(ref[k],str) for k in ('kind','id','quote')):errors.append(prefix+' 来源须包含 kind、id、quote 三个文本字段。');continue
                text=available.get((ref['kind'],ref['id']))
                if not isinstance(text,str) or not ref['quote'].strip() or len(ref['quote'])>3000 or ref['quote'] not in text:errors.append(prefix+' 引文不是本任务当前资料或已确认历史中的原文。')
                quoted.add((ref['kind'],ref['id'],ref['quote']))
            if len(quoted)<2:errors.append(prefix+' 不能重复同一引文来伪装两个冲突来源。')
        options=row['options'];option_ids=set()
        if not isinstance(options,list) or not 2<=len(options)<=4:errors.append(prefix+' 须列出 2—4 个可供选择的处理方案。');continue
        for option in options:
            if not isinstance(option,dict) or set(option)!={'id','label','requirements_patch','experience','cost','manual_work'}:errors.append(prefix+' 选项字段不完整。');continue
            oid=option['id']
            if not isinstance(oid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',oid) or oid in option_ids:errors.append(prefix+' 选项 ID 须唯一且为有效标识。')
            else:option_ids.add(oid)
            for field in ('label','experience','cost','manual_work'):
                if not isinstance(option[field],str) or not option[field].strip() or len(option[field])>3000:errors.append(prefix+' 每种方案均需说明体验、费用与人工影响；无影响可明确填写无。')
            patch=option['requirements_patch']
            if not isinstance(patch,dict) or not patch or set(patch)-SOURCE_FIELDS or any(not isinstance(v,str) or not v.strip() or len(v)>8000 for v in patch.values()):errors.append(prefix+' 方案须给出允许的八类需求字段的完整替换文本，不能修改类型／配置／状态。')
        if not isinstance(row['recommended_option_id'],str) or row['recommended_option_id'] not in option_ids:errors.append(prefix+' 推荐项须是已列出的真实选项。')
    old=(task.get('conflict_review') or {}).get('review',{}).get('conflicts',[])
    if {c['id'] for c in old}-seen:errors.append('已有未决冲突不能静默删除；须明确选择方案或保留并重新核对来源。')
    return {'valid':not errors,'errors':list(dict.fromkeys(errors))}


def validate_model_sources(review,sent_sources):
    if not isinstance(sent_sources,list):
        return {'valid':False,'errors':['未能核实本次发送给模型的来源节选，模型引文未通过核对。']}
    sent={}
    for snippet in sent_sources:
        if not isinstance(snippet,dict):continue
        kind,sid,text=snippet.get('kind'),snippet.get('id'),snippet.get('text')
        if isinstance(kind,str) and isinstance(sid,str) and isinstance(text,str):sent[(kind,sid)]=text
    rows=review.get('conflicts') if isinstance(review,dict) else None
    if not isinstance(rows,list):return {'valid':False,'errors':['冲突清单结构无效，无法核对模型引文。']}
    errors=[]
    for index,row in enumerate(rows,1):
        if not isinstance(row,dict) or not isinstance(row.get('sources'),list):continue
        for ref in row['sources']:
            if not isinstance(ref,dict) or not all(isinstance(ref.get(k),str) for k in ('kind','id','quote')):continue
            key=(ref['kind'],ref['id']);excerpt=sent.get(key)
            if excerpt is None:
                errors.append(f'冲突 {index} 的来源（{ref["kind"]} {ref["id"]}）未包含在本次发送给模型的来源节选中，不能引用。')
            elif ref['quote'] not in excerpt:
                errors.append(f'冲突 {index} 的来源（{ref["kind"]} {ref["id"]}）引文不在本次发送给模型的来源节选内，不能引用被截断、跨边界或未发送的内容。')
    return {'valid':not errors,'errors':list(dict.fromkeys(errors))}


def validate_model_review(task,review,sent_sources):
    checked=validate_review(task,review)
    if not checked['valid']:return checked
    checked=validate_model_sources(review,sent_sources)
    if not checked['valid']:checked['local_conflict_source_diagnostic']=True
    return checked


def summary(task):
    record=task.get('conflict_review');enabled=bool(task.get('conflict_enabled') or record)
    review=(record or {}).get('review');stale=bool(record and record.get('context_digest')!=digest(context(task)))
    token=digest({'context':context(task),'review':review})
    errors=validate_review(task,review)['errors'] if review else []
    blockers=[]
    if enabled and not record:blockers.append('已启用冲突检查，请重新检查并保存。')
    if stale:blockers.append('需求或资料已变化，旧冲突检查／裁定不可直接沿用，请重新复核。')
    if review and review['conflicts']:blockers.append(f"仍有 {len(review['conflicts'])} 项待裁定冲突，不能确认需求或搭建。")
    blockers.extend(errors)
    confirmed=bool(enabled and record and not blockers and record.get('confirmation',{}).get('token')==token)
    if enabled and not confirmed and not blockers:blockers.append('尚未明确确认当前已列分歧的处理结果。')
    return {'enabled':enabled,'record':record,'stale':stale,'confirmed':confirmed,'revision':task['revision'],'review_token':token,'blockers':blockers,'decisions':task.get('conflict_decisions',[]),'dismissal_candidates':dismissal_candidates(task),'dismissals':task.get('conflict_dismissals',[]),'source_changes':source_changes(task),'verification':'source_quote_and_user_decision_only'}


def require_ready(task):
    state=summary(task)
    if state['enabled'] and not state['confirmed']:raise HTTPException(422,'需求冲突尚未处理：'+'；'.join(state['blockers']))


class ConflictManager:
    def __init__(self,host):self.h=host

    def save(self,task,review,origin,model_sources=None,scope=None):
        h=self.h
        checked=validate_model_review(task,review,model_sources) if origin=='model' else validate_review(task,review)
        if not checked['valid']:raise HTTPException(422,'冲突检查失败：'+'；'.join(checked['errors']))
        previous_record=copy.deepcopy(task.get('conflict_review')) if isinstance(task.get('conflict_review'),dict) else None
        h.invalidate(task,'冲突清单保存前记录')
        snapshot_version=task['versions'][-1] if isinstance(task.get('versions'),list) and task['versions'] else None
        task['conflict_enabled']=True
        record={'review':copy.deepcopy(review),'source':origin,'origin_revision':task['revision'],'context_digest':digest(context(task)),'created_at':h.now(),'confirmation':{}}
        if isinstance(previous_record,dict) and isinstance(snapshot_version,dict) and snapshot_version.get('conflict_review')==previous_record:
            previous_review=previous_record.get('review')
            previous_rows=previous_review.get('conflicts') if isinstance(previous_review,dict) else None
            changes=compare_conflict_sources(previous_rows,review.get('conflicts'))
            if changes and isinstance(snapshot_version.get('id'),str) and type(snapshot_version.get('revision')) is int and type(previous_record.get('origin_revision')) is int and isinstance(previous_record.get('source'),str):
                record['source_changes_ref']={
                    'schema_version':1,'kind':'conflict_source_changes',
                    'previous_version_id':snapshot_version['id'],'previous_revision':snapshot_version['revision'],
                    'previous_check_revision':previous_record['origin_revision'],'previous_check_source':previous_record['source'],
                    'current_check_revision':task['revision'],'current_check_source':origin,'carried_by':None,
                }
        if origin=='model':
            saved_scope=copy.deepcopy(scope) if isinstance(scope,dict) else material_scope(task.get('materials',[]),model_sources)
            saved_scope['check_revision']=task['revision']
            saved_scope['carried_by']=None
            record['material_scope']=saved_scope
        task['conflict_review']=record
        return h.save_task(task)

    def register(self):
        h=self.h
        @h.app.get('/api/tasks/{item_id}/conflicts')
        def get_conflicts(item_id:str):return {'task_id':item_id,**summary(h.get_task(item_id))}

        @h.app.post('/api/tasks/{item_id}/conflicts')
        def save_conflicts(item_id:str,payload:ReviewRequest):
            with h.store.lock:
                task=h.get_task(item_id);h.require_idle(task);h.require_revision(task,payload.revision)
                return self.save(task,payload.review,'manual')

        @h.app.post('/api/tasks/{item_id}/conflicts/confirm')
        def confirm_conflicts(item_id:str,payload:ConfirmRequest):
            with h.store.lock:
                task=h.get_task(item_id);h.require_idle(task);h.require_revision(task,payload.revision);state=summary(task)
                if payload.acknowledge_review is not True:raise HTTPException(422,'请明确确认已复核当前冲突处理结果。')
                if not state['record'] or state['stale'] or state['review_token']!=payload.review_token:raise HTTPException(409,'来源或清单已变化，请重新检查。')
                if state['record']['review']['conflicts'] or validate_review(task,state['record']['review'])['errors']:raise HTTPException(422,'未决冲突或无效来源尚未处理。')
                task['conflict_review']['confirmation']={'token':state['review_token'],'revision':task['revision'],'created_at':h.now()}
                task.setdefault('confirmations',[]).append({'kind':'conflicts',**task['conflict_review']['confirmation']})
                return h.save_task(task)

        @h.app.post('/api/tasks/{item_id}/conflicts/decide')
        def decide(item_id:str,payload:DecisionRequest):
            with h.store.lock:
                task=h.get_task(item_id);h.require_idle(task);h.require_revision(task,payload.revision);state=summary(task)
                if not payload.acknowledge_review or not payload.acknowledge_replacement:raise HTTPException(422,'请核对所选方案及所有字段的完整替换前后内容，明确接受影响。')
                if not state['record'] or state['stale'] or state['review_token']!=payload.review_token:raise HTTPException(409,'来源或选项已变化，决定未应用。')
                checked=validate_review(task,state['record']['review'])
                if not checked['valid']:raise HTTPException(422,'来源或选项不再有效，请重新检查。')
                row=next((r for r in state['record']['review']['conflicts'] if r['id']==payload.conflict_id),None)
                option=next((o for o in (row or {}).get('options',[]) if o['id']==payload.option_id),None)
                if not row or not option:raise HTTPException(422,'请选本任务当前列出的具体方案，不会自动采用推荐项。')
                before={k:task['requirements'][k] for k in option['requirements_patch']};original_revision=task['revision']
                h.invalidate(task,'冲突裁定应用前保存')
                task['requirements'].update({k:v.strip() for k,v in option['requirements_patch'].items()})
                task.setdefault('conflict_decisions',[]).append({'conflict':copy.deepcopy(row),'selected_option':copy.deepcopy(option),'before':before,'after':{k:task['requirements'][k] for k in option['requirements_patch']},'source_revision':original_revision,'result_revision':task['revision'],'created_at':h.now()})
                remaining=[r for r in state['record']['review']['conflicts'] if r['id']!=row['id']]
                record={'review':{'schema_version':1,'conflicts':copy.deepcopy(remaining),'notes':'已将明确选择写回需求；剩余分歧须重新核对，未声明已全面消除冲突。'},'source':'user_decision','origin_revision':task['revision'],'context_digest':state['record']['context_digest'] if remaining else digest(context(task)),'created_at':h.now(),'confirmation':{}}
                if isinstance(state['record'].get('material_scope'),dict):
                    carried=copy.deepcopy(state['record']['material_scope']);carried['carried_by']='user_decision';record['material_scope']=carried
                if remaining and isinstance(state['record'].get('source_changes_ref'),dict):
                    carried=copy.deepcopy(state['record']['source_changes_ref']);carried['carried_by']='user_decision';record['source_changes_ref']=carried
                task['conflict_review']=record
                return h.save_task(task)

        @h.app.post('/api/tasks/{item_id}/conflicts/dismiss')
        def dismiss(item_id:str,payload:DismissRequest):
            with h.store.lock:
                task=h.get_task(item_id);h.require_idle(task);h.require_revision(task,payload.revision)
                if payload.acknowledge_review is not True or payload.acknowledge_dismissal is not True:raise HTTPException(422,'请复核其余现行来源，并明确确认只撤销此条来源已删除的失效冲突。')
                reason=payload.reason
                try:reason.encode('utf-8')
                except UnicodeError:raise HTTPException(422,'撤销说明含无法编码的孤立代理字符，请修正文字后重新提交。')
                if not reason.strip():raise HTTPException(422,'请填写明确的撤销说明；不会自动撤销未决冲突。')
                state=summary(task)
                if not state['record']:raise HTTPException(422,'当前没有已保存的冲突检查，不能按来源删除撤销。')
                if state['review_token']!=payload.review_token:raise HTTPException(409,'来源或清单已变化，请重新检查。')
                candidates={c['conflict_id']:c['missing_material_ids'] for c in state['dismissal_candidates']}
                row=next((r for r in state['record']['review']['conflicts'] if r.get('id')==payload.conflict_id),None)
                if not row:raise HTTPException(422,'请选择本任务当前已保存的失效冲突条目。')
                if payload.conflict_id not in candidates:raise HTTPException(422,'该冲突未引用已移除的资料，不能按来源删除撤销；请核对现行来源并重新检查。')
                missing=candidates[payload.conflict_id];original_revision=task['revision']
                h.invalidate(task,'失效冲突来源删除后明确撤销前保存')
                task.setdefault('conflict_dismissals',[]).append({'conflict':copy.deepcopy(row),'reason':reason.strip(),'missing_material_ids':copy.deepcopy(missing),'source_revision':original_revision,'result_revision':task['revision'],'created_at':h.now()})
                remaining=[r for r in state['record']['review']['conflicts'] if r.get('id')!=payload.conflict_id]
                record={'review':{'schema_version':1,'conflicts':copy.deepcopy(remaining),'notes':'来源资料已被移除，用户明确撤销了这一行失效冲突；未判定相关事实为假，也不代表所有来源一致。其余未决分歧仍需重新核对。'},'source':'explicit_source_dismissal','origin_revision':task['revision'],'context_digest':state['record']['context_digest'] if remaining else digest(context(task)),'created_at':h.now(),'confirmation':{}}
                if isinstance(state['record'].get('material_scope'),dict):
                    carried=copy.deepcopy(state['record']['material_scope']);carried['carried_by']='explicit_source_dismissal';record['material_scope']=carried
                if remaining and isinstance(state['record'].get('source_changes_ref'),dict):
                    carried=copy.deepcopy(state['record']['source_changes_ref']);carried['carried_by']='explicit_source_dismissal';record['source_changes_ref']=carried
                task['conflict_review']=record
                return h.save_task(task)

        @h.app.post('/api/tasks/{item_id}/conflicts/generate')
        async def generate(item_id:str,payload:Revision):
            from .bounded_suggestions import suggest
            import json
            sent={'sources':None,'material_scope':None}
            def messages(task):
                available=sources(task);ordered=sorted(available,key=lambda k:k[0]=='version');snippets=[];remaining=24000
                for kind,sid in ordered:
                    text=available[(kind,sid)];excerpt=text[:min(6000,remaining)];remaining-=len(excerpt)
                    if excerpt:snippets.append({'kind':kind,'id':sid,'text':excerpt,'excerpt_truncated':len(excerpt)<len(text)})
                if not snippets:raise HTTPException(422,'请先提供需求或可解析资料，不能对空内容声称已检查。')
                sent['sources']=copy.deepcopy(snippets)
                sent['material_scope']=material_scope(task.get('materials',[]),snippets,input_revision=task['revision'])
                prompt=load_contract(h.PROJECT_ROOT,'conflict-contract.md')
                known=[{'id':r['id'],'title':r['title'],'source_refs':[{'kind':s['kind'],'id':s['id']} for s in r['sources']]} for r in (task.get('conflict_review') or {}).get('review',{}).get('conflicts',[])]
                decisions=[{'conflict_id':d['conflict']['id'],'title':d['conflict']['title'],'option_id':d['selected_option']['id'],'label':d['selected_option']['label'],'result_revision':d['result_revision']} for d in task.get('conflict_decisions',[])[-10:]]
                return [{'role':'system','content':prompt},{'role':'user','content':json.dumps({'app_type':task['app_type'],'requirements':task['requirements'],'sources':snippets,'known_conflicts':known,'prior_decisions':decisions},ensure_ascii=False)}]
            def validate(task,review):
                return validate_model_review(task,review,sent['sources'])
            def apply(task,review):
                return self.save(task,review,'model',sent['sources'],sent['material_scope'])
            return await suggest(h,item_id,payload.revision,'conflicts',messages,validate,apply)
