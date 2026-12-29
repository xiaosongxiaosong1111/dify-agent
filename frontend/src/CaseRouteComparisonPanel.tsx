import {useEffect,useRef,useState} from 'react';
import {usdText} from './MoneyText';
import {caseRouteComparisonEvidence,caseRouteComparisonEvidenceFilename,validCaseRouteComparison,type CandidateComparison,type CandidateComparisonReason,type CaseRouteComparison as Snapshot,type RouteGroup,type RouteSide} from './caseRouteComparison';

const REASON_LABELS:Record<CandidateComparisonReason,string>={
 not_paired:'两侧尚未形成已配对记录',
 in_flight:'存在进行中操作或在途调用',
 no_success:'至少一侧没有成功的建议生成操作',
 multiple_success:'至少一侧存在多次成功操作，不能择一猜测',
 missing_record:'缺少对应成功操作的已保存建议记录',
 duplicate_record:'同一成功操作关联了多条建议记录',
 legacy_record:'旧记录缺少可关联的操作来源信息',
 mismatch:'建议记录与操作的任务、修订、角色、路由或模型身份不一致',
 corrupt_record:'建议记录结构、原摘要校验或建议内容不完整不可信',
 ambiguous_inputs:'候选内存在重复输入，无法唯一配对',
 limit_exceeded:'已保存建议记录数量超过有界核对范围',
};

function CandidateEvidence({comparison}:{comparison?:CandidateComparison}){
 if(!comparison)return <p className="hint">此响应未包含建议内容结构对比（旧版接口），未补造通过结论；仅显示原有操作与用量。</p>;
 if(comparison.status==='not_compared')return <div className="case-route-candidate-comparison">
  <p><b>建议内容结构核对</b>：未对比 — {comparison.reason!==null?REASON_LABELS[comparison.reason]:'原因缺失'}</p>
  <p className="hint">未对比不影响上方已记录的用量与调用；不判断模型优劣，业务质量与节省仍未验证。</p>
 </div>;
 return <div className="case-route-candidate-comparison">
  <p><b>建议内容结构核对</b>：已匹配两份建议（同任务／同修订／唯一成功操作关联、角色与路由、服务与模型身份、原建议摘要及有界结构）</p>
  <p>样例：主{comparison.main_samples}／轻{comparison.light_samples} · 只在主{comparison.only_main} · 只在轻{comparison.only_light} · 同输入同规则{comparison.same_input_same_rule} · 同输入规则有变{comparison.same_input_rule_changed}</p>
  <p>待决问题：主{comparison.main_open_issues}／轻{comparison.light_open_issues} · 轻量路线：{comparison.light_route==='light_upgrade'?'经转主成功':'轻量自身成功'}</p>
  <p className="hint">只按首轮及后续轮次整组输入配对，忽略名称与展示 ID，比较预期与必选规则；未回显原文、服务或模型标识。结构相同或不同都不代表质量优劣，业务质量与节省费用均未核验，须人工判断。</p>
 </div>;
}

class FixedReadError extends Error{}

function RouteEvidence({side,main}:{side:RouteSide;main?:boolean}){
 const u=side.upgrade;
 if(!u)return <p className="hint">此响应未记录{main?'路由':'升级来源'}明细（旧版接口），不能区分重试、升级与未知。</p>;
 const t=u.transfer_metrics;
 if(main)return <div className="case-route-upgrade">
  <p>主侧路由：普通同路重试{u.ordinary_retry_calls}次 · 未知／无法归属额外次数{u.unattributed_extra_calls}次</p>
  {u.unrecorded_operations>0&&<p>旧记录未记录路由来源：{u.unrecorded_operations}次操作，未计作普通重试。</p>}
 </div>;
 return <div className="case-route-upgrade">
  <p>升级来源：触发{u.triggered_operations}次操作（升级后成功{u.succeeded_after_upgrade} · 升级中{u.in_progress_after_upgrade} · 未成功{u.not_succeeded_after_upgrade}） · 普通同路重试{u.ordinary_retry_calls}次 · 未知／无法归属额外次数{u.unattributed_extra_calls}次</p>
  {u.unrecorded_operations>0&&<p>旧记录未记录升级来源：{u.unrecorded_operations}次操作，未计作升级成功或普通重试。</p>}
  {u.triggered_without_transfer_ledger>0&&<p>已触发升级但缺少转主账本：{u.triggered_without_transfer_ledger}次，不宣称已调用主模型。</p>}
  <p>有账本依据的转主调用{t.calls}次 · 估算{usdText(t.estimated_usd)} · 声明账单{usdText(t.declared_bill_usd)}。转主调用与开销是轻量侧已计入合计的子集，不是额外费用；升级后成功不代表轻量模型独立通过。</p>
 </div>;
}

