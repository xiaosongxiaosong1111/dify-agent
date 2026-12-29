import {useOwnedActivity} from './useActivityOwnership';
import {useEffect,useRef,useState,lazy,Suspense} from 'react';
import {usdText as amount} from './MoneyText';
import CaseRouteComparisonPanel from './CaseRouteComparisonPanel';
import {acceptBudgetSnapshot,budgetSnapshotChanged,mergeBudgetForm,mergeManualDrafts,validBudgetWriteReceipt,type Budget,type BudgetForm,type BudgetWriteExpectation,type ManualBillDraft} from './taskBudgetReceipt';
const AssistantUsageGroups=lazy(()=>import('./AssistantUsageGroups'));
async function readJson(url:string,method:string,body:unknown,signal:AbortSignal):Promise<{ok:boolean;status:number;data:unknown;json:boolean}>{
 const r=await fetch(url,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined,cache:'no-store',signal});
 let data:unknown=null,json=false;
 try{data=await r.json();json=true}catch{}
 return {ok:r.ok,status:r.status,data,json};
}
const kind:Record<string,string>={interview:'需求访谈',plan:'流程建议',coverage:'覆盖检查',conflicts:'冲突检查',configuration:'配置建议',cases:'验收样例建议',repair:'代码修复候选'};
const freshForm=(value:Budget):BudgetForm=>({limit:value.limit_usd??'5',enable:value.limit_usd!==null,note:'',ack:false,historyAck:false,dirty:false});
const emptyForm:BudgetForm={limit:'5',enable:true,note:'',ack:false,historyAck:false,dirty:false};
export default function TaskBudgetPanel({taskId,revision,blocked,refreshKey,onDirty,onActivity:reportActivity}:{taskId:string;revision:number;blocked:boolean;refreshKey:string;onDirty:(dirty:boolean)=>void;onActivity:(label:string)=>void}){
 const onActivity=useOwnedActivity(reportActivity,`${taskId}:${revision}`);
 const [form,setFormState]=useState<BudgetForm>(emptyForm),formRef=useRef<BudgetForm>(emptyForm);
 const setForm=(next:BudgetForm)=>{formRef.current=next;setFormState(next)};
 const updateForm=(patch:Partial<BudgetForm>)=>setForm({...formRef.current,...patch});
 const setLimit=(value:string)=>updateForm({limit:value}),setEnable=(value:boolean)=>updateForm({enable:value}),setNote=(value:string)=>updateForm({note:value}),setAck=(value:boolean)=>updateForm({ack:value}),setHistoryAck=(value:boolean)=>updateForm({historyAck:value});
 const edit=()=>{updateForm({dirty:true,ack:false});onDirty(true)};
 const [budget,setBudgetState]=useState<Budget|null>(null),budgetRef=useRef<Budget|null>(null);
 const setBudget=(value:Budget|null)=>{budgetRef.current=value;setBudgetState(value)};
 const [manual,setManualState]=useState<Record<string,ManualBillDraft>>({}),manualRef=useRef<Record<string,ManualBillDraft>>({});
 const setManual=(next:Record<string,ManualBillDraft>)=>{manualRef.current=next;setManualState(next)};
 const updateManualEntry=(id:string,patch:(draft:ManualBillDraft)=>ManualBillDraft)=>setManual({...manualRef.current,[id]:patch(manualRef.current[id]??{cost:'',note:'',ack:false})});
 const [working,setWorking]=useState(false),[loading,setLoading]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[writeLocked,setWriteLockedState]=useState(false),writeLockedRef=useRef(false);
 const setWriteLocked=(value:boolean)=>{writeLockedRef.current=value;setWriteLockedState(value)};
 const genRef=useRef(0),scopeRef=useRef(''),seqRef=useRef(0),prevPolicyRef=useRef<number|null>(null),activeControllerRef=useRef<AbortController|null>(null),readInFlightRef=useRef<number|null>(null),writeTokenRef=useRef(0),writingRef=useRef(false),pendingRefreshRef=useRef(false);
 const fetchBudget=async(check?:(value:Budget)=>boolean):Promise<{kind:'ok';budget:Budget}|{kind:'stale'}|{kind:'http';status:number}|{kind:'invalid'}|{kind:'error'}>=>{
  const gen=genRef.current,seq=++seqRef.current;
  activeControllerRef.current?.abort();
  const controller=new AbortController();activeControllerRef.current=controller;readInFlightRef.current=seq;setLoading(true);
  const timer=setTimeout(()=>controller.abort(),15000);
  try{
   const response=await readJson(`/api/tasks/${taskId}/budget`,'GET',undefined,controller.signal);
   if(seq!==seqRef.current||gen!==genRef.current)return {kind:'stale'};
   if(!response.ok)return {kind:'http',status:response.status};
   if(!response.json||!acceptBudgetSnapshot(response.data,taskId,revision,prevPolicyRef.current))return {kind:'invalid'};
   const value=response.data as Budget;
   if(check&&!check(value))return {kind:'invalid'};
   return {kind:'ok',budget:value};
  }catch{
   if(seq!==seqRef.current||gen!==genRef.current)return {kind:'stale'};
   return {kind:'error'};
  }finally{
   clearTimeout(timer);
   if(seq===readInFlightRef.current){readInFlightRef.current=null;if(gen===genRef.current){activeControllerRef.current=null;setLoading(false)}}
  }
 };
 const applySnapshot=(next:Budget,options?:{unlock?:boolean;mode?:'refresh'|'poll'|'explicit'})=>{
  const manualNow=manualRef.current,hasManual=Object.keys(manualNow).length>0;
  const policyChanged=prevPolicyRef.current!==null&&prevPolicyRef.current!==next.policy_revision;
  const changed=budgetSnapshotChanged(budgetRef.current,next);
  const revoke=!!options?.unlock||changed;
  if(options?.mode==='poll'&&!revoke){
   setBudget(next);prevPolicyRef.current=next.policy_revision;
   setError('');
   return;
  }
  const merged=mergeBudgetForm(formRef.current,prevPolicyRef.current,next,hasManual,revoke);
  const nextManual=mergeManualDrafts(manualNow,next,revoke&&hasManual);
  setBudget(next);prevPolicyRef.current=next.policy_revision;setForm(merged.form);setManual(nextManual);
  const draftsKept=merged.form.dirty||Object.keys(nextManual).length>0;
  onDirty(draftsKept);
  setError('');
  if(options?.unlock)setWriteLocked(false);
  if(policyChanged&&draftsKept)setNotice('预算策略版本已变化，草稿保留但原确认已失效；请重新核对后再保存或登记。');
  else if(options?.unlock&&draftsKept)setNotice('已重新读取预算；未保存草稿保留，原确认已失效，请重新核对后再提交。');
  else if(changed&&draftsKept)setNotice('预算余额或账本已变化，草稿保留但原确认已失效；请重新核对后再提交或登记。');
  else setNotice('');
 };
 const runRead=async(mode:'refresh'|'poll'|'explicit')=>{
  if(writeLockedRef.current&&mode!=='explicit')return;
  if(mode==='poll'&&(readInFlightRef.current!==null||writingRef.current))return;
  if(mode==='explicit'&&writingRef.current)return;
  const result=await fetchBudget();
  if(result.kind==='stale')return;
  if(result.kind!=='ok'){
   setBudget(null);
   setForm({...formRef.current,ack:false,historyAck:false});
   const resetAcks:Record<string,ManualBillDraft>={};
   for(const [id,draft] of Object.entries(manualRef.current))resetAcks[id]={...draft,ack:false};
   setManual(resetAcks);
   if(result.kind==='http'&&result.status===409)setError('任务修订已变化，预算读取被拒绝；未显示旧金额，请刷新任务后重试。');
   else if(result.kind==='http'&&result.status===404)setError('当前任务或预算接口不存在，未显示旧金额；请核对本机服务版本后只读刷新。');
   else if(result.kind==='invalid')setError('预算读取结果的身份、修订或结构未通过核对，已拒绝显示；请只读刷新。');
   else setError('预算读取失败，未显示旧金额；请只读刷新。');
   setNotice('');
   return;
  }
  applySnapshot(result.budget,{unlock:mode==='explicit',mode});
 };
 useEffect(()=>{
  const scope=`${taskId}:${revision}`;
  if(scopeRef.current!==scope){
   scopeRef.current=scope;genRef.current++;writeTokenRef.current++;writingRef.current=false;pendingRefreshRef.current=false;
   activeControllerRef.current?.abort();activeControllerRef.current=null;readInFlightRef.current=null;seqRef.current++;prevPolicyRef.current=null;
   setBudget(null);setForm(emptyForm);setManual({});setWorking(false);setLoading(false);setWriteLocked(false);setError('');setNotice('');onDirty(false);
  }
  if(writingRef.current){pendingRefreshRef.current=true;return}
  void runRead('refresh');
 },[taskId,revision,refreshKey,onDirty]);
 useEffect(()=>()=>{genRef.current++;writeTokenRef.current++;writingRef.current=false;activeControllerRef.current?.abort();activeControllerRef.current=null;readInFlightRef.current=null},[]);
 const applyPolicySaved=(next:Budget)=>{
  const nextManual=mergeManualDrafts(manualRef.current,next,true);
  setBudget(next);prevPolicyRef.current=next.policy_revision;setForm(freshForm(next));setManual(nextManual);
  const remaining=Object.keys(nextManual).length>0;
  onDirty(remaining);setError('');
  setNotice(remaining?'累计预算已保存并重新读取；其余未登记草稿保留，预算策略版本已更新，请重新核对后再提交。':'累计预算已保存，账本和策略版本已重新读取核对。');
 };
 const applyReconcileSaved=(next:Budget,entryId:string)=>{
  const manualNow={...manualRef.current};delete manualNow[entryId];
  const nextManual=mergeManualDrafts(manualNow,next,true),merged=mergeBudgetForm(formRef.current,prevPolicyRef.current,next,Object.keys(manualNow).length>0);
  setBudget(next);prevPolicyRef.current=next.policy_revision;setForm(merged.form);setManual(nextManual);
  onDirty(merged.form.dirty||Object.keys(nextManual).length>0);setError('');
  setNotice(Object.keys(nextManual).length>0?'当前账单已登记并重新读取；其余账单草稿保留，预算策略版本已更新，请重新核对确认后再提交。':'当前账单已登记，账本和策略版本已重新读取核对。');
 };
 const lockWrite=(message:string)=>{
  setWriteLocked(true);setBudget(null);
  setForm({...formRef.current,ack:false,historyAck:false});
  const reset:Record<string,ManualBillDraft>={};
  for(const [id,draft] of Object.entries(manualRef.current))reset[id]={...draft,ack:false};
  setManual(reset);setError(message);setNotice('');
 };
 const performWrite=async(kindAction:'policy'|'reconcile',body:unknown,expectation:BudgetWriteExpectation,entryId?:string)=>{
  if(writingRef.current||writeLockedRef.current)return;
  const token=++writeTokenRef.current,gen=genRef.current;
  writingRef.current=true;seqRef.current++;activeControllerRef.current?.abort();activeControllerRef.current=null;readInFlightRef.current=null;setLoading(false);
  setWorking(true);setError('');setNotice('');onActivity('保存任务预算');
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
  try{
   let response:{ok:boolean;status:number;data:unknown;json:boolean}|null=null;
   try{response=await readJson(`/api/tasks/${taskId}/budget${kindAction==='reconcile'?`/entries/${entryId}/reconcile`:''}`,kindAction==='reconcile'?'POST':'PATCH',body,controller.signal)}
   catch{
    if(token===writeTokenRef.current&&gen===genRef.current)lockWrite('提交结果未知（网络异常或超时），未自动重试；请只读刷新核对当前状态后再操作。');
    return;
   }
   clearTimeout(timer);
   if(!response||token!==writeTokenRef.current||gen!==genRef.current)return;
   if(!response.ok){
    if(response.status===409)lockWrite('预算版本或任务状态已变化，提交被拒绝且未生效；请先只读刷新核对后再操作。');
    else if(response.status===422)setError('提交未通过后台核对，未自动重试；请检查金额、原因与确认项后再提交。');
    else lockWrite('提交结果未知或服务异常，未自动重试；请只读刷新核对当前状态后再操作。');
    return;
   }
   if(!response.json||!validBudgetWriteReceipt(response.data,expectation)){lockWrite('提交回执未通过核对，不能确认是否生效；未自动重试，请只读刷新核对当前状态。');return}
   const refreshed=await fetchBudget(value=>validBudgetWriteReceipt(value,expectation));
   if(token!==writeTokenRef.current||gen!==genRef.current)return;
   if(refreshed.kind!=='ok'){lockWrite('提交后刷新预算失败或结果不一致，不能确认当前状态；未自动重试，请只读刷新核对。');return}
   if(kindAction==='policy')applyPolicySaved(refreshed.budget);else applyReconcileSaved(refreshed.budget,entryId!);
  }finally{
   clearTimeout(timer);
   if(token===writeTokenRef.current&&gen===genRef.current){
    writingRef.current=false;setWorking(false);onActivity('');
    if(pendingRefreshRef.current){pendingRefreshRef.current=false;if(!writeLockedRef.current)void runRead('refresh')}
   }
  }
 };
 const savePolicy=()=>{
  if(writingRef.current||writeLockedRef.current)return;
  const current=budgetRef.current,formNow=formRef.current;
  if(!current||current.id!==taskId||current.task_revision!==revision){setError('预算尚未通过核对，不能提交；请先只读刷新。');return}
  if(Object.keys(manualRef.current).length>0||!formNow.dirty||!formNow.ack||!formNow.note.trim()||(current.excluded_history_present&&!formNow.historyAck))return;
  const nextLimit=formNow.enable?formNow.limit:null;
  const body={revision,policy_revision:current.policy_revision,limit_usd:nextLimit,acknowledge_change:formNow.ack,acknowledge_excluded_history:formNow.historyAck,note:formNow.note};
  const expectation:BudgetWriteExpectation={kind:'policy',taskId,taskRevision:revision,policyRevision:current.policy_revision,previousLimitUsd:current.limit_usd,nextLimitUsd:nextLimit,note:formNow.note,previousHistoryLength:current.policy_history.length};
  void performWrite('policy',body,expectation);
 };
 const reconcile=(entryId:string)=>{
  if(writingRef.current||writeLockedRef.current)return;
  const current=budgetRef.current,draft=manualRef.current[entryId];
  if(!current||current.id!==taskId||current.task_revision!==revision){setError('预算尚未通过核对，不能提交；请先只读刷新。');return}
  if(formRef.current.dirty||!draft||!draft.ack||!draft.cost.trim()||!draft.note.trim())return;
  const entry=current.entries.find(e=>e.id===entryId&&e.status==='unknown');
  if(!entry){setError('该费用未知条目已变化，未提交；请先只读刷新核对。');return}
  const body={revision,policy_revision:current.policy_revision,actual_cost_usd:draft.cost,acknowledge_actual_bill:draft.ack,note:draft.note};
  const expectation:BudgetWriteExpectation={kind:'reconcile',taskId,taskRevision:revision,policyRevision:current.policy_revision,entryId,actualCostUsd:draft.cost,note:draft.note,previousReservedUsd:entry.reserved_usd,previousHistoryLength:current.policy_history.length};
  void performWrite('reconcile',body,expectation,entryId);
 };
 useEffect(()=>{
  if(!budget||(!budget.pending_count&&!blocked))return;
  const timer=setInterval(()=>{
   if(writingRef.current||readInFlightRef.current!==null||writeLockedRef.current)return;
   const current=budgetRef.current;
   if(!current||current.id!==taskId||current.task_revision!==revision)return;
   void runRead('poll');
  },1500);
  return()=>clearInterval(timer);
 },[taskId,revision,budget,blocked]);
 const discardBill=(id:string)=>{const next={...manualRef.current};delete next[id];setManual(next);onDirty(formRef.current.dirty||Object.keys(next).length>0)};
 const discardBudgetDraft=()=>{const current=budgetRef.current;if(!current)return;setForm(freshForm(current));onDirty(Object.keys(manualRef.current).length>0)};
 const discardAllDrafts=()=>{setForm(emptyForm);setManual({});onDirty(false);setNotice('已丢弃本机预算和账单草稿；写锁与后台状态未改变，请只读刷新核对。')};
 const {limit,enable,note,ack,historyAck,dirty}=form;
 const disabled=blocked||working||loading||writeLocked||!!budget?.pending_count;
 const summaryBudget=budget?(budget.limit_usd!==null&&budget.limit_usd!==undefined?` · ${amount(budget.remaining_estimated_usd)} 可预留`:' · 未设置累计上限'):' · 累计上限未核实';
 return <details className="task-budget"><summary>助手模型累计预算{summaryBudget}{budget?.unknown_count?` · ${budget.unknown_count} 项费用未知`:''}</summary>
  {error&&<div className="alert error" role="alert">{error}</div>}
  {notice&&<div className="callout" role="status">{notice}</div>}
  <div className="actions"><button type="button" className="secondary" disabled={loading||working} onClick={()=>void runRead('explicit')}>只读刷新预算</button>{!budget&&(dirty||Object.keys(manual).length>0)&&<button type="button" className="secondary" disabled={working} onClick={discardAllDrafts}>撤销预算和账单草稿</button>}{loading&&<span className="hint" role="status">正在读取预算…</span>}</div>
  {budget&&<><div className="callout">已估算／登记 {amount(budget.known_estimated_usd)} · 预留 {amount(budget.held_estimated_usd)} · 未知 {budget.unknown_count} 项 · 正在结算 {budget.pending_count} 项。未知费用不代表免费。</div>{budget.blocker&&<div className="callout amber">{budget.blocker}</div>}
   <p className="hint">从 {budget.created_at?new Date(budget.created_at).toLocaleString('zh-CN'):'首次登记时'} 起记账，跨修订／恢复／重启累计。{budget.scope_note||'账本只覆盖 Sierra 任务模型调用；Dify 应用、建库、模型连接测试及起始点前的历史未计入。'}估算不是实际账单保证；每轮规划和此账本是同一费用的两种视图，不要相加。</p>
   <Suspense fallback={<p className="hint">正在加载历史汇总入口…</p>}><AssistantUsageGroups taskId={taskId} revision={revision} stamp={JSON.stringify([refreshKey,budget.policy_revision,budget.entries.length,budget.pending_count,budget.unknown_count,budget.known_estimated_usd,budget.held_estimated_usd])}/></Suspense>
   <CaseRouteComparisonPanel taskId={taskId} revision={revision} stamp={JSON.stringify([refreshKey,budget.policy_revision,budget.entries.length,budget.pending_count,budget.unknown_count,budget.known_estimated_usd,budget.held_estimated_usd])}/>
   <fieldset disabled={disabled||Object.keys(manual).length>0}><label className="budget-check"><input type="checkbox" checked={enable} onChange={e=>{setEnable(e.target.checked);edit()}}/>启用本任务累计 USD 估算上限</label><label className="field"><span>累计上限 USD（含账本内既有调用）</span><input aria-label="任务累计上限 USD" type="number" min="0" max="1000000" step="0.01" disabled={!enable} value={limit} onChange={e=>{setLimit(e.target.value);edit()}}/></label><label className="field"><span>变更原因</span><input aria-label="预算变更原因" maxLength={2000} value={note} onChange={e=>{setNote(e.target.value);edit()}}/></label>
    {budget.excluded_history_present&&<label className="budget-check"><input type="checkbox" checked={historyAck} onChange={e=>setHistoryAck(e.target.checked)}/>我理解旧模型记录的费用没有纳入账本起始点后的累计金额</label>}
    <label className="budget-check"><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>我明确接受此次累计上限变更；关闭上限不会清空记录</label><div className="actions"><button className="primary" disabled={!dirty||!ack||!note.trim()||(budget.excluded_history_present&&!historyAck)} onClick={savePolicy}>保存累计预算</button><button className="secondary" disabled={!dirty} onClick={discardBudgetDraft}>撤销预算草稿</button></div>
   </fieldset>
   {!!budget.entries.length&&<details><summary>调用账本 · {budget.entries.length} 条</summary>{[...budget.entries].reverse().map(entry=><div className="budget-entry" key={entry.id}><b>{kind[entry.kind]||entry.kind} · {entry.model} · v{entry.revision}</b><small>{entry.status==='settled'?'按返回用量估算':entry.status==='reconciled'?'用户登记账单':entry.status==='reserved'?'已预留，等待返回':'费用未知'} · 金额 {amount(entry.charged_usd)} · 原预留 {amount(entry.reserved_usd)}{entry.elapsed_seconds!==undefined?` · 模型等待 ${entry.elapsed_seconds} 秒`:''}</small><pre>{JSON.stringify(entry.usage,null,2)}</pre>{entry.partial_reported_usage!==undefined&&<div className="callout amber" style={{display:'block'}}><b>流式中断前的部分用量 · 非最终账单</b><pre>{JSON.stringify(entry.partial_reported_usage,null,2)}</pre><p>这些是未完成请求中观察到的部分累计值，不按完整用量结算。原预留保持，须核对供应商实际账单，不能按零或部分费用继续。</p></div>}{entry.reconciliation&&<p>人工来源：{entry.reconciliation.note}；系统未自动核验账单。</p>}
    {entry.status==='unknown'&&<fieldset disabled={disabled||dirty}><p className="hint">核对供应商实际账单后登记；此项金额未知，不会自动按 0 结算。人工声明不会改写原用量或预留。</p><label className="field"><span>核对后的实际费用 USD</span><input aria-label={`实际费用 ${entry.id}`} type="number" min="0" step="0.000001" value={manual[entry.id]?.cost||''} onChange={e=>{updateManualEntry(entry.id,d=>({...d,cost:e.target.value,ack:false}));onDirty(true)}}/></label><label className="field"><span>账单来源／说明</span><input aria-label={`账单来源 ${entry.id}`} maxLength={2000} value={manual[entry.id]?.note||''} onChange={e=>{updateManualEntry(entry.id,d=>({...d,note:e.target.value,ack:false}));onDirty(true)}}/></label><label className="budget-check"><input type="checkbox" checked={!!manual[entry.id]?.ack} onChange={e=>{updateManualEntry(entry.id,d=>({...d,ack:e.target.checked}));onDirty(true)}}/>我已核对实际账单，明确登记此金额及来源</label><div className="actions"><button className="secondary" disabled={!manual[entry.id]?.ack||!manual[entry.id]?.cost.trim()||!manual[entry.id]?.note.trim()} onClick={()=>reconcile(entry.id)}>登记核对结果</button><button className="secondary" onClick={()=>discardBill(entry.id)}>撤销账单草稿</button></div></fieldset>}
   </div>)}</details>}
   <details><summary>上限变更历史</summary><pre>{JSON.stringify(budget.policy_history,null,2)}</pre></details>
  </>}
 </details>;
}
