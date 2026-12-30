import {useEffect,useMemo,useRef,useState} from 'react';
import {analyzeMissingBranches,panelIdentifier,planMissingEdge,type ExtractionRouteWarning,type TemplateSharingWarning,type MissingBranchCandidate,type MissingBranchDraft,type MissingBranchTarget,type MissingEdgeResult} from './missingBranch';
import ClassifierRedirectPanel from './ClassifierRedirectPanel';
import RetrievalSplitPanel from './RetrievalSplitPanel';
import AggregationChainPanel from './AggregationChainPanel';
type Props={taskId:string;revision:number;appType:string;text:string;disabled:boolean;onAdopt:(draft:MissingBranchDraft)=>boolean};
type Choice={stamp:string;key:string;target:string};
const keyOf=(candidate:{source:string;handle:string})=>JSON.stringify([candidate.source,candidate.handle]);
function MissingBranchPanelInner({taskId,revision,appType,text,disabled,onAdopt}:Props){
 const stamp=JSON.stringify([taskId,revision,appType,text,disabled]);
 const current=useRef(stamp);current.current=stamp;
 const [choice,setChoice]=useState<Choice|null>(null);
 const [error,setError]=useState('');
 useEffect(()=>{setChoice(null);setError('')},[stamp]);
 const analysis=useMemo(()=>analyzeMissingBranches(text,appType),[text,appType]);
 const active=choice&&choice.stamp===stamp?choice:null;
 const preview=useMemo(()=>{
  if(!analysis.ok||!active)return null;
  const candidate=analysis.candidates.find(item=>keyOf(item)===active.key);
  if(!candidate||!candidate.targets.some(item=>item.id===active.target))return null;
  return planMissingEdge(text,{source:candidate.source,handle:candidate.handle,target:active.target,appType});
 },[analysis,active,text,appType]);
 if(appType!=='workflow'&&appType!=='advanced-chat')return null;
 if(!analysis.ok){
  if(!analysis.limited)return null;
  return <section className="missing-branch-panel configuration-proposal"><div className="listhead"><b>补接条件出口</b><small>本机草稿</small></div><p className="callout amber" role="status">{analysis.error}可继续用高级 JSON 编辑，并由后台静态检查核对。</p></section>;
 }
 const renderWarnings=(warnings:ExtractionRouteWarning[],note:string,previewLabel?:string)=>{
  if(!warnings.length&&!note)return null;
  return <div className="callout amber" role="status">
   <b>{previewLabel?`补接预览：${previewLabel}（尚未写入草稿）`:'提取失败路径复核'}</b>
   {warnings.map((warning,index)=><div key={index}>
    <p>提取器：{panelIdentifier(warning.extractorId)} · 检查条件：{panelIdentifier(warning.condition.variable_selector[0])}.__is_success（{warning.condition.varType}）= "{warning.condition.value}"（单 case、and、单条件；成功出口「{panelIdentifier(warning.successCaseId)}」）</p>
    <p>失败出口：{panelIdentifier(warning.falseExit.source)}（false）→ {panelIdentifier(warning.falseExit.target)}</p>
    <p>示例路径：<code>{warning.pathText}</code></p>
    <p>知识检索节点：{panelIdentifier(warning.knowledgeNodeId)} · {warning.reachabilityLabel}</p>
   </div>)}
   {note&&<p>{note}</p>}
   <p className="hint">参数提取技术失败只说明提取或校验未成功，不能证明用户是 FAQ 或其他业务意图；请核对正常意图分支与失败处理。这里只读提示，不判定业务无效，也不会自动改图或阻止当前操作。</p>
  </div>;
 };
 const renderTemplateWarnings=(warnings:TemplateSharingWarning[],note:string,previewLabel?:string)=>{
  if(!warnings.length&&!note)return null;
  return <div className="callout amber" role="status">
   <b>{previewLabel?`补接预览：${previewLabel}（尚未写入草稿）· 提取失败与检索后分支共用回复模板`:'提取失败与检索后分支共用回复模板'}</b>
   {warnings.map((warning,index)=><div key={index}>
    <p>提取器：{panelIdentifier(warning.extractorId)} · 检查条件：{panelIdentifier(warning.condition.variable_selector[0])}.__is_success（{warning.condition.varType}）= "{warning.condition.value}"（单 case、and、单条件；成功出口「{panelIdentifier(warning.successCaseId)}」）</p>
    <p>技术失败出口：{panelIdentifier(warning.falseExit.source)}（false）→ {panelIdentifier(warning.falseExit.target)}</p>
    <p>检索后分支：知识检索 {panelIdentifier(warning.knowledgeNodeId)} → 条件 {panelIdentifier(warning.otherConditionId)}（handle「{panelIdentifier(warning.otherHandle)}」）→ 模板 {panelIdentifier(warning.templateNodeId)}</p>
    <p>示例路径：<code>{warning.pathText}</code></p>
   </div>)}
   {note&&<p>{note}</p>}
   <p className="hint">参数提取技术失败不能证明材料为空，请核对是否有意共用同一回复模板。这里只提示结构性共用风险，不判定另一条路径就是空检索或业务有误，也不会自动改图、调用或阻止当前操作。</p>
  </div>;
 };
 if(analysis.candidates.length===0){
  if(!analysis.warnings.length&&!analysis.warningNote&&!analysis.templateWarnings.length&&!analysis.templateWarningNote)return null;
  return <section className="missing-branch-panel configuration-proposal"><div className="listhead"><b>流程草稿提示</b><small>只读</small></div>{renderWarnings(analysis.warnings,analysis.warningNote)}{renderTemplateWarnings(analysis.templateWarnings,analysis.templateWarningNote)}</section>;
 }
 const choose=(candidate:MissingBranchCandidate,value:string)=>{
  setError('');
  if(value===''){setChoice(null);return}
  const target=candidate.targets[Number(value)];
  if(target)setChoice({stamp,key:keyOf(candidate),target:target.id});
 };
 const adopt=(candidate:MissingBranchCandidate,key:string,target:string,selectedPreview:MissingEdgeResult|null)=>{
  if(disabled||current.current!==stamp||!active||active.stamp!==stamp||active.key!==key||active.target!==target){setError('任务、修订、原文或禁用状态已变化，请重新选择目标。');return}
  if(!target){setError('请先明确选择目标节点。');return}
  if(!selectedPreview){setError('当前选择无法加入，请重新核对。');return}
  if(!selectedPreview.ok){setError(selectedPreview.error);return}
  const fresh=planMissingEdge(text,{source:candidate.source,handle:candidate.handle,target,appType});
  if(!fresh.ok){setError(fresh.error);return}
  if(!onAdopt({taskId,revision,sourceText:text,text:fresh.text})){setError('任务、修订或原文已变化，未加入草稿；请保留当前编辑后重新核对。');return}
  setError('');setChoice(null);
 };
 const option=(items:MissingBranchTarget[],offset:number)=>items.map((item,index)=><option key={offset+index} value={String(offset+index)}>{panelIdentifier(item.id)} · {item.title} · {item.type}{item.unreachable?' · 当前不可达':' · 当前可达'}</option>);
 return <section className="missing-branch-panel configuration-proposal">
  <div className="listhead"><b>补接条件出口</b><small>本机草稿</small></div>
  <p className="hint">根层条件节点还有未连接的已声明出口。请明确选择目标节点；确认后只在草稿根层 edges 末尾追加一条新边，下一步再做后台静态检查、保存和重新确认。以下仅核对结构，不会自动保存，也不代表整图或业务通过。</p>
  {renderWarnings(analysis.warnings,analysis.warningNote)}
  {renderTemplateWarnings(analysis.templateWarnings,analysis.templateWarningNote)}
  {analysis.entry===null&&<p className="callout amber">当前没有唯一入口节点，可达优先标注和新增可达数不可用；仍只按结构列出目标。</p>}
  {analysis.candidates.map((candidate,candidateIndex)=>{
   const key=keyOf(candidate),selected=active&&active.key===key?active:null;
   const selectedIndex=selected?candidate.targets.findIndex(item=>item.id===selected.target):-1;
   const selectedTarget=selectedIndex>=0?candidate.targets[selectedIndex].id:'';
   const selectedPreview=selected?preview:null;
   const unreachableCount=candidate.targets.filter(item=>item.unreachable).length;
   const unavailable=candidate.targets.slice(0,unreachableCount),available=candidate.targets.slice(unreachableCount);
   return <details key={candidateIndex}><summary>来源 {panelIdentifier(candidate.source)}（{candidate.sourceTitle}） · 缺少 {candidate.kind==='false'?'false 出口':`分支「${panelIdentifier(candidate.handle)}」`}</summary>
    <p>来源节点：{panelIdentifier(candidate.source)} · {candidate.sourceTitle}（if-else）</p>
    <p>缺少出口：{candidate.label}</p>
    {candidate.targets.length===0?<p className="callout amber">没有可选的根层目标节点（已排除入口、自环、会成环目标和容器内部节点）。</p>:<>
     <label className="field"><span>选择目标节点（需你明确选择）</span><select aria-label={`补接 ${panelIdentifier(candidate.source)} ${panelIdentifier(candidate.handle)} 目标节点`} value={selectedIndex>=0?String(selectedIndex):''} disabled={disabled} onChange={e=>choose(candidate,e.target.value)}>
      <option value="">请选择目标节点</option>
      {unavailable.length>0&&<optgroup label="当前从入口不可达（优先）">{option(unavailable,0)}</optgroup>}
      {available.length>0&&<optgroup label="当前可从入口到达">{option(available,unreachableCount)}</optgroup>}
     </select></label>
     <p className="hint">不可达仅按当前根层连线标注并优先排列；可指向其它分支已指向的同一目标，业务归属仍需你判断。</p>
    </>}
    {selectedTarget&&selectedPreview&&(selectedPreview.ok?<div className="callout"><b>将追加到根层 edges 末尾的新边</b><pre>{JSON.stringify({source:panelIdentifier(selectedPreview.edge.source),source_handle:panelIdentifier(selectedPreview.edge.source_handle),target:panelIdentifier(selectedPreview.edge.target)})}</pre><small>{selectedPreview.newlyReachable===null?'仅结构：新增可达数不可用（当前没有唯一入口）。':`仅结构：加入后从入口新增可达 ${selectedPreview.newlyReachable} 个节点${selectedPreview.sourceWasUnreachable?'；来源节点当前不可达，本次不会使它可达':''}。`}</small></div>:<p role="alert" className="callout amber">{selectedPreview.error}</p>)}
    {selectedTarget&&selectedPreview&&selectedPreview.ok&&renderWarnings(selectedPreview.warnings,selectedPreview.warningNote,`假设加入 ${panelIdentifier(selectedPreview.edge.source)} -[${panelIdentifier(selectedPreview.edge.source_handle)}]-> ${panelIdentifier(selectedPreview.edge.target)} 后`)}
    {selectedTarget&&selectedPreview&&selectedPreview.ok&&renderTemplateWarnings(selectedPreview.templateWarnings,selectedPreview.templateWarningNote,`假设加入 ${panelIdentifier(selectedPreview.edge.source)} -[${panelIdentifier(selectedPreview.edge.source_handle)}]-> ${panelIdentifier(selectedPreview.edge.target)} 后`)}
    <div className="actions"><button className="secondary" disabled={disabled||!selectedTarget||!selectedPreview?.ok} onClick={()=>adopt(candidate,key,selectedTarget,selectedPreview)}>加入未保存草稿</button></div>
    <p className="hint">加入前会按当前原文重检。下一步请做后台静态检查、保存并重新确认；其它字段、数字格式和业务规则保持原样。</p>
   </details>;
  })}
  {error&&<p role="alert" className="callout amber">{error}</p>}
 </section>;
}
export default function MissingBranchPanel(props:Props){
 return <><MissingBranchPanelInner {...props}/><ClassifierRedirectPanel {...props}/><RetrievalSplitPanel {...props}/><AggregationChainPanel {...props}/></>;
}
