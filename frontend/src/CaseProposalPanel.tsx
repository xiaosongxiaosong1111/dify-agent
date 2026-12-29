import {useOwnedActivity} from './useActivityOwnership';
import {useEffect, useRef, useState} from 'react';
import type {TestCase} from './AcceptancePanel';
import {canSubmitAdopt,checkProposalState,confirmationToken,proposalReceiptMatches} from './caseProposalIdentity';

type Item={id:string;category:string;purpose:string;source:{field:string;quote:string};node_ids:string[];case:Omit<TestCase,'id'>};
type State={task_id:string;revision:number;contract?:{source?:{kind:string;semantics?:unknown}}|null;generation_route?:{role:string;provider:{name:string;model:string}|null;blocker:string|null;upgrade?:{enabled:boolean;main_provider:{name:string;model:string}|null;max_model_http_requests:number}};record:{id:string;task_id:string;origin_revision:number;status:string;proposal_token:string;applied_revision?:number;generation_origin?:{provider_id:string;model:string;routing?:{selected_role:string;policy_revision:number;final_role?:string}}|null;candidate:{items:Item[];open_issues:{question:string;recommendation:string}[];notes:string}}|null;can_adopt:boolean;stale:boolean;blocker:string|null;scope_note:string;history:unknown[]};
const category:Record<string,string>={normal:'正常场景',branch:'关键分支',exception:'异常场景',conversation:'多轮对话'};
const fields:Record<string,string>={goal:'业务目标',audience:'目标用户',input:'输入内容',output:'期望输出',rules:'业务规则',knowledge:'资料与依赖',exceptions:'异常处理',tests:'验收场景'};
async function request<T>(path:string,body?:unknown):Promise<T>{
 const r=await fetch(`/api${path}`,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:undefined);
 let v;try{v=await r.json()}catch{throw Error(`接口未返回可读取结果（HTTP ${r.status}），请检查服务状态。`)}
 if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:`请求失败（HTTP ${r.status}）`);return v;
}
type Choice={identity:string;selected:string[];ack:boolean;confirmed:string};
const EMPTY_CHOICE:Choice={identity:'',selected:[],ack:false,confirmed:''};
const errorText=(e:unknown)=>e instanceof Error&&/[\u4e00-\u9fff]/.test(e.message)?e.message:'加载或请求失败，请刷新核对。';

