import {useOwnedActivity} from './useActivityOwnership';
import {useEffect,useRef,useState} from 'react';
import {acceptRoutingSnapshot,emptyRoutingForm,freshRoutingForm,mergeRoutingForm,validRoutingWriteReceipt,type RoutingForm,type RoutingSaveExpectation,type RoutingState} from './assistantRoutingReceipt';
type JsonResponse={ok:boolean;status:number;data:unknown;json:boolean};
async function sendJson(path:string,method:string,body:unknown,signal:AbortSignal):Promise<JsonResponse>{
 const r=await fetch(`/api${path}`,{method,headers:body!==undefined?{'Content-Type':'application/json'}:undefined,body:body!==undefined?JSON.stringify(body):undefined,cache:'no-store',signal});
 let data:unknown=null,json=false;
 try{data=await r.json();json=true}catch{}
 return {ok:r.ok,status:r.status,data,json};
}
export default function AssistantRoutingPanel({taskId,revision,providerRefreshKey,blocked,onDirty,onActivity:reportActivity,onSaved,onRefreshed}:{taskId:string;revision:number;providerRefreshKey:string;blocked:boolean;onDirty:(v:boolean)=>void;onActivity:(v:string)=>void;onSaved:()=>void;onRefreshed:()=>void}){
 const onActivity=useOwnedActivity(reportActivity,`${taskId}:${revision}`);
 const [state,setStateObj]=useState<RoutingState|null>(null),stateRef=useRef<RoutingState|null>(null);
 const setState=(next:RoutingState|null)=>{stateRef.current=next;setStateObj(next)};
 const [form,setFormState]=useState<RoutingForm>(emptyRoutingForm),formRef=useRef<RoutingForm>(emptyRoutingForm);
 const setForm=(next:RoutingForm)=>{formRef.current=next;setFormState(next)};
 const [loading,setLoading]=useState(false),[working,setWorking]=useState(false),[error,setError]=useState('');
 const inputRef=useRef({taskId,revision,providerRefreshKey});inputRef.current={taskId,revision,providerRefreshKey};
 const scopeRef=useRef(''),genRef=useRef(0),seqRef=useRef(0),prevPolicyRef=useRef<number|null>(null),activeReadRef=useRef<AbortController|null>(null),readInFlightRef=useRef<number|null>(null),writeTokenRef=useRef(0),writingRef=useRef(false),pendingRefreshRef=useRef(false),writeLockedRef=useRef(false);
 const {enabled,selected,note,ack,upgradeEnabled,upgradeAck,dirty}=form,choice=state?.eligible.find(p=>p.id===selected);
 const edit=(patch:Partial<RoutingForm>)=>{setForm({...formRef.current,...patch,dirty:true,ack:false,upgradeAck:false});onDirty(true)};
 const acknowledge=(patch:Partial<RoutingForm>)=>{setForm({...formRef.current,...patch,dirty:true});onDirty(true)};
 const lockWrite=(message:string)=>{writeLockedRef.current=true;setState(null);setForm({...formRef.current,ack:false,upgradeAck:false});setError(message)};
 const fetchState=async():Promise<{kind:'ok';state:RoutingState}|{kind:'stale'}|{kind:'http';status:number}|{kind:'invalid'}|{kind:'error'}>=>{
  const gen=genRef.current,seq=++seqRef.current,source={...inputRef.current};
  activeReadRef.current?.abort();
  const controller=new AbortController();activeReadRef.current=controller;readInFlightRef.current=seq;setLoading(true);
  const timer=setTimeout(()=>controller.abort(),15000);
  try{
   const response=await sendJson(`/tasks/${source.taskId}/assistant-routing`,'GET',undefined,controller.signal);
   if(seq!==seqRef.current||gen!==genRef.current)return {kind:'stale'};
   const current=inputRef.current;
   if(current.taskId!==source.taskId||current.revision!==source.revision||current.providerRefreshKey!==source.providerRefreshKey)return {kind:'stale'};
   if(!response.ok)return {kind:'http',status:response.status};
   if(!response.json||!acceptRoutingSnapshot(response.data,source.taskId,source.revision,prevPolicyRef.current))return {kind:'invalid'};
   return {kind:'ok',state:response.data as RoutingState};
  }catch{
   if(seq!==seqRef.current||gen!==genRef.current)return {kind:'stale'};
   const current=inputRef.current;
   if(current.taskId!==source.taskId||current.revision!==source.revision||current.providerRefreshKey!==source.providerRefreshKey)return {kind:'stale'};
   return {kind:'error'};
  }finally{
   clearTimeout(timer);
   if(seq===readInFlightRef.current){readInFlightRef.current=null;if(gen===genRef.current){activeReadRef.current=null;setLoading(false)}}
  }
 };
 const applySnapshot=(next:RoutingState,mode:'auto'|'explicit')=>{
  const merged=mergeRoutingForm(formRef.current,prevPolicyRef.current,next,true);
  setState(next);prevPolicyRef.current=next.policy_revision;setForm(merged.form);onDirty(merged.form.dirty);
  if(mode==='explicit')writeLockedRef.current=false;
  setError(merged.needsRecheck?'服务或任务信息已刷新，请重新核对当前型号、单价、数据范围及升级策略；草稿已保留，原确认已失效。':'');
  if(mode==='explicit')onRefreshed();
 };
 const runRead=async(mode:'auto'|'explicit')=>{
  if(writingRef.current)return;
  if(writeLockedRef.current&&mode!=='explicit')return;
  const result=await fetchState();
  if(result.kind==='stale')return;
  if(result.kind!=='ok'){
   const message=result.kind==='http'&&result.status===409?'任务修订已变化，路由读取被拒绝；未显示旧路由，未提交草稿，请只读刷新核对。'
    :result.kind==='http'&&result.status===404?'当前任务或路由接口不存在，未显示旧路由；请核对本机服务版本后只读刷新。'
    :result.kind==='invalid'?'路由读取结果的任务、修订、策略或范围未通过核对，已拒绝显示；草稿未提交，请只读刷新。'
    :'路由读取失败，未显示旧路由；草稿未提交，请只读刷新。';
   lockWrite(message);
   return;
  }
  applySnapshot(result.state,mode);
 };
 useEffect(()=>{
  const scope=`${taskId}:${revision}`;
  if(scopeRef.current!==scope){
   scopeRef.current=scope;genRef.current++;writeTokenRef.current++;writingRef.current=false;pendingRefreshRef.current=false;writeLockedRef.current=false;
   activeReadRef.current?.abort();activeReadRef.current=null;readInFlightRef.current=null;seqRef.current++;prevPolicyRef.current=null;
   setState(null);setForm(emptyRoutingForm);setWorking(false);setLoading(false);setError('');onDirty(false);
  }
  if(writingRef.current){pendingRefreshRef.current=true;return}
  void runRead('auto');
 },[taskId,revision,providerRefreshKey,onDirty]);
 useEffect(()=>()=>{genRef.current++;writeTokenRef.current++;writingRef.current=false;activeReadRef.current?.abort();activeReadRef.current=null;readInFlightRef.current=null},[]);
 const discardDraft=()=>{const current=stateRef.current;if(current){setForm(freshRoutingForm(current));onDirty(false);setError('')}else{setForm(emptyRoutingForm);onDirty(false)}};
 const disabled=blocked||working||loading;
 const save=async()=>{
  const current=stateRef.current,f=formRef.current;
  if(!current||current.id!==taskId||current.task_revision!==revision){setError('路由状态尚未通过核对，不能提交；请先只读刷新。');return}
  if(writingRef.current||writeLockedRef.current||readInFlightRef.current!==null||!f.dirty||!f.ack||!f.note.trim())return;
  const selectedProvider=f.enabled?current.eligible.find(p=>p.id===f.selected):undefined;
  if(f.enabled&&(!selectedProvider?.has_api_key||!selectedProvider.provider_token))return;
  const upgradeOn=f.upgradeEnabled&&f.enabled,main=upgradeOn?current.upgrade.main_provider:null,upgradeScope=upgradeOn?current.upgrade.scope_version:null;
  if(upgradeOn&&(!f.upgradeAck||!current.upgrade.ready||!main?.provider_token||!main.id||upgradeScope===null))return;
  const lightId=f.enabled?f.selected:null,lightToken=f.enabled?selectedProvider?.provider_token??null:null,mainId=upgradeOn?main?.id??null:null,mainToken=upgradeOn?main?.provider_token??null:null;
  if(f.enabled&&(!lightId||!lightToken))return;
  const body={revision,policy_revision:current.policy_revision,scope_version:current.required_scope_version,enabled:f.enabled,light_provider_id:lightId,provider_token:lightToken,acknowledge_scope:f.ack,note:f.note,upgrade_enabled:upgradeOn,upgrade_main_provider_id:mainId,upgrade_main_provider_token:mainToken,acknowledge_upgrade_scope:f.upgradeAck,upgrade_scope_version:upgradeScope};
  const expectation:RoutingSaveExpectation={taskId,taskRevision:revision,previousPolicyRevision:current.policy_revision,previousEnabled:current.enabled,previousLightProviderId:current.light_provider_id,previousProviderToken:current.provider_token,previousScopeVersion:current.scope_version,scopeVersion:current.required_scope_version,enabled:f.enabled,lightProviderId:lightId,providerToken:lightToken,selectedProvider:f.enabled?selectedProvider??null:null,upgradeEnabled:upgradeOn,upgradeMainProviderId:mainId,upgradeMainProviderToken:mainToken,upgradeScopeVersion:upgradeScope,upgradeMainProvider:upgradeOn?main:null,previousHistoryLength:current.history.length,note:f.note};
  const source={...inputRef.current},token=++writeTokenRef.current,gen=genRef.current;
  writingRef.current=true;seqRef.current++;activeReadRef.current?.abort();activeReadRef.current=null;readInFlightRef.current=null;setLoading(false);
  setWorking(true);setError('');onActivity('保存轻量建议模型路由');
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
  try{
   let response:JsonResponse|null=null;
   try{response=await sendJson(`/tasks/${taskId}/assistant-routing`,'PATCH',body,controller.signal)}
   catch{clearTimeout(timer);if(token===writeTokenRef.current&&gen===genRef.current)lockWrite('提交结果未知（网络异常或超时），未自动保存确认；未自动重试，请只读刷新核对当前状态。');return}
   clearTimeout(timer);
   if(!response||token!==writeTokenRef.current||gen!==genRef.current)return;
   const latest=inputRef.current;
   if(source.taskId!==latest.taskId||source.revision!==latest.revision||source.providerRefreshKey!==latest.providerRefreshKey){lockWrite('保存期间任务、修订或模型服务信息已变化，不能确认是否保存；未自动重试，请只读刷新核对当前状态。');return}
   if(!response.ok){
    if(response.status===409)lockWrite('路由版本或任务状态已变化，提交被拒绝且未生效；未自动重试，请只读刷新核对后再操作。');
    else if(response.status===422)lockWrite('提交未通过后台核对，未自动保存确认；未自动重试，请只读刷新核对后再操作。');
    else lockWrite('提交结果未知或服务异常，未自动保存确认；未自动重试，请只读刷新核对当前状态。');
    return;
   }
   if(!response.json||!validRoutingWriteReceipt(response.data,expectation)){lockWrite('提交回执未通过任务、修订、策略、服务身份/型号/价格或历史核对，不能确认已保存；未自动重试，请只读刷新核对当前状态。');return}
   const next=response.data as RoutingState;
   setState(next);prevPolicyRef.current=next.policy_revision;setForm(freshRoutingForm(next));onDirty(false);setError('');onSaved();
  }finally{
   clearTimeout(timer);
   if(token===writeTokenRef.current&&gen===genRef.current){writingRef.current=false;setWorking(false);onActivity('');if(pendingRefreshRef.current){pendingRefreshRef.current=false;if(!writeLockedRef.current)void runRead('auto')}}
  }
 };
 return <details className="task-budget assistant-routing"><summary>验收建议模型路由 · {state?(state.enabled?state.selected_provider?`${state.selected_provider.name} / ${state.selected_provider.model}`:'所选服务不可用':'默认任务主模型'):'路由状态未核对'}</summary>
  {error&&<div className="alert error" role="alert">{error}</div>}
  <div className="actions"><button type="button" className="secondary" disabled={loading||working} onClick={()=>void runRead('explicit')}>刷新路由状态</button>{!state&&dirty&&<button type="button" className="secondary" disabled={working} onClick={discardDraft}>撤销路由草稿</button>}{loading&&<span className="hint" role="status">正在读取路由状态…</span>}</div>
  {state&&<><p className="hint">{state.scope_note}</p>{state.blocker&&<div className="callout amber">{state.blocker}</div>}
   <fieldset disabled={disabled}><label className="budget-check"><input aria-label="启用轻量验收建议模型" type="checkbox" checked={enabled} onChange={e=>edit(e.target.checked?{enabled:true}:{enabled:false,upgradeEnabled:false})}/>仅将验收样例建议交给指定轻量服务</label>
    {enabled&&<><label className="field"><span>已有轻量服务（先在模型接入中将用途设为轻量）</span><select aria-label="验收建议轻量服务" value={selected} onChange={e=>edit({selected:e.target.value})}><option value="">主动选择服务</option>{state.eligible.map(p=><option key={p.id} value={p.id} disabled={!p.has_api_key}>{p.name} · {p.model}{!p.has_api_key?' · 未配置 Key':''}</option>)}</select></label>{choice&&<p className="hint">本次型号：{choice.model} · {choice.base_url||'地址未记录'} · {choice.protocol||'协议未记录'}。参考单价：{choice.pricing?`输入 $${choice.pricing.input_per_million_usd} / 输出 $${choice.pricing.output_per_million_usd} 每百万 tokens`:'未知，不代表免费'}。仅为配置中的参考价；请核对供应商账单。角色“轻量”不保证更便宜或生成质量，仍需人工复核。</p>}{!state.eligible.length&&<p className="callout amber">尚无轻量服务，请先在“模型接入”添加或修改用途。本面板不会复制主模型密钥。</p>}</>}
    {enabled&&<section className="lightweight-upgrade-policy callout" style={{display:'block'}}><label className="budget-check"><input type="checkbox" aria-label="启用轻量JSON格式失败后单次升级" checked={upgradeEnabled} onChange={e=>edit({upgradeEnabled:e.target.checked})}/>明确允许轻量JSON格式失败后单次升级</label><p className="hint">默认关闭；原失败包不会重放。</p>{upgradeEnabled&&<><p className="hint">{state.upgrade.scope_note}</p><p>固定任务主模型：{state.upgrade.main_provider?`${state.upgrade.main_provider.name} / ${state.upgrade.main_provider.model}`:'不可用'}。地址 {state.upgrade.main_provider?.base_url||'未记录'} · 协议 {state.upgrade.main_provider?.protocol||'未记录'} · 配置 v{state.upgrade.main_provider?.configuration_revision??'未记录'}。轻量与主模型各最多6000输出tokens、共最多2次HTTP；原始上下文分别发送，不附加无效回答。</p>{state.upgrade.main_provider?.pricing&&<p className="hint">主模型参考单价：输入${state.upgrade.main_provider.pricing.input_per_million_usd}／输出${state.upgrade.main_provider.pricing.output_per_million_usd} 每百万tokens。</p>}<p className="hint">共用本轮估算上限 {state.upgrade.round_limits.max_cost_usd} USD／{state.upgrade.round_limits.max_minutes}分钟和任务累计账本，不清未知费用；不是每阶段各拿一份。全局自动修复上限为0时不派发此策略。</p>{!state.upgrade.ready&&<p className="callout amber">{state.upgrade.blocker}</p>}<label className="budget-check"><input type="checkbox" aria-label="独立确认两阶段升级范围及费用" checked={upgradeAck} onChange={e=>acknowledge({upgradeAck:e.target.checked})}/>我明确接受固定主模型、原上下文的第二次发送及最多两次调用／共享费用与时间范围；保存策略不执行模型</label></>}</section>}
    <label className="field"><span>变更原因</span><input aria-label="模型路由变更原因" maxLength={2000} value={note} onChange={e=>edit({note:e.target.value})}/></label>
    <label className="budget-check"><input aria-label="确认路由范围及费用" type="checkbox" checked={ack} onChange={e=>acknowledge({ack:e.target.checked})}/>我明确接受上述数据范围、用途及费用；默认失败不换模型，仅独立启用的限定升级按其范围处理，保存后仍须主动请求建议</label>
    <div className="actions"><button className="primary" disabled={!dirty||!ack||!note.trim()||enabled&&!choice?.has_api_key||upgradeEnabled&&(!enabled||!upgradeAck||!state.upgrade.ready||!state.upgrade.main_provider)} onClick={()=>void save()}>保存验收建议路由</button><button className="secondary" disabled={!dirty} onClick={discardDraft}>撤销路由草稿</button></div>
   </fieldset><details><summary>路由确认历史 · {state.history.length} 条</summary><pre>{JSON.stringify(state.history,null,2)}</pre></details>
  </>}
 </details>;
}