function Side({label,side,note,evidence}:{label:string;side:RouteSide;note?:string;evidence?:'main'|'light'}){
 const m=side.metrics,ended=side.succeeded+side.paused+side.interrupted;
 return <div className="case-route-side">
  <b>{label}</b>
  <p>操作{side.operations}次 · 建议成功：{ended===0?'无已结束记录':`${side.succeeded}/${ended}`} · 已结束{ended}次（不含进行中） · 暂停{side.paused}次 · 中断{side.interrupted}次 · 进行中{side.active}次</p>
  <p>调用记录{m.calls}次 · 额外次数{side.extra_calls}次（含重试／升级） · 返回{m.returned}次 · 失败／中断{m.failed_or_interrupted}次 · 在途{m.pending}次 · 结果状态未保存{m.outcome_unknown}次</p>
  <p>Token已知小计：输入{m.tokens.input.known}（缺失{m.tokens.input.missing}次）／输出{m.tokens.output.known}（缺失{m.tokens.output.missing}次）／总量{m.tokens.total.known}（缺失{m.tokens.total.missing}次）。</p>
  <p>用量估算{usdText(m.estimated_usd)} · 声明账单{usdText(m.declared_bill_usd)} · 已知金额记录{m.known_cost_count}次 · 金额未知{m.unknown_cost_count}次 · 预留{usdText(m.held_usd)}（预留未知{m.held_unknown_count}次）</p>
  <p>已知耗时{m.elapsed_seconds}秒 · 耗时缺失{m.elapsed_missing}次。{note}</p>
  {evidence&&<RouteEvidence side={side} main={evidence==='main'}/>}
 </div>;
}

function Group({group}:{group:RouteGroup}){
 return <details className="case-route-comparison-group">
  <summary>修订 v{group.revision} · 输入摘要 {group.input_sha256.slice(0,12)} · {group.paired?'两侧已结束记录':'未形成双侧已结束记录'} · 主{group.main.operations}／轻{group.light.operations}次操作</summary>
  <p className="hint">{group.paired?'配对仅表示两侧各有已结束且有账本证据的记录。':'单侧或仅在途，不作通过比较。'}</p>
  <CandidateEvidence comparison={group.candidate_comparison}/>
  <Side label="主模型" side={group.main} evidence="main"/>
  <Side label="轻量（含转主记录）" side={group.light} note="升级转主记录仍计入本侧。" evidence="light"/>
 </details>;
}