export default function CaseProposalPanel({task,routingRefresh,blocked,onDirty,onActivity:reportActivity,onUpdated,onDiscuss}:{task:{id:string;revision:number;requirements_confirmed:boolean;status:string;plan_stale?:boolean};routingRefresh:string;blocked:boolean;onDirty:(v:boolean)=>void;onActivity:(v:string)=>void;onUpdated:(v:unknown)=>void;onDiscuss:(v:string)=>void}){
 const onActivity=useOwnedActivity(reportActivity,`${task.id}:${task.revision}`);
 const [state,setState]=useState<State|null>(null),[choice,setChoice]=useState<Choice>(EMPTY_CHOICE),[working,setWorking]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const currentRef=useRef({id:task.id,revision:task.revision});
 currentRef.current={id:task.id,revision:task.revision};
 const epochRef=useRef(0),seqRef=useRef(0),pollSeqRef=useRef(0),identityRef=useRef<string|null>(null),dirtyRef=useRef(false);
 const isCurrent=(id:string,rev:number,epoch:number)=>currentRef.current.id===id&&currentRef.current.revision===rev&&epochRef.current===epoch;
 const setDirty=(v:boolean,guard?:{id:string;rev:number;epoch:number})=>{
  if(guard&&!isCurrent(guard.id,guard.rev,guard.epoch))return;
  if(dirtyRef.current===v)return;
  dirtyRef.current=v;onDirty(v);
 };
 const clearChoice=(guard?:{id:string;rev:number;epoch:number})=>{
  if(guard&&!isCurrent(guard.id,guard.rev,guard.epoch))return;
  setChoice(prev=>prev.identity===''&&!prev.selected.length&&!prev.ack&&!prev.confirmed?prev:EMPTY_CHOICE);
  setDirty(false,guard);
 };
 const applyState=(v:State,id:string,rev:number,epoch:number,clearError=true)=>{
  if(!isCurrent(id,rev,epoch))return false;
  const checked=checkProposalState(v,{task_id:id,revision:rev});
  if(!checked.ok){
   identityRef.current=null;setState(null);
   clearChoice({id,rev,epoch});
   setNotice('建议状态校验失败，请刷新核对。');
   if(clearError)setError('状态与当前任务不一致，请刷新核对。');
   return false;
  }
  if(clearError)setError('');
  setState(prev=>{
   if(!prev||prev.task_id!==id||prev.revision!==rev)return v;
   const oldRecord=prev.record,newRecord=v.record;
   if(oldRecord&&newRecord&&oldRecord.id===newRecord.id&&oldRecord.status==='adopted'&&newRecord.status!=='adopted')return prev;
   return v;
  });
  const previous=identityRef.current,hadChoice=dirtyRef.current;
  identityRef.current=checked.identity;
  if(previous!==checked.identity){
   clearChoice({id,rev,epoch});
   setNotice(previous!==null?'候选已更换或失效，请重新核对并确认。':'');
  }
  if(checked.readOnly&&checked.identity!==null){
   clearChoice({id,rev,epoch});
   if(hadChoice&&previous===checked.identity)setNotice('当前建议不可采纳，选择与确认已清除，请重新核对。');
  }
  return true;
 };
 const failLoad=(e:unknown,id:string,rev:number,epoch:number)=>{
  if(!isCurrent(id,rev,epoch))return;
  setState(null);
  setError(errorText(e));
  clearChoice({id,rev,epoch});
  setNotice('加载失败，已隐藏旧候选并清除选择与确认，请手动刷新核对。');
 };
 const refresh=async()=>{
  const id=currentRef.current.id,rev=currentRef.current.revision,epoch=epochRef.current,seq=++seqRef.current;
  try{
   const v=await request<State>(`/tasks/${id}/case-proposal`);
   if(seq!==seqRef.current)return;
   if(applyState(v,id,rev,epoch))setNotice('');
  }catch(e){
   if(seq!==seqRef.current)return;
   failLoad(e,id,rev,epoch);
  }
 };
 useEffect(()=>{
  const id=task.id,rev=task.revision,epoch=++epochRef.current,live={on:true};
  seqRef.current++;identityRef.current=null;setChoice(EMPTY_CHOICE);setWorking('');setNotice('');
  dirtyRef.current=false;onDirty(false);
  const seq=++seqRef.current;
  request<State>(`/tasks/${id}/case-proposal`).then(v=>{
   if(live.on&&seq===seqRef.current)applyState(v,id,rev,epoch);
  }).catch(e=>{
   if(live.on&&seq===seqRef.current)failLoad(e,id,rev,epoch);
  });
  return()=>{live.on=false};
 },[task.id,task.revision,routingRefresh,onDirty]);
 useEffect(()=>{
  if(working||task.status!=='planning')return;
  const id=task.id,rev=task.revision,epoch=epochRef.current,primary=seqRef.current;let live=true;
  const timer=setInterval(()=>{
   const poll=++pollSeqRef.current;
   void request<State>(`/tasks/${id}/case-proposal`).then(v=>{
    if(live&&poll===pollSeqRef.current&&seqRef.current===primary&&isCurrent(id,rev,epoch))applyState(v,id,rev,epoch);
   }).catch(e=>{
    if(live&&poll===pollSeqRef.current&&seqRef.current===primary&&isCurrent(id,rev,epoch))failLoad(e,id,rev,epoch);
   });
  },1500);
  return()=>{live=false;pollSeqRef.current++;clearInterval(timer)};
 },[task.id,task.revision,task.status,working]);
 const stateCheck=state?checkProposalState(state,{task_id:task.id,revision:task.revision}):null;
 const view=stateCheck&&stateCheck.ok?state:null;
 const identity=stateCheck&&stateCheck.ok?stateCheck.identity:null;
 const adoptable=!!stateCheck&&stateCheck.ok&&stateCheck.adoptable;
 const historical=!!stateCheck&&stateCheck.ok&&stateCheck.historical;
 const selected=choice.selected,ack=choice.ack,editing=selected.length>0||ack;
 const action=async(kind:'generate'|'adopt')=>{
  const id=task.id,rev=task.revision,epoch=epochRef.current,guard={id,rev,epoch};
  if(kind==='adopt'&&!canSubmitAdopt({identity,selected:choice.selected,acknowledged:choice.ack,confirmed:choice.confirmed,adoptable})){
   setError('请重新选择并确认当前候选后再采纳。');clearChoice(guard);return;
  }
  const recordForAdopt=state?.record,submitted=recordForAdopt?{id:recordForAdopt.id,token:recordForAdopt.proposal_token}:null;
  seqRef.current++;pollSeqRef.current++;
  setWorking(kind);onActivity(kind==='generate'?'请求模型生成验收样例建议':'采纳验收样例建议');setError('');setNotice('');
  try{
   const body=kind==='generate'?{revision:rev}:{revision:rev,proposal_id:submitted?.id,proposal_token:submitted?.token,item_ids:[...choice.selected],acknowledge_review:choice.ack};
   const t=await request<unknown>(`/tasks/${id}/case-proposal/${kind}`,body);
   if(!proposalReceiptMatches(kind,t,{task_id:id,revision:rev})){
    if(isCurrent(id,rev,epoch)){
     setState(null);clearChoice(guard);
     setError('保存回执与当前任务或修订不一致，请刷新核对。');
     setNotice('已隐藏旧候选，请手动刷新核对。');
     const seq=++seqRef.current;
     try{const v=await request<State>(`/tasks/${id}/case-proposal`);if(seq===seqRef.current)applyState(v,id,rev,epoch,false)}catch{
      if(seq===seqRef.current&&isCurrent(id,rev,epoch)){
       setState(null);clearChoice(guard);
       setError('保存回执异常，且刷新失败，请手动刷新核对。');
       setNotice('已隐藏旧候选并清除选择与确认，请手动刷新核对。');
      }
     }
    }
    return;
   }
   const receipt=t as {id:string;revision:number};
   if(kind==='adopt'){
    if(!isCurrent(id,rev,epoch))return;
    clearChoice(guard);
    setState(prev=>prev&&prev.task_id===id&&prev.revision===rev&&prev.record&&submitted&&prev.record.id===submitted.id&&prev.record.proposal_token===submitted.token?{...prev,can_adopt:false,record:{...prev.record,status:'adopted',applied_revision:receipt.revision}}:prev);
    onUpdated(receipt);
   }else{
    if(!isCurrent(id,rev,epoch))return;
    clearChoice(guard);onUpdated(receipt);
    const seq=++seqRef.current;
    try{
     const v=await request<State>(`/tasks/${id}/case-proposal`);
     if(seq===seqRef.current)applyState(v,id,rev,epoch);
    }catch{
     if(seq===seqRef.current&&isCurrent(id,rev,epoch)){
      setState(prev=>prev&&prev.task_id===id&&prev.revision===rev?{...prev,record:null,can_adopt:false}:prev);
      setError('已生成，但刷新失败，请手动刷新核对。');
      setNotice('已隐藏旧候选，请手动刷新核对。');
     }
    }
   }
  }catch(e){
   if(!isCurrent(id,rev,epoch))return;
   setError(errorText(e));
   setState(null);clearChoice(guard);
   setNotice('提交结果需刷新核对，已隐藏旧候选并清除选择与确认。');
   const seq=++seqRef.current;
   try{
    const loaded=await request<State>(`/tasks/${id}/case-proposal`);
    if(seq===seqRef.current)applyState(loaded,id,rev,epoch,false);
   }catch{
    if(seq===seqRef.current&&isCurrent(id,rev,epoch)){
     setState(null);clearChoice(guard);
     setError('提交结果未确认，且刷新失败，请手动刷新核对。');
     setNotice('已隐藏旧候选并清除选择与确认，请手动刷新核对。');
    }
    return;
   }
   if(kind==='generate'){
    try{
     const taskResult=await request<unknown>(`/tasks/${id}`);
     if(seq===seqRef.current&&isCurrent(id,rev,epoch)&&proposalReceiptMatches('generate',taskResult,{task_id:id,revision:rev}))onUpdated(taskResult);
    }catch{}
   }
  }finally{
   if(currentRef.current.id===id&&epochRef.current===epoch)setWorking('');
   if(currentRef.current.id===id)onActivity('');
  }
 };
 const disabled=blocked||!!working;
 const record=view?.record;
 return <section className="configuration-proposal case-proposal">
  <div className="paneltitle"><span><b>验收样例建议</b><small>按需求与流程建议 · 逐项选择 · 保留已有样例</small></span></div>
  {error&&<div className="alert error" role="alert">{error} <button className="secondary" onClick={()=>void refresh()}>刷新查看</button></div>}
  {notice&&<p className="callout amber" role="status">{notice}</p>}
  {view&&<>
   <p className="hint">{view.scope_note}</p>{view.generation_route&&<div className="callout">本次建议模型：{view.generation_route.role==='light'?'已确认轻量服务':'默认任务主模型'} · {view.generation_route.provider?`${view.generation_route.provider.name} / ${view.generation_route.provider.model}`:'未能确定'}。{view.generation_route.blocker||(view.generation_route.upgrade?.enabled?`已独立启用限定JSON格式失败升级：固定主模型 ${view.generation_route.upgrade.main_provider?.name||'未固定'} / ${view.generation_route.upgrade.main_provider?.model||'未知'}，本次共最多2次调用，共用轮次/累计费用与时间，未知或业务问题不升级。`:'可在任务上方“验收建议模型路由”核对，默认失败不会自动换模型。')}</div>}<p className="hint">请求建议会将已确认需求、当前配置／流程、最终保留 DSL 的实际条件／代码／提示词／循环状态声明及初始值／赋值绑定、模型／选库／连接摘要、已有样例及覆盖清单发送给已配置的搭建助手模型，并计入任务预算。不会读取凭据存储中的 Key 或密码加入提示词。不要在需求或样例里填写密钥。</p>
   <button className="primary" disabled={disabled||editing||!task.requirements_confirmed||task.plan_stale||!!view.blocker||!!view.generation_route?.blocker} onClick={()=>void action('generate')}>请求 Sierra 建议验收样例</button>
   {(!task.requirements_confirmed||task.plan_stale)&&<p className="hint">请先确认需求并复核保存流程，再生成样例建议。</p>}{view.blocker&&<p className="callout amber">{view.blocker}</p>}
   {view.contract?.source?.kind==='preserved_dsl'&&<details className="case-semantic-preview"><summary>本次最终保留 DSL 的验收字段摘要（请求建议时发送）</summary><p className="hint">包含当前条件、代码、提示词及模型／选库标识和连接、循环状态声明／初始值及赋值绑定；未知字段只列名称，不发送其值。摘要不能代替真实运行或全面业务理解；过大或未适配时不截断后继续。</p><pre>{JSON.stringify(view.contract.source.semantics,null,2)}</pre></details>}
   {record&&<>
    <p className="hint">本候选生成来源：{record.generation_origin?`${record.generation_origin.model} · ${record.generation_origin.routing?.final_role==='main_upgrade'?'单次升级主模型':record.generation_origin.routing?.selected_role==='light'?'轻量服务':'任务主模型'} · 策略版本 ${record.generation_origin.routing?.policy_revision??'未记录'}`:'历史来源未记录，不猜测模型'}。更改当前路由不会改写已有候选的来源。</p>
    <div className={`callout ${historical||view.stale||record.candidate.open_issues.length?'amber':''}`}>{record.status==='adopted'?'所选样例已追加保存；请在样例编辑器复核，并重新确认需求、流程和配置。':historical?'历史修订的建议仅只读显示，请按当前修订重新生成。':view.stale?'建议已过期，请按当前需求和流程重新生成。':record.candidate.open_issues.length?'仍有待决定的检查规则，暂不能采纳。':'样例建议已生成，现有样例尚未改变。'}<p>{record.candidate.notes}</p></div>
    <fieldset disabled={disabled||!adoptable}>
     {record.candidate.items.map(item=><article className="configuration-diff" key={item.id}>
      <label className="configuration-ack"><input type="checkbox" aria-label={`选择样例：${item.case.name}`} checked={selected.includes(item.id)} onChange={e=>{if(!adoptable||!identity)return;const next=e.target.checked?[...choice.selected,item.id]:choice.selected.filter(id=>id!==item.id);setChoice({identity,selected:next,ack:false,confirmed:''});setDirty(next.length>0);setNotice('')}}/><b>{item.case.name} · {category[item.category]}</b></label>
      <p>检查目的：{item.purpose}</p><p>来源：{fields[item.source.field]||item.source.field} · “{item.source.quote}”</p>{!!item.node_ids.length&&<p>关联节点：{item.node_ids.join('、')}（仅为建议关联，尚未证明触发）</p>}
      <div className="configuration-values"><div><small>首轮输入</small><pre>{JSON.stringify(item.case.input,null,2)}</pre></div><div><small>检查规则 · {item.case.expectation.mode==='manual'?'需要人工复核':'只检查所声明规则'}</small><pre>{JSON.stringify(item.case.expectation,null,2)}</pre></div></div>
      {!!item.case.followups?.length&&<details><summary>后续 {item.case.followups.length} 轮的输入与逐轮预期</summary><pre>{JSON.stringify(item.case.followups,null,2)}</pre></details>}
      <button className="secondary" disabled={editing} onClick={()=>onDiscuss(`请讨论验收样例“${item.case.name}”的输入与检查标准，说明正常、异常或多轮情况下怎样判断。我尚未采纳，不要把建议算作试跑通过。`)}>讨论检查标准</button>
     </article>)}
    </fieldset>
    {record.candidate.open_issues.map((issue,i)=><div className="configuration-issue" key={i}><b>{issue.question}</b><p>{issue.recommendation}</p><button className="secondary" disabled={disabled||editing} onClick={()=>onDiscuss(`请讨论验收缺口“${issue.question}”，推荐方案为“${issue.recommendation}”。明确可判断的预期与限制，未确认前不要省略需求。`)}>讨论验收缺口</button></div>)}
    {record.status==='proposed'&&!historical&&<fieldset disabled={disabled}>
     <p className="hint">已选择 {selected.length} / {record.candidate.items.length} 个候选。仅追加所选样例；未选择候选不代表取消对应业务需求。采纳后可在样例编辑器修改输入与预期。</p>
     <label className="configuration-ack"><input type="checkbox" checked={ack} disabled={!selected.length||!adoptable} onChange={e=>{if(e.target.checked){const token=confirmationToken(identity,choice.selected);if(!adoptable||!identity||!token){setChoice(EMPTY_CHOICE);setDirty(false);return}setChoice({identity,selected:choice.selected,ack:true,confirmed:token});setDirty(true)}else{setChoice(prev=>({...prev,ack:false,confirmed:''}));setDirty(choice.selected.length>0)}}}/>我已核对所选输入与检查标准；建议和节点关联不代表试跑通过或完整业务覆盖。</label>
     <div className="actions"><button className="primary" disabled={!adoptable||!canSubmitAdopt({identity,selected,acknowledged:ack,confirmed:choice.confirmed,adoptable})} onClick={()=>void action('adopt')}>追加所选验收样例</button><button className="secondary" disabled={!editing} onClick={()=>{setChoice(EMPTY_CHOICE);setDirty(false);setNotice('')}}>撤销样例选择</button></div>
    </fieldset>}
   </>}
   {!!view.history.length&&<details><summary>样例建议历史 · {view.history.length} 条</summary><pre>{JSON.stringify(view.history,null,2)}</pre></details>}
  </>}
 </section>;
}
