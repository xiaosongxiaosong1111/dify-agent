import {useOwnedActivity} from './useActivityOwnership';
import {useEffect,useRef,useState} from 'react';
import {
 type ConflictContext,type ConflictSource,type EvidenceMaterial,type EvidenceVersion,
 describeSourceEvidence,describeMaterialScope,describeSourceChanges,loadResponseUsable,postResultUsable,stateMatchesTask,
} from './conflictEvidence';
type Option={id:string;label:string;requirements_patch:Record<string,string>;experience:string;cost:string;manual_work:string};
type Conflict={id:string;title:string;sources:ConflictSource[];question:string;options:Option[];recommended_option_id:string;recommendation_reason:string};
type Review={schema_version:number;conflicts:Conflict[];notes:string};
type DismissalCandidate={conflict_id:string;missing_material_ids:string[]};
type Decision={conflict:Conflict;selected_option:Option;before:Record<string,string>;after:Record<string,string>;source_revision:number;result_revision:number};
type Dismissal={conflict:Conflict;reason:string;missing_material_ids:string[];source_revision:number;result_revision:number;created_at:string};
type State={task_id:string;enabled:boolean;record:{review:Review;source:string;origin_revision:number;material_scope?:unknown}|null;revision:number;stale:boolean;confirmed:boolean;review_token:string;blockers:string[];decisions:Decision[];dismissal_candidates:DismissalCandidate[];dismissals:Dismissal[];source_changes?:unknown};
type TaskProp={id:string;revision:number;requirements:Record<'goal'|'audience'|'input'|'output'|'rules'|'knowledge'|'exceptions'|'tests',string>;materials?:EvidenceMaterial[];versions?:EvidenceVersion[]};
type ScopeEditor={scope:string;text:string;dirty:boolean};
async function request<T>(path:string,method='GET',body?:unknown):Promise<T>{const response=await fetch(`/api${path}`,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:`请求失败（HTTP ${response.status}）`);return value;}

