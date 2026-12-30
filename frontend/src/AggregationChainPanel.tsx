import {useEffect,useMemo,useRef,useState} from 'react';
import {panelIdentifier} from './missingBranch';
import {analyzeAggregationChains,planAggregationChain,planAggregationCandidateReplace,type AggregationChainCandidate,type AggregationChainDraft,type AggregationReplacementEntry} from './aggregationChain';
type Props={taskId:string;revision:number;appType:string;text:string;disabled:boolean;onAdopt:(draft:AggregationChainDraft)=>boolean};
type Selection={stamp:string;key:string;confirmed:boolean};
type RepairSelection={stamp:string;key:string;index:number;selector:string;confirmed:boolean};
const keyOf=(candidate:{source:string;orphan:string})=>JSON.stringify([candidate.source,candidate.orphan]);

export default function AggregationChainPanel({taskId,revision,appType,text,disabled,onAdopt}:Props){
 const stamp=JSON.stringify([taskId,revision,appType,text,disabled]);
 const current=useRef(stamp);current.current=stamp;
 const [selection,setSelection]=useState<Selection|null>(null);
 const [repair,setRepair]=useState<RepairSelection|null>(null);
 const [error,setError]=useState('');
 useEffect(()=>{setSelection(null);setRepair(null);setError('')},[stamp]);
 const analysis=useMemo(()=>appType==='workflow'||appType==='advanced-chat'?analyzeAggregationChains(text,appType):null,[text,appType]);
 const active=selection&&selection.stamp===stamp?selection:null;
 const candidate=useMemo(()=>{
  if(!analysis?.ok||!active)return null;
  return analysis.chains.find(item=>keyOf(item)===active.key)??null;
 },[analysis,active]);
 const activeRepair=repair&&repair.stamp===stamp&&active&&repair.key===active.key?repair:null;
 const preview=useMemo(()=>{
  if(!analysis?.ok||!candidate||!candidate.actionable)return null;
  return planAggregationChain(text,{source:candidate.source,orphan:candidate.orphan,appType});
 },[analysis,candidate,text,appType]);
 const replacement=useMemo(()=>{
  if(!analysis?.ok||!candidate||!activeRepair)return null;
  let selector:unknown;
  try{selector=JSON.parse(activeRepair.selector)}catch{return null}
  if(!Array.isArray(selector)||selector.length!==2||typeof selector[0]!=='string'||typeof selector[1]!=='string')return null;
  return planAggregationCandidateReplace(text,{source:candidate.source,orphan:candidate.orphan,index:activeRepair.index,selector:[selector[0],selector[1]],appType});
 },[analysis,candidate,activeRepair,text,appType]);
 if(appType!=='workflow'&&appType!=='advanced-chat')return null;
 if(!analysis)return null;
 if(!analysis.ok){
  if(!analysis.limited)return null;
  return <details className="aggregation-chain-panel configuration-proposal"><summary><b>串接变量聚合</b></summary><p className="callout amber" role="status">{analysis.error}可继续用高级 JSON 编辑，并由后台静态检查核对。</p></details>;
 }
 if(analysis.chains.length===0)return null;
 const chooseChain=(value:string)=>{
  setError('');
  setRepair(null);
  if(value===''){setSelection(null);return}
  if(!analysis.chains.some(item=>keyOf(item)===value))return;
  setSelection({stamp,key:value,confirmed:false});
 };
 const setConfirmed=(confirmed:boolean)=>{
  if(!active)return;
  setError('');
  setSelection({...active,confirmed});
 };
 const cancel=()=>{setSelection(null);setRepair(null);setError('')};
 const chooseRepairOption=(index:number,value:string)=>{
  if(!active)return;
  setError('');
  if(!value){setRepair(null);return}
  setRepair({stamp,key:active.key,index,selector:value,confirmed:false});
 };
 const setRepairConfirmed=(confirmed:boolean)=>{
  if(!active||!activeRepair)return;
  setError('');
  setRepair({...activeRepair,confirmed});
 };
 const adopt=(chosen:AggregationChainCandidate)=>{
  if(disabled||current.current!==stamp||!active||active.stamp!==stamp||active.key!==keyOf(chosen)||!active.confirmed){setError('请先明确勾选确认，再写入未保存草稿。');return}
  if(!preview?.ok){setError(preview?.error||'当前选择无法写入，请重新核对。');return}
  const fresh=planAggregationChain(text,{source:chosen.source,orphan:chosen.orphan,appType});
  if(!fresh.ok){setError(fresh.error);return}
  if(!onAdopt({taskId,revision,sourceText:text,text:fresh.text})){setError('任务、修订、原文或禁用状态已变化，未写入草稿；请保留当前编辑后重新核对。');return}
  setError('');setSelection(null);setRepair(null);
 };
 const replaceCandidate=(entry:AggregationReplacementEntry)=>{
  if(disabled||current.current!==stamp||!active||active.stamp!==stamp||!candidate||active.key!==keyOf(candidate)||!activeRepair||activeRepair.stamp!==stamp||activeRepair.key!==active.key||activeRepair.index!==entry.index||!activeRepair.confirmed){setError('请先明确选择要替换的字段并勾选确认，再写入未保存草稿。');return}
  if(!replacement?.ok){setError(replacement?.error||'当前替换无法写入，请重新核对。');return}
  let selector:[string,string];
  try{
   const parsed=JSON.parse(activeRepair.selector);
   if(!Array.isArray(parsed)||parsed.length!==2||typeof parsed[0]!=='string'||typeof parsed[1]!=='string'){setError('替换选择无效，未写入草稿。');return}
   selector=[parsed[0],parsed[1]];
  }catch{setError('替换选择无效，未写入草稿。');return}
  const fresh=planAggregationCandidateReplace(text,{source:candidate.source,orphan:candidate.orphan,index:entry.index,selector,appType});
  if(!fresh.ok){setError(fresh.error);return}
  if(!onAdopt({taskId,revision,sourceText:text,text:fresh.text})){setError('任务、修订、原文或禁用状态已变化，未写入草稿；请保留当前编辑后重新核对。');return}
  setError('');setSelection(null);setRepair(null);
 };
 return <details className="aggregation-chain-panel configuration-proposal">
  <summary><b>串接变量聚合</b> <small>本机草稿</small></summary>
  <p className="hint">仅列出根层形状匹配的聚合串接：可达且有入边的聚合 A 唯一普通出边指向 C，无入边的聚合 B 唯一普通出边也指向 C，C 仅有这两条入边且能到达终点。确认后只把 A 出边的 target 原文改为 B，不改 B→C、节点、候选或其它字节；不自动保存、不联网、不执行。仍需后台静态检查与复核，不代表运行时值或业务已验证。</p>
  <label className="field"><span>选择聚合串接（A · B · C）</span>
   <select aria-label="选择要串接的变量聚合" value={active&&candidate?active.key:''} disabled={disabled} onChange={e=>chooseChain(e.target.value)}>
    <option value="">请选择一个聚合串接</option>
    {analysis.chains.map(item=><option key={keyOf(item)} value={keyOf(item)}>
     A {panelIdentifier(item.source)}（{panelIdentifier(item.sourceTitle)}） · B {panelIdentifier(item.orphan)}（{panelIdentifier(item.orphanTitle)}） · C {panelIdentifier(item.target)}（{panelIdentifier(item.targetTitle)}）{item.actionable?'':' · 需先修正 B 候选'}
    </option>)}
   </select>
  </label>
  {candidate&&active&&<div className="condition-case">
   <b>A 聚合 {panelIdentifier(candidate.source)} · B 聚合 {panelIdentifier(candidate.orphan)} · C {panelIdentifier(candidate.target)}（{candidate.targetType}）</b>
   <p>旧路径：<code>{candidate.oldPathText}</code>（A 当前唯一普通出边指向 C）</p>
   <p>新路径：<code>{candidate.newPathText}</code>（仅把 A 的出边 target 改为 B，B→C 保持不变）</p>
   {candidate.actionable?<>
    <p>聚合 B 的候选（按列表顺序）：{candidate.orphanCandidates.map(item=>`${item.index}. ${item.label}`).join('；')}</p>
    <p>选择模式：{candidate.selectionModeLabel} · 输出类型：{candidate.outputTypeLabel}（字段与类型最终由后台静态检查核对）</p>
    <p>覆盖说明：{candidate.coverageNote}</p>
    <p className="callout amber" role="status">B 为 first_available：按候选列表顺序取第一个存在的变量，不是拼接、投票或选第一个非空值；false、0、空字符串仍可能被选中。图路径及声明类型检查不证明运行时一定有值，实际分支和资源须试跑复核。</p>
   </>:<div className="callout amber" role="alert">
    <b>该项暂不可写入：</b>
    <ul>{candidate.reasons.map((reason,index)=><li key={index}>{reason}</li>)}</ul>
    <p>纠正建议：{candidate.suggestion}</p>
   </div>}
   {candidate.replacementEntries.length>0&&<div className="condition-case">
    <b>逐项替换聚合 B 的失效候选</b>
    <p className="hint">仅列出接入 A→B 后实际可达上游、已声明且类型与 B 明确相同的字段；已接好的字段单独标记且不可重复选择。只有你明确选择某一项并勾选确认后，才把该项 selector 替换为所选字段并写入未保存草稿：不自动选择、不删除其他候选、不强制一次修好所有错误，不改边或顺序、不改其它字节。替换后需重新核对并确认串接；仍不保存、不联网、不执行。</p>
    {candidate.replacementEntries.map(entry=>{
     const currentRepair=activeRepair&&activeRepair.index===entry.index?activeRepair:null;
     const hasSelectable=entry.options.some(item=>!item.alreadyConnected);
     const selectedOption=currentRepair?entry.options.find(item=>JSON.stringify([item.source,item.field])===currentRepair.selector):null;
     const replacementForEntry=currentRepair?replacement:null;
     return <div className="condition-case" key={entry.index}>
      <b>第 {entry.index} 个候选 · {entry.currentLabel}</b>
      <ul>{entry.reasons.map((reason,reasonIndex)=><li key={reasonIndex}>{reason}</li>)}</ul>
      {entry.options.length>0&&<label className="field"><span>替换为已声明且同类型的上游字段（需显式选择，不自动填入）</span>
       <select aria-label={`替换聚合 B 第 ${entry.index} 个候选`} value={currentRepair?.selector??''} disabled={disabled||!hasSelectable} onChange={e=>chooseRepairOption(entry.index,e.target.value)}>
        <option value="">请选择替换字段（不自动填入）</option>
        {entry.options.map(item=>{
         const value=JSON.stringify([item.source,item.field]);
         return <option key={value} value={value} disabled={item.alreadyConnected}>{item.label}（{item.type}）{item.alreadyConnected?' · 当前已接好（不可重复选择）':''}</option>;
        })}
       </select>
      </label>}
      {entry.note&&<p className="hint" role="status">{entry.note}</p>}
      {currentRepair&&<p>将第 {entry.index} 个候选替换为：<code>{selectedOption?.label??'（所选上游字段）'}</code>{selectedOption?`（${selectedOption.type}）`:''}（仅替换该选择器，保留其它原文与边）</p>}
      <label className="repair-ack"><input aria-label={`确认将聚合 B 第 ${entry.index} 个候选替换为所选上游字段并写入未保存草稿`} type="checkbox" checked={!!currentRepair?.confirmed} disabled={disabled||!currentRepair||!replacementForEntry?.ok} onChange={e=>setRepairConfirmed(e.target.checked)}/><span>我已核对：仅把第 {entry.index} 个候选 selector 替换为所选上游字段并写入未保存草稿，不改边、顺序或其它字节；替换后重新确认串接（不自动保存、不联网、不执行）</span></label>
      <div className="actions"><button className="primary" disabled={disabled||!currentRepair?.confirmed||!replacementForEntry?.ok} onClick={()=>replaceCandidate(entry)}>替换该项到未保存草稿</button></div>
      {replacementForEntry&&!replacementForEntry.ok&&<p role="alert" className="callout amber">{replacementForEntry.error}</p>}
      {replacementForEntry&&replacementForEntry.ok&&<p className="hint">替换预览：B 当前仍有 {replacementForEntry.preview.replacementEntries.length} 个失效候选待核对；替换后需重新选择并确认串接。</p>}
     </div>;
    })}
   </div>}
   {candidate.actionable&&preview&&(preview.ok?<div className="callout">
    <b>串接预览（尚未写入草稿）</b>
    <p>旧路径：<code>{preview.preview.oldPathText}</code>；新路径：<code>{preview.preview.newPathText}</code></p>
    <ol>{preview.preview.orphanCandidates.map(item=><li key={item.index}>候选 {item.index} · {item.label}{item.kind==='sys'?' · Chatflow sys.query':''}</li>)}</ol>
    <p>覆盖说明：{preview.preview.coverageNote}</p>
    <p className="callout amber" role="status">B 为 first_available：按顺序取第一个存在的变量，false、0、空字符串仍可能被选中；不是拼接或选第一个非空值。仅修改 A→C 这条普通边的 target 为 B，不改 B→C、节点、候选或其它字节；仍需后台静态检查与复核，并保存、重新确认后在真实环境试跑。</p>
   </div>:<p role="alert" className="callout amber">{preview.error}</p>)}
   {candidate.actionable&&<label className="repair-ack"><input aria-label="确认串接变量聚合并写入未保存草稿" type="checkbox" checked={!!active.confirmed} disabled={disabled||!preview?.ok} onChange={e=>setConfirmed(e.target.checked)}/><span>我已核对以上预览与覆盖说明，明确仅将 A 出边的目标改为 B 并写入未保存草稿（不自动保存、不改其它字段）</span></label>}
   <div className="actions">
    <button className="secondary" onClick={cancel}>取消</button>
    {candidate.actionable&&<button className="primary" disabled={disabled||!preview?.ok||!active.confirmed} onClick={()=>adopt(candidate)}>写入未保存草稿</button>}
   </div>
   <p className="hint">取消或改选不会修改草稿；写入后仍需后台静态检查、保存并重新确认，不代表业务已验证。</p>
  </div>}
  {active&&!candidate&&<div className="actions"><button className="secondary" onClick={cancel}>取消</button></div>}
  {error&&<p role="alert" className="callout amber">{error}</p>}
 </details>;
}
