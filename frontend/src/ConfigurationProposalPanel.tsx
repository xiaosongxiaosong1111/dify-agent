import {useOwnedActivity} from './useActivityOwnership';
import {useEffect,useRef,useState} from 'react';
import {buildDatasetProposalDiff,DATASET_DIFF_NOTICES,datasetChangeLabel,datasetStatusLabel,type DatasetCatalogState,type DatasetEntry,type DatasetProposalDiff} from './datasetProposalDiff';
import {approvalForBinding,proposalApprovalBinding,snapshotExpired,snapshotExpiresAt,type ProposalApproval} from './configurationApproval';
type Reason={field:string;reason:string;experience:string;cost:string;manual_work:string;before:unknown;after:unknown;changed:boolean};
type State={revision?:number;snapshot_current:boolean;snapshot:{id?:string;observed_at:string;environment_id?:string|null;environment_stamp?:string|null;errors:string[];models_truncated:boolean;datasets_truncated:boolean;models:{model:string;provider:string;rules_status:string}[];datasets:{id:string;name?:string}[]}|null;discovery?:{status:string;message?:string};record:{id:string;task_id?:string;origin_revision?:number;status:string;proposal_token:string;resource_warnings:string[];candidate:{notes:string;open_issues:{question:string;recommendation:string;experience:string;cost:string;manual_work:string}[]}}|null;stale:boolean;can_adopt:boolean;diffs:Reason[];history:unknown[];scope_note:string};
const labels:Record<string,string>={dify_model_provider:'Dify 模型供应商',dify_model:'应用模型',temperature:'Temperature',max_tokens:'输出 token 上限',model_parameters:'扩展模型参数',dataset_ids:'知识库选择',retrieval_top_k:'检索 Top K',conversation_memory:'Chatflow 记忆',memory_turns:'历史轮数',opening_statement:'开场白',suggested_questions:'建议问题',mock_dependencies:'模拟依赖',resource_plan:'资源操作方案'};
const display=(v:unknown)=>v===null?'无':typeof v==='string'?v||'空':JSON.stringify(v,null,2);
const wrappedText={overflowWrap:'anywhere',wordBreak:'break-word',whiteSpace:'pre-wrap'} as const;
const datasetRawStyle={...wrappedText,maxHeight:140,overflow:'auto'} as const;
function DatasetEntryList({entries}:{entries:DatasetEntry[]}){
 if(!entries.length)return <p>无</p>;
 return <ul style={{listStyle:'none',padding:0,margin:0}}>{entries.map((item,index)=><li key={`${index}-${item.id}`} style={{marginBottom:6}}>
  <div><b>{datasetStatusLabel(item.status)}</b>{item.duplicate?`（重复 ID，共 ${item.duplicateCount} 次）`:''}</div>
  <div>ID：<code style={wrappedText}>{item.id}</code></div>
  {item.catalog&&item.catalog.state==='matched'&&<>
   <div>名称：<span style={wrappedText}>{item.catalog.nameMissing?'未提供':item.catalog.name}{item.catalog.nameTruncated?'…（已截断）':''}</span></div>
   <div>描述：<span style={wrappedText}>{item.catalog.descriptionMissing?'未提供':item.catalog.description}{item.catalog.descriptionTruncated?'…（已截断）':''}</span></div>
   <div>可用文档数：{item.catalog.availableDocuments===null?'未知':item.catalog.availableDocuments}</div>
  </>}
  {item.catalog&&item.catalog.state==='missing'&&<div>目录记录：未找到该 ID</div>}
  {item.catalog&&item.catalog.state==='ambiguous'&&<div>目录记录：同 ID 多条记录，未取第一条</div>}
 </li>)}</ul>;
}
function DatasetProposalDetail({model}:{model:DatasetProposalDiff}){
 return <div className="dataset-proposal-diff" style={{marginTop:8}}>
  <b>目录记录</b>
  <p className="hint">{datasetChangeLabel(model.state)}</p>
  {model.catalogNotice&&<p className="callout amber" style={wrappedText}>{model.catalogNotice}</p>}
  <div className="configuration-values">
   <div><small>当前／生成前（按原顺序）</small><DatasetEntryList entries={model.before}/></div>
   <div><small>拟议值（按提议顺序）</small>{model.state==='cleared'?<p>明确清空：不选任何知识库。</p>:<DatasetEntryList entries={model.after}/>}</div>
  </div>
  {model.notices.map((notice,i)=><p className="callout amber" key={i} style={wrappedText}>{notice.text}</p>)}
  <p className="hint">{DATASET_DIFF_NOTICES.scope}</p>
  <p className="hint">{DATASET_DIFF_NOTICES.verify}</p>
 </div>;
}
async function request<T>(path:string,body?:unknown):Promise<T>{const r=await fetch(`/api${path}`,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:undefined);let v;try{v=await r.json()}catch{throw Error(`接口未返回可读取的结果（HTTP ${r.status}），请检查服务状态。`)}if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:`请求失败（HTTP ${r.status}）`);return v;}
export default function ConfigurationProposalPanel({task,blocked,onDirty,onActivity:reportActivity,onUpdated,onDiscuss}:{task:{id:string;revision:number;requirements_confirmed:boolean;status:string};blocked:boolean;onDirty:(v:boolean)=>void;onActivity:(s:string)=>void;onUpdated:(v:unknown)=>void;onDiscuss:(text:string)=>void}){
 const onActivity=useOwnedActivity(reportActivity,`${task.id}:${task.revision}`);
 const [state,setState]=useState<State|null>(null),[error,setError]=useState(''),[working,setWorking]=useState(''),[approval,setApproval]=useState<ProposalApproval|null>(null),[clock,setClock]=useState(()=>Date.now());
 const taskIdRef=useRef(task.id),revisionRef=useRef(task.revision),mountedRef=useRef(true),requestSeq=useRef(0),onDirtyRef=useRef(onDirty),finalLoadRef=useRef(false);
 taskIdRef.current=task.id;revisionRef.current=task.revision;onDirtyRef.current=onDirty;
 useEffect(()=>{mountedRef.current=true;return()=>{mountedRef.current=false;requestSeq.current+=1;};},[]);
 const reset=()=>{setApproval(null);onDirtyRef.current(false)};
 const isLive=(taskId:string,revision:number)=>mountedRef.current&&taskIdRef.current===taskId&&revisionRef.current===revision;
 const load=async():Promise<{kind:'ok';state:State}|{kind:'stale'}|{kind:'error';message:string}>=>{
  const taskId=task.id,revision=task.revision,seq=++requestSeq.current;
  try{
   const v=await request<State>(`/tasks/${taskId}/configuration-proposal`);
   if(!isLive(taskId,revision)||requestSeq.current!==seq)return {kind:'stale'};
   const responseMatches=v?.revision===revision&&(!v.record||v.record.task_id===taskId);
   if(!responseMatches){
    reset();setState(null);
    return {kind:'error',message:'配置方案响应与当前任务或修订不一致，已拒绝该响应并清除旧勾选；请重新加载核对。'};
   }
   setState(v);setClock(Date.now());
   return {kind:'ok',state:v};
  }catch(e){
   if(!isLive(taskId,revision)||requestSeq.current!==seq)return {kind:'stale'};
   return {kind:'error',message:e instanceof Error?e.message:'请求失败'};
  }
 };
 useEffect(()=>{
  requestSeq.current+=1;finalLoadRef.current=false;
  setState(null);setApproval(null);setWorking('');setError('');onDirtyRef.current(false);
  let cancelled=false;
  void load().then(result=>{
   if(cancelled||!isLive(task.id,task.revision))return;
   if(result.kind==='error')setError(result.message);
   else if(result.kind==='ok')setError('');
  });
  return ()=>{cancelled=true;requestSeq.current+=1;};
 },[task.id,task.revision]);
 useEffect(()=>{
  if(working==='adopt'||(!working&&task.status!=='planning'&&state?.discovery?.status!=='running'))return;
  let active=true;
  const timer=setInterval(()=>{
   if(!active||finalLoadRef.current)return;
   void load().then(result=>{
    if(!active)return;
    if(result.kind==='error')setError(result.message);
    else if(result.kind==='ok')setError('');
   });
  },1500);
  return ()=>{active=false;clearInterval(timer);};
 },[task.id,task.revision,task.status,working,state?.discovery?.status]);
 const snapshot=state?.snapshot??null;
 const snapshotExpires=snapshotExpiresAt(snapshot);
 useEffect(()=>{
  if(!snapshot||snapshotExpires===null)return;
  const delay=snapshotExpires-Date.now();
  if(delay<=0)return;
  const timer=setTimeout(()=>setClock(Date.now()),delay+50);
  return ()=>clearTimeout(timer);
 },[snapshot,snapshotExpires]);
 const nowMs=Math.max(clock,Date.now());
 const snapshotIsExpired=snapshot?snapshotExpired(snapshot,nowMs):false;
 const snapshotUsable=!!state?.snapshot&&state.snapshot_current&&!snapshotIsExpired;
 const binding=state?proposalApprovalBinding({taskId:task.id,revision:task.revision,state,snapshotUsable,nowMs}):null;
 const activeApproval=approvalForBinding(approval,binding);
 const ack=activeApproval?.ack===true,unverified=activeApproval?.unverified===true,mocks=activeApproval?.mocks===true;
 useEffect(()=>{
  if(approval&&approval.binding!==binding)setApproval(null);
 },[approval,binding]);
 const editing=ack||unverified||mocks;
 useEffect(()=>{onDirtyRef.current(editing);},[editing]);
 const updateApproval=(field:'ack'|'unverified'|'mocks',checked:boolean)=>{
  if(!binding||!snapshotUsable)return;
  const base=activeApproval??{binding,ack:false,unverified:false,mocks:false};
  const next:ProposalApproval=field==='ack'?{...base,ack:checked}:field==='unverified'?{...base,unverified:checked}:{...base,mocks:checked};
  setApproval(next);
  onDirtyRef.current(next.ack||next.unverified||next.mocks);
 };
 const mockChanged=!!state?.diffs.some(d=>d.field==='mock_dependencies'&&d.changed);
 const disabled=blocked||!!working||state?.discovery?.status==='running';
 const action=async(kind:'resources'|'generate'|'adopt')=>{
  const taskId=task.id,revision=task.revision;
  const stillLive=()=>isLive(taskId,revision);
  const currentState=state;
  if(kind==='adopt'){
   const requestNow=Date.now();
   const expiredNow=!!currentState?.snapshot&&snapshotExpired(currentState.snapshot,requestNow);
   if(!currentState||!currentState.record||currentState.record.status!=='proposed'||!currentState.can_adopt||!snapshotUsable||expiredNow||!binding||!activeApproval||!ack||(currentState.record.resource_warnings.length>0&&!unverified)||(mockChanged&&!mocks)){
    if(expiredNow)setClock(requestNow);
    reset();
    setError('当前方案、目录快照或确认状态已变化，请重新读取并核对后再采纳。');
    return;
   }
  }
  const label=kind==='resources'?'读取 Dify 配置依据':kind==='generate'?'请求模型生成配置方案':'采纳具体配置方案';
  setWorking(kind);onActivity(label);setError('');
  try{
   const payload:Record<string,unknown>={revision};
   if(kind==='adopt'){
    const record=state!.record!;
    Object.assign(payload,{proposal_id:record.id,proposal_token:record.proposal_token,acknowledge_changes:ack,acknowledge_unverified_resources:unverified,acknowledge_mock_changes:mocks});
   }
   let result:unknown;
   try{
    result=await request(`/tasks/${taskId}/configuration-proposal/${kind}`,payload);
   }catch(e){
    if(!stillLive())return;
    const message=e instanceof Error?e.message:'请求失败';
    reset();setError(message);
    finalLoadRef.current=true;
    const reloaded=await load();
    if(!stillLive())return;
    if(reloaded.kind==='error'){
     setState(null);reset();
     setError(`${message}；刷新最新配置方案失败：${reloaded.message}。请重新加载并重新核对，不要重复提交。`);
    }
    if(kind==='generate'){
     try{const updated=await request(`/tasks/${taskId}`);if(stillLive())onUpdated(updated);}catch{}
    }
    return;
   }
   if(!stillLive())return;
   reset();
   if(kind==='adopt'){onUpdated(result);return;}
   finalLoadRef.current=true;
   const reloaded=await load();
   if(!stillLive())return;
   if(kind!=='resources')onUpdated(result);
   if(reloaded.kind==='error'){
    setError(`操作已返回，但刷新最新配置方案失败：${reloaded.message}。请重新加载并核对，不要重复提交。`);
   }
  }finally{
   if(stillLive()){finalLoadRef.current=false;setWorking('');}
   onActivity('');
  }
 };
 const catalogState:DatasetCatalogState=!state?.snapshot?'missing':state.record?.status!=='proposed'?'historical':state.stale?'changed':!snapshotUsable?'stale':'current';
 return <section className="configuration-proposal"><div className="paneltitle"><span><b>具体配置方案</b><small>依据实际目录 · 集中展示 · 明确采纳</small></span></div>{error&&<div className="alert error" role="alert">{error}</div>}{state&&<>
  <p className="hint">{state.scope_note}</p><p className="hint">生成方案会把本任务需求、配置、近期讨论、当前流程和目录元数据发送给已配置的搭建助手模型服务，并产生模型费用。目录包括模型标识／参数规则和知识库 ID／名称／描述／文档数量；不会从加密凭据存储中取出 Key 或密码放入提示词。请通过独立凭据入口填写密钥。</p><fieldset disabled={disabled||editing}><div className="actions"><button className="secondary" onClick={()=>void action('resources')}>读取配置依据</button><button className="primary" disabled={!snapshotUsable||!task.requirements_confirmed} onClick={()=>void action('generate')}>请求 Sierra 给出配置方案</button></div>{!task.requirements_confirmed&&<p className="hint">先确认当前需求，再生成具体配置；读取目录不会产生模型费用。</p>}</fieldset>
  {state.snapshot&&!snapshotUsable&&<p className="callout amber">{snapshotIsExpired?'目录快照已超过 15 分钟有效期，已不能继续采纳；请重新读取配置依据（本页不会自动请求目录），最终以后端判定为准。':'目录快照已过期或环境已变化，已不能继续采纳；请重新读取配置依据。'}</p>}
  {state.discovery?.status==='running'&&<div className="callout">正在只读获取目录与规则；不会新建或修改 Dify 资源。</div>}
  {state.snapshot&&<details><summary>配置依据 · {snapshotUsable?'当前快照':'已过期／环境变化'}</summary><p>读取时间：{new Date(state.snapshot.observed_at).toLocaleString('zh-CN')} · 有效期 15 分钟</p><p>{state.snapshot.models.length} 个模型候选 · {state.snapshot.datasets.length} 个知识库记录</p>{state.snapshot.models_truncated&&<p>本次仅核对最多 6 个可用模型，优先当前选择，不代表全部模型。</p>}{state.snapshot.datasets_truncated&&<p>本次仅读取前 300 个知识库记录，未读部分不能自动选择。</p>}{state.snapshot.errors.map((text,i)=><p className="callout amber" key={i}>{text}</p>)}<pre>{JSON.stringify({models:state.snapshot.models.map(m=>({model:m.model,provider:m.provider,rules:m.rules_status})),datasets:state.snapshot.datasets},null,2)}</pre></details>}
  {state.record&&<><div className={`callout ${state.stale||state.record.candidate.open_issues.length?'amber':''}`}>{state.record.status==='adopted'?'方案已采纳；请复核流程并明确确认配置。':state.stale?'方案已过期：需求、配置、环境或目录依据变化，请重新生成。':state.record.candidate.open_issues.length?'方案仍有待决定事项，尚不能采纳。':'方案已生成，当前配置尚未改变。'}<p>{state.record.candidate.notes}</p></div>
   {state.diffs.map(row=>{
    const isDataset=row.field==='dataset_ids';
    const datasetModel=isDataset?buildDatasetProposalDiff({proposed:true,before:row.before,after:row.after,snapshot:state?.snapshot??null,catalogState}):null;
    return <article className="configuration-diff" key={row.field}><b>{labels[row.field]||row.field} · {row.changed?'拟议修改':'保留当前设置'}</b><div className="configuration-values"><div><small>当前／生成前</small><pre style={isDataset?datasetRawStyle:undefined}>{display(row.before)}</pre></div><div><small>拟议值</small><pre style={isDataset?datasetRawStyle:undefined}>{display(row.after)}</pre></div></div>{datasetModel&&<DatasetProposalDetail model={datasetModel}/>}{isDataset&&<div style={{marginTop:8}}><b>模型理由</b></div>}<p>理由：{row.reason}</p><dl><dt>体验</dt><dd>{row.experience}</dd><dt>费用</dt><dd>{row.cost}</dd><dt>人工</dt><dd>{row.manual_work}</dd></dl><button className="secondary" disabled={disabled||editing} onClick={()=>onDiscuss(`关于配置方案中的“${labels[row.field]||row.field}”，请解释推荐依据和替代选择，以及体验、费用、人工影响。我尚未接受当前建议，不要自动修改配置。`)}>讨论这一项</button></article>;
   })}
   {state.record&&!state.diffs.some(row=>row.field==='dataset_ids')&&<article className="configuration-diff"><b>知识库选择 · 未提议修改</b><p className="hint">本次方案未提议修改知识库选择，保留当前默认选库；只有显式给出空数组才表示清空。</p></article>}
   {state.record.candidate.open_issues.map((issue,i)=><div className="configuration-issue" key={i}><b>{issue.question}</b><p>{issue.recommendation}</p><p>体验：{issue.experience} · 费用：{issue.cost} · 人工：{issue.manual_work}</p><button className="secondary" disabled={disabled||editing} onClick={()=>onDiscuss(`关于配置缺口“${issue.question}”，请深入讨论替代方案和体验、费用、人工影响。我尚未确认替代方案。`)}>讨论缺口</button></div>)}
   {state.record.resource_warnings.map((text,i)=><p className="callout amber" key={i}>{text}</p>)}
   {state.record.status==='proposed'&&<fieldset disabled={disabled||!snapshotUsable}><label className="configuration-ack"><input type="checkbox" checked={ack} onChange={e=>updateApproval('ack',e.target.checked)}/>我已核对所有修改前后值及影响，明确采纳此方案；不会自动确认配置或执行 Dify 写入。</label>{!!state.record.resource_warnings.length&&<label className="configuration-ack"><input type="checkbox" checked={unverified} onChange={e=>updateApproval('unverified',e.target.checked)}/>我接受上述资源尚未验证／未就绪的限制，未将其当作实际可用。</label>}{mockChanged&&<label className="configuration-ack"><input type="checkbox" checked={mocks} onChange={e=>updateApproval('mocks',e.target.checked)}/>我明确接受模拟依赖的变更及体验、费用和人工影响。</label>}<div className="actions"><button className="primary" disabled={!state.can_adopt||!snapshotUsable||!binding||!ack||(!!state.record.resource_warnings.length&&!unverified)||(mockChanged&&!mocks)} onClick={()=>void action('adopt')}>采纳并保存配置方案</button><button className="secondary" disabled={!editing} onClick={reset}>撤销采纳选择</button></div></fieldset>}
  </>}
  {!!state.history.length&&<details><summary>方案历史 · {state.history.length} 条</summary><pre>{JSON.stringify(state.history,null,2)}</pre></details>}
 </>}</section>;
}