export default function ConflictPanel({task,blocked,onDirty,onActivity:reportActivity,onUpdated}:{task:TaskProp;blocked:boolean;onDirty:(dirty:boolean)=>void;onActivity:(label:string)=>void;onUpdated:(task:unknown)=>void}){
 const onActivity=useOwnedActivity(reportActivity,`${task.id}:${task.revision}`);
 const scope=`${task.id}:${task.revision}`;
 const taskRef=useRef<ConflictContext>({taskId:task.id,revision:task.revision});
 taskRef.current={taskId:task.id,revision:task.revision};
 const alive=useRef(true),loadSeq=useRef(0),actionSeq=useRef(0);
 const [view,setView]=useState<{scope:string;state:State|null}>({scope:'',state:null});
 const [editor,setEditor]=useState<ScopeEditor>({scope:'',text:'',dirty:false});
 const editorRef=useRef(editor);
 const [loadView,setLoadView]=useState<{scope:string;loading:boolean;error:string}>({scope:'',loading:false,error:''});
 const [workingView,setWorkingView]=useState<{scope:string;label:string}>({scope:'',label:''});
 const [errorView,setErrorView]=useState<{scope:string;text:string}>({scope:'',text:''});
 const [choices,setChoices]=useState<Record<string,string>>({});
 const [ack,setAck]=useState(false);
 const [replacementAck,setReplacementAck]=useState<Record<string,boolean>>({});
 const [dismissReasons,setDismissReasons]=useState<Record<string,string>>({});
 const [dismissAck,setDismissAck]=useState<Record<string,boolean>>({});

 const saveEditor=(next:ScopeEditor)=>{editorRef.current=next;setEditor(next)};
 const clearSelections=()=>{setChoices({});setReplacementAck({});setAck(false);setDismissReasons({});setDismissAck({})};
 const currentView=view.scope===scope?view.state:null;
 const state=currentView&&stateMatchesTask(currentView,{taskId:task.id,revision:task.revision})?currentView:null;
 const draft=editor.scope===scope?editor.text:'';
 const dirty=editor.scope===scope?editor.dirty:false;
 const loading=view.scope!==scope||loadView.scope!==scope||loadView.loading;
 const loadError=loadView.scope===scope?loadView.error:'';
 const working=workingView.scope===scope?workingView.label:'';
 const error=errorView.scope===scope?errorView.text:'';

 const loadConflicts=async(target:ConflictContext)=>{
  const targetScope=`${target.taskId}:${target.revision}`;
  const seq=++loadSeq.current;
  if(!alive.current)return;
  setLoadView({scope:targetScope,loading:true,error:''});
  try{
   const value=await request<State>(`/tasks/${target.taskId}/conflicts`);
   if(!alive.current||loadSeq.current!==seq)return;
   const now=taskRef.current;
   if(now.taskId!==target.taskId||now.revision!==target.revision)return;
   const localDirty=editorRef.current.scope===targetScope&&editorRef.current.dirty;
   if(localDirty){
    if(loadSeq.current===seq)setLoadView(prev=>prev.scope===targetScope?{...prev,loading:false}:prev);
    return;
   }
   if(!loadResponseUsable(value,target,seq,loadSeq.current,localDirty)){
    setView({scope:targetScope,state:null});
    clearSelections();
    setLoadView({scope:targetScope,loading:false,error:'冲突清单缺失任务或修订身份，或不属于当前任务修订，未显示；请只读重载。'});
    return;
   }
   setView({scope:targetScope,state:value});
   saveEditor({scope:targetScope,text:value.record?JSON.stringify(value.record.review,null,2):'',dirty:false});
   onDirty(false);
   setLoadView({scope:targetScope,loading:false,error:''});
  }catch(e){
   if(!alive.current||loadSeq.current!==seq)return;
   const now=taskRef.current;
   if(now.taskId!==target.taskId||now.revision!==target.revision)return;
   setView({scope:targetScope,state:null});
   clearSelections();
   setLoadView({scope:targetScope,loading:false,error:e instanceof Error?e.message:'冲突清单读取失败'});
  }
 };

 useEffect(()=>{
  const currentScope=`${task.id}:${task.revision}`;
  alive.current=true;
  loadSeq.current++;actionSeq.current++;
  setView({scope:currentScope,state:null});
  saveEditor({scope:currentScope,text:'',dirty:false});
  onDirty(false);
  clearSelections();
  setWorkingView({scope:currentScope,label:''});
  setErrorView({scope:currentScope,text:''});
  setLoadView({scope:currentScope,loading:true,error:''});
  void loadConflicts({taskId:task.id,revision:task.revision});
  return()=>{alive.current=false;loadSeq.current++;actionSeq.current++;onDirty(false)};
 },[task.id,task.revision,onDirty]);

 const edit=(value:string)=>{
  saveEditor({scope,text:value,dirty:true});
  onDirty(true);
  clearSelections();
  setErrorView({scope,text:''});
 };
 const revert=()=>{
  if(!state||blocked||working||loading||loadError)return;
  saveEditor({scope,text:state.record?JSON.stringify(state.record.review,null,2):'',dirty:false});
  onDirty(false);
  setErrorView({scope,text:''});
 };
 const disabled=blocked||!!working||loading||!!loadError;
 const unavailable=disabled||!state;

 const act=async(label:string,path:string,body:unknown)=>{
  const started=taskRef.current;
  const startedScope=`${started.taskId}:${started.revision}`;
  if(!alive.current||!state||!stateMatchesTask(state,started)||loading||loadError||working)return;
  if(!(path==='/conflicts'&&dirty)&&dirty)return;
  const actionId=++actionSeq.current;
  setWorkingView({scope:startedScope,label});
  setErrorView({scope:startedScope,text:''});
  onActivity(label);
  try{
   const raw=await request<unknown>(`/tasks/${started.taskId}${path}`,'POST',body);
   if(!alive.current||actionSeq.current!==actionId)return;
   const now=taskRef.current;
   if(now.taskId!==started.taskId||now.revision!==started.revision)return;
   if(!postResultUsable(started,raw)){
    setErrorView({scope:startedScope,text:'保存回执与当前任务或修订不符，未采用；请只读重载核对。'});
    return;
   }
   onUpdated(raw);
   saveEditor({scope:startedScope,text:editorRef.current.scope===startedScope?editorRef.current.text:'',dirty:false});
   onDirty(false);
   clearSelections();
   if(path==='/conflicts/confirm')await loadConflicts({taskId:started.taskId,revision:started.revision});
  }catch(e){
   if(!alive.current||actionSeq.current!==actionId)return;
   const now=taskRef.current;
   if(now.taskId!==started.taskId||now.revision!==started.revision)return;
   setErrorView({scope:startedScope,text:e instanceof Error?e.message:'请求失败'});
   if(path==='/conflicts/generate'){
    try{
     const fresh=await request<unknown>(`/tasks/${started.taskId}`);
     if(alive.current&&actionSeq.current===actionId&&taskRef.current.taskId===started.taskId&&taskRef.current.revision===started.revision&&postResultUsable(started,fresh))onUpdated(fresh);
    }catch{}
   }
  }finally{
   if(alive.current&&actionSeq.current===actionId&&taskRef.current.taskId===started.taskId&&taskRef.current.revision===started.revision){
    setWorkingView(prev=>prev.scope===startedScope?{scope:startedScope,label:''}:prev);
    onActivity('');
   }
  }
 };
 const save=()=>{
  if(!state||disabled)return;
  try{const review=JSON.parse(draft);void act('保存需求冲突清单','/conflicts',{revision:task.revision,review});}
  catch{setErrorView({scope,text:'检查清单不是有效 JSON，未发送。'});}
 };

 return <section className="conflict-panel"><div className="listhead"><b>需求分歧与裁定</b><small>{loading?'读取中…':loadError?'读取失败':!state?'尚未加载':state.confirmed?'当前已列分歧已复核':state.stale?'来源变化，需重新检查':state.record?'待复核／裁定':'尚未检查'}</small></div>
  <p className="hint">对照描述、资料和本任务已确认的历史。模型只提出建议，来源不同不一定矛盾；正确业务事实由用户裁定。保存后，该任务的需求确认与搭建将要求冲突检查。</p>
  {error&&<div role="alert" className="alert error">{error}</div>}
  {loadError&&<div className="callout amber" role="alert"><span>冲突清单读取失败：{loadError}。当前不可编辑或提交，请只读重载。</span><button className="secondary" onClick={()=>void loadConflicts(taskRef.current)}>只读重载</button></div>}
  {loading&&<p role="status" className="hint">正在读取当前任务修订的冲突清单，暂不可编辑或提交。</p>}
  {state?.blockers.map((text,i)=><div className="callout amber" key={i}>{text}</div>)}
  <button className="secondary full" disabled={unavailable||dirty} onClick={()=>void act('请求模型检查需求冲突','/conflicts/generate',{revision:task.revision})}>请求模型检查需求冲突</button>
  {working&&<p role="status">{working}。模型检查受本轮时间与费用估算限制，进度和暂停见下方；已派发调用不能撤回。</p>}
  {state?.record&&<><p className="hint">来源：{state.record.source==='model'?'模型建议':state.record.source==='user_decision'?'用户裁定':state.record.source==='explicit_source_dismissal'?'明确撤销失效来源':'人工检查'} · 原修订 v{state.record.origin_revision}</p><div className="callout">{state.record.review.notes}</div>
  {(()=>{const materialScope=describeMaterialScope(state.record,{stale:state.stale});return <div className="conflict-material-scope"><p className="hint"><b>{materialScope.title}</b></p><p className="hint">{materialScope.summary}</p>{materialScope.notes.map((line,i)=><p className="hint" role="note" key={i}>{line}</p>)}{materialScope.rows.length>0&&<details><summary>逐份材料名称／ID／摘要／发送字数 · {materialScope.rows.length} 份</summary>{materialScope.rows.map((row,i)=><div className="callout" key={`${row.id}-${i}`}><b>{row.title}</b>{row.meta.map((line,j)=><div className="hint" key={j}>{line}</div>)}</div>)}</details>}</div>})()}
  {(()=>{
   const changes=describeSourceChanges(state.source_changes,{stale:state.stale});
   if(!changes.visible)return null;
   return <div className="conflict-source-changes">
    <p className="hint"><b>{changes.title}</b></p>
    <p className="hint">{changes.summary}</p>
    {changes.notes.map((line,i)=><p className="hint" role="note" key={i}>{line}</p>)}
    {changes.rows.length>0&&<details open>
     <summary>发生来源变动的冲突 · {changes.rows.length} 条（仅上一轮相同ID条目）</summary>
     {changes.rows.map(row=><div className="callout" key={row.conflictId}>
      <b>{row.conflictId}</b>
      {row.noCommonSource&&<div className="callout amber" role="note">保存前后没有共同的来源标识（按类型与ID）；旧来源不能视为当前证据。</div>}
      {row.removed.length>0&&<div>
       <b>旧来源移除或引文变动前（仅历史对照，不是当前证据）</b>
       {row.removed.map((source,i)=>{
        const evidence=describeSourceEvidence(source,{versions:task.versions,previousCheck:true});
        return <blockquote key={i}>
         <small>{source.kind} / {source.id}</small>
         <div><b>{evidence.title}</b></div>
         {evidence.meta.map((line,j)=><div key={j} className="hint">{line}</div>)}
         {evidence.limitations.map((line,j)=><div key={j} className="callout amber" role="note">{line}</div>)}
         <p>{source.quote}</p>
        </blockquote>;
       })}
      </div>}
      {row.added.length>0&&<div>
       <b>本次新增或变动后的来源（当前记录）</b>
       {row.added.map((source,i)=>{
        const evidence=describeSourceEvidence(source,{materials:task.materials,versions:task.versions,stale:state.stale});
        return <blockquote key={i}>
         <small>{source.kind} / {source.id}</small>
         <div><b>{evidence.title}</b></div>
         {evidence.meta.map((line,j)=><div key={j} className="hint">{line}</div>)}
         {evidence.limitations.map((line,j)=><div key={j} className="callout amber" role="note">{line}</div>)}
         <p>{source.quote}</p>
        </blockquote>;
       })}
      </div>}
      {row.quoteChanges.length>0&&<div>
       <b>引文变动</b>
       {row.quoteChanges.map((change,i)=><div key={i} className="hint">{change.kind} / {change.id}：旧引文 {change.previousQuotes.length} 条 → 当前引文 {change.currentQuotes.length} 条；旧引文仅见上方历史对照，新引文见本次来源，整条文字精确比较。</div>)}
      </div>}
     </div>)}
    </details>}
   </div>;
  })()}
  {state.stale&&<p className="hint">检查已过期：以下为旧引文；旧材料来源只保留引文与ID，不按当前材料重新标注名称、摘要或参考方式，也不能用同名新材料替代。</p>}
  {state.record.review.conflicts.map(row=>{const choice=row.options.find(o=>o.id===choices[row.id]);const candidate=state.dismissal_candidates.find(c=>c.conflict_id===row.id);return <details className="conflict-item" key={row.id} open><summary>{row.id} · {row.title}</summary><p>{row.question}</p>{row.sources.map((source,i)=>{const evidence=describeSourceEvidence(source,{materials:task.materials,versions:task.versions,stale:state.stale});return <blockquote key={i}><small>{source.kind} / {source.id}</small><div><b>{evidence.title}</b></div>{evidence.meta.map((line,j)=><div key={j} className="hint">{line}</div>)}{evidence.limitations.map((line,j)=><div key={j} className="callout amber" role="note">{line}</div>)}<p>{source.quote}</p></blockquote>})}
   <div className="callout">推荐：{row.options.find(o=>o.id===row.recommended_option_id)?.label}。理由：{row.recommendation_reason}。尚未替你选择。</div>
   {row.options.map(option=><div className="conflict-option" key={option.id}><b>{option.label}</b><p>体验／范围：{option.experience}</p><p>费用：{option.cost}</p><p>人工：{option.manual_work}</p></div>)}
   <label className="field"><span>明确选择处理方案</span><select aria-label={`冲突方案 ${row.id}`} disabled={disabled||dirty||state.stale} value={choices[row.id]||''} onChange={e=>{setChoices(xs=>({...xs,[row.id]:e.target.value}));setReplacementAck(xs=>({...xs,[row.id]:false}))}}><option value="">请选择，不默认采用推荐项</option>{row.options.map(option=><option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
   {choice&&<><div className="callout amber">该方案将完整替换以下需求字段，清除需求／配置确认并使流程及覆盖检查过期。核对未被意外删掉的其他规则，再确认。</div>{Object.entries(choice.requirements_patch).map(([key,value])=><details key={key} open><summary>字段 {key} · 完整替换前后</summary><b>当前原文</b><pre>{task.requirements[key as keyof typeof task.requirements]}</pre><b>拟写入全文</b><pre>{value}</pre></details>)}<label className="conflict-check"><input type="checkbox" disabled={disabled||dirty||state.stale} checked={!!replacementAck[row.id]} onChange={e=>setReplacementAck(xs=>({...xs,[row.id]:e.target.checked}))}/>我已核对所有字段的完整替换，明确接受此方案的体验、费用和人工影响，没有无意省略其他规则</label><button className="primary full" disabled={disabled||dirty||state.stale||!replacementAck[row.id]} onClick={()=>void act('应用明确冲突决定','/conflicts/decide',{revision:task.revision,review_token:state.review_token,conflict_id:row.id,option_id:choice.id,acknowledge_review:true,acknowledge_replacement:replacementAck[row.id]})}>确认该方案并写回需求</button></>}
   {candidate&&<div className="callout amber"><p>此冲突引用的资料已从本任务移除（{candidate.missing_material_ids.join('、')}），原引文已无法再核对。你可以明确撤销这一失效条目，只将它从待裁定清单移除；这不判定相关事实为假，也不代表其余来源一致。</p><label className="field"><span>失效冲突撤销说明 {row.id}</span><textarea aria-label={`失效冲突撤销说明 ${row.id}`} value={dismissReasons[row.id]||''} onChange={e=>setDismissReasons(xs=>({...xs,[row.id]:e.target.value}))} disabled={disabled||dirty} spellCheck={false}/></label><label className="conflict-check"><input type="checkbox" disabled={disabled||dirty} checked={!!dismissAck[row.id]} onChange={e=>setDismissAck(xs=>({...xs,[row.id]:e.target.checked}))}/>我已复核其余现行来源，明确只撤销此条来源已删除的失效冲突；这不表示相关事实被证明为假，也不表示所有来源一致</label><button className="secondary full" disabled={disabled||dirty||!dismissAck[row.id]||!((dismissReasons[row.id]||'').trim())} onClick={()=>void act('明确撤销失效冲突','/conflicts/dismiss',{revision:task.revision,review_token:state.review_token,conflict_id:row.id,reason:(dismissReasons[row.id]||'').trim(),acknowledge_review:true,acknowledge_dismissal:!!dismissAck[row.id]})}>明确撤销此失效冲突</button></div>}
  </details>})}
  {!state.record.review.conflicts.length&&<><p className="hint">当前没有已列待裁定项，不代表所有资料已证明无矛盾；来源截断或遗漏仍需人工检查。</p><label className="conflict-check"><input type="checkbox" disabled={disabled||dirty||state.stale} checked={ack} onChange={e=>setAck(e.target.checked)}/>我已复核当前检查范围和决定，未解决的重要分歧已明确列出</label><button className="primary full" disabled={disabled||dirty||state.stale||!ack} onClick={()=>void act('确认当前分歧处理','/conflicts/confirm',{revision:task.revision,review_token:state.review_token,acknowledge_review:ack})}>确认当前检查结果</button></>}
  </>}
  <details className="conflict-editor"><summary>人工检查 JSON／修改来源与处理选项</summary><p className="hint">没有分歧时可保存空 conflicts 和真实检查说明，但空框架不等于已经检查。已有未决项不能删除；引文须来自真实来源，选项须给出完整替换文本。</p><textarea aria-label="需求冲突 JSON" value={draft} onChange={e=>edit(e.target.value)} disabled={unavailable} spellCheck={false} placeholder={'{"schema_version":1,"conflicts":[],"notes":"实际检查范围与限制"}'}/><div className="actions"><button className="secondary" disabled={unavailable||!dirty} onClick={save}>校验并保存冲突检查</button><button className="secondary" disabled={unavailable||!dirty} onClick={revert}>撤销未保存冲突修改</button></div></details>
  {dirty&&<div className="callout amber">冲突草稿未保存，其他方案编辑与构建已暂停；切换页面仍保留。</div>}
  {!!state?.decisions.length&&<details><summary>已记录的用户决定 · {state.decisions.length}</summary>{state.decisions.map((item,index)=><div className="callout" key={index}><b>{item.conflict.id} · {item.conflict.title}</b><p>选择方案：{item.selected_option.label}（来源修订 v{item.source_revision} → 结果修订 v{item.result_revision}）</p><p className="hint">历史裁定来源（不按当前材料重新标注）：</p>{item.conflict.sources.map((source,i)=>{const evidence=describeSourceEvidence(source,{versions:task.versions,historical:true});return <blockquote key={i}><small>{source.kind} / {source.id}</small><div><b>{evidence.title}</b></div>{evidence.meta.map((line,j)=><div key={j} className="hint">{line}</div>)}{evidence.limitations.map((line,j)=><div key={j} className="hint" role="note">{line}</div>)}<p>{source.quote}</p></blockquote>})}<details><summary>完整替换与历史 JSON</summary><pre>{JSON.stringify(item,null,2)}</pre></details></div>)}<p className="hint">历史决定保留来源、选项和实际写回文本；不自动判为当前方案已实现。</p></details>}
  {!!state?.dismissals.length&&<details><summary>已明确撤销的失效冲突 · {state.dismissals.length}</summary>{state.dismissals.map((item,index)=><div className="callout" key={index}><b>{item.conflict.id} · {item.conflict.title}</b><p>撤销说明：{item.reason}</p><p>缺失来源：{item.missing_material_ids.join('、')} · 来源修订 v{item.source_revision} → 结果修订 v{item.result_revision}</p><p className="hint">这是来源删除后的明确撤销记录，不是需求方案替换；不判定原事实为假，也不代表所有来源一致。</p></div>)}</details>}
 </section>;
}