export default function CaseRouteComparisonPanel({taskId,revision,stamp}:{taskId:string;revision:number;stamp:string}){
 const [value,setValue]=useState<Snapshot|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false);
 const [meta,setMeta]=useState<{taskId:string;revision:number;stamp:string;readAt:string}|null>(null),[downloadError,setDownloadError]=useState('');
 const epoch=useRef(0),controller=useRef<AbortController|null>(null),activeTicket=useRef<number|null>(null);
 useEffect(()=>{epoch.current++;controller.current?.abort();activeTicket.current=null;setValue(null);setMeta(null);setDownloadError('');setError('');setLoading(false);return()=>{epoch.current++;controller.current?.abort();activeTicket.current=null}},[taskId,revision,stamp]);
 const read=async()=>{
  if(activeTicket.current!==null)return;
  const ticket=++epoch.current,active=new AbortController();
  controller.current?.abort();controller.current=active;activeTicket.current=ticket;
  setLoading(true);setError('');setValue(null);setMeta(null);setDownloadError('');
  const timer=setTimeout(()=>active.abort(),15000);
  try{
   const response=await fetch(`/api/tasks/${taskId}/budget/case-route-comparison?revision=${revision}`,{cache:'no-store',signal:active.signal});
   let data:unknown;
   try{data=await response.json()}catch{throw new FixedReadError('同输入对比回执不是完整JSON，未展示未经核对的内容。')}
   if(ticket!==epoch.current)return;
   if(!response.ok)throw new FixedReadError(response.status===409?'任务修订已变化，请刷新后再读取。':response.status===404?'当前任务或同输入对比接口不存在，请核对本机服务版本。':`同输入对比读取失败（HTTP ${response.status}），未改动账本。`);
   if(!validCaseRouteComparison(data,taskId,revision))throw new FixedReadError('同输入对比的身份、版本、摘要或计数未通过核对，未显示部分结果。');
   setValue(data);setMeta({taskId,revision,stamp,readAt:new Date().toISOString()});
  }catch(e){
   if(ticket!==epoch.current)return;
   setValue(null);setMeta(null);
   if(active.signal.aborted)setError('同输入对比读取超时；未改动账本，请按需重新读取。');
   else if(e instanceof FixedReadError)setError(e.message);
   else setError('同输入对比读取失败；未改动账本，请稍后重试。');
  }finally{clearTimeout(timer);if(ticket===epoch.current){activeTicket.current=null;setLoading(false)}}
 };
 const download=()=>{
  setDownloadError('');
  try{
   if(loading||!value||!meta||meta.taskId!==taskId||meta.revision!==revision||meta.stamp!==stamp)throw Error('stale');
   if(!validCaseRouteComparison(value,taskId,revision))throw Error('invalid');
   const evidence=caseRouteComparisonEvidence(value,taskId,revision,meta.readAt);
   const filename=caseRouteComparisonEvidenceFilename(revision,meta.readAt);
   const url=URL.createObjectURL(new Blob([JSON.stringify(evidence,null,2)],{type:'application/json'})),link=document.createElement('a');
   try{link.href=url;link.download=filename;link.rel='noopener';document.body.appendChild(link);link.click()}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
  }catch{setDownloadError('同输入对比证据生成或下载失败，未保存文件；未改动账本，请重新读取后再试。')}
 };
 const groups=value?[...value.groups].sort((a,b)=>b.revision-a.revision||a.input_sha256.localeCompare(b.input_sha256)):[];
 return <details className="case-route-comparison">
  <summary>同输入样例建议对比</summary>
  <p className="hint">只按同一修订与初始输入摘要读取已保存记录，不调用模型、Dify或改变预算；建议成功不代表业务通过或节省。</p>
  <button type="button" className="secondary" disabled={loading} onClick={()=>void read()}>读取同输入对比</button>
  {loading&&<p role="status">正在读取已保存的同输入对比…</p>}
  {error&&<p className="error" role="alert">{error}</p>}
  {value&&<div className="case-route-comparison-snapshot">
   <p className="hint">任务修订 v{value.task_revision} · 未知、在途、失败与预留分别保留。</p>
   <button type="button" className="secondary" disabled={loading||!meta||meta.taskId!==taskId||meta.revision!==revision||meta.stamp!==stamp} onClick={download}>下载本次已读脱敏证据（JSON）</button>
   <p className="hint">仅保存本次页面已读快照的脱敏字段：任务ID、修订、输入摘要、分组计数与费用字符串及页面读取时间（本机浏览器 UTC ISO，非后台结算时间）；不含建议正文、原始输入输出、供应商或模型标识；不代表业务质量、节省费用或供应商账单。</p>
   {downloadError&&<p className="error" role="alert">{downloadError}</p>}
   {value.excluded_history_present&&<p className="hint">账本起始点前存在旧调用，未纳入本次对照。</p>}
   {value.unmatched_legacy_runs>0&&<p className="hint">历史缺摘要：{value.unmatched_legacy_runs}条样例建议操作缺少输入摘要，未分组或计入。</p>}
   {value.excluded_case_entries>0&&<p className="hint">遗漏／孤立账本记录：{value.excluded_case_entries}条无匹配样例建议操作，未计入任何一侧。</p>}
   {groups.length===0
    ? <p>暂无可比较的同输入记录。需要相同修订和相同初始输入下主模型与轻量的已保存建议历史；未启用轻量不等于已有结果，不评价，也不会自动启用或调用。</p>
    : groups.map(group=><Group key={`${group.revision}:${group.input_sha256}`} group={group}/>)}
  </div>}
 </details>;
}
