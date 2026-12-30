import {useEffect,useMemo,useRef,useState} from 'react';
import {panelIdentifier} from './missingBranch';
import {analyzeClassifierRedirects,planClassifierRedirect,type ClassifierRedirectCandidate,type ClassifierRedirectDraft} from './classifierRedirect';
type Props={taskId:string;revision:number;appType:string;text:string;disabled:boolean;onAdopt:(draft:ClassifierRedirectDraft)=>boolean};
type Selection={stamp:string;key:string;target:string;confirmed:boolean};
const keyOf=(candidate:{source:string;handle:string})=>JSON.stringify([candidate.source,candidate.handle]);
const sampleText=(count:number,sample:string[])=>sample.length?`${sample.map(panelIdentifier).join('、')}${count>sample.length?' 等':''}`:'';
export default function ClassifierRedirectPanel({taskId,revision,appType,text,disabled,onAdopt}:Props){
 const stamp=JSON.stringify([taskId,revision,appType,text,disabled]);
 const current=useRef(stamp);current.current=stamp;
 const [selection,setSelection]=useState<Selection|null>(null);
 const [error,setError]=useState('');
 useEffect(()=>{setSelection(null);setError('')},[stamp]);
 const analysis=useMemo(()=>appType==='workflow'||appType==='advanced-chat'?analyzeClassifierRedirects(text,appType):null,[text,appType]);
 const active=selection&&selection.stamp===stamp?selection:null;
 const candidate=useMemo(()=>{
  if(!analysis?.ok||!active)return null;
  return analysis.candidates.find(item=>keyOf(item)===active.key)??null;
 },[analysis,active]);
 const selectedTarget=active&&candidate&&candidate.targets.some(item=>item.id===active.target)?active.target:'';
 const preview=useMemo(()=>{
  if(!analysis?.ok||!candidate||!selectedTarget)return null;
  return planClassifierRedirect(text,{source:candidate.source,handle:candidate.handle,target:selectedTarget,appType});
 },[analysis,candidate,selectedTarget,text,appType]);
 if(appType!=='workflow'&&appType!=='advanced-chat')return null;
 if(!analysis)return null;
 if(!analysis.ok){
  if(!analysis.limited)return null;
  return <details className="classifier-redirect-panel configuration-proposal"><summary><b>调整分类出口</b></summary><p className="callout amber" role="status">{analysis.error}可继续用高级 JSON 编辑，并由后台静态检查核对。</p></details>;
 }
 if(analysis.candidates.length===0)return null;
 const chooseEdge=(value:string)=>{
  setError('');
  if(value===''){setSelection(null);return}
  if(!analysis.candidates.some(item=>keyOf(item)===value))return;
  setSelection({stamp,key:value,target:'',confirmed:false});
 };
 const chooseTarget=(value:string)=>{
  if(!active)return;
  setError('');
  setSelection({...active,target:value,confirmed:false});
 };
 const setConfirmed=(confirmed:boolean)=>{
  if(!active)return;
  setError('');
  setSelection({...active,confirmed});
 };
 const cancel=()=>{setSelection(null);setError('')};
 const adopt=(chosen:ClassifierRedirectCandidate,target:string)=>{
  if(disabled||current.current!==stamp||!active||active.stamp!==stamp||active.key!==keyOf(chosen)||active.target!==target||!active.confirmed){setError('请先选择新目标并明确勾选确认。');return}
  if(!preview?.ok){setError(preview?.error||'当前选择无法写入，请重新核对。');return}
  const fresh=planClassifierRedirect(text,{source:chosen.source,handle:chosen.handle,target,appType});
  if(!fresh.ok){setError(fresh.error);return}
  if(!onAdopt({taskId,revision,sourceText:text,text:fresh.text})){setError('任务、修订、原文或禁用状态已变化，未写入草稿；请保留当前编辑后重新核对。');return}
  setError('');setSelection(null);
 };
 return <details className="classifier-redirect-panel configuration-proposal">
  <summary><b>调整分类出口</b> <small>本机草稿</small></summary>
  <p className="hint">仅列出根层问题分类器里类别出口已完整一一连接的连线。请选择一条边，再主动选择新的根层目标；确认后只替换该边 target 原文，不改其它字段，不自动保存、不联网。仍需后台静态检查、保存并重新确认，不代表业务已验证。</p>
  <label className="field"><span>选择分类连线（分类器 · 类别 · 当前目标）</span>
   <select aria-label="选择要调整的分类连线" value={active&&candidate?active.key:''} disabled={disabled} onChange={e=>chooseEdge(e.target.value)}>
    <option value="">请选择一条分类连线</option>
    {analysis.candidates.map(item=><option key={keyOf(item)} value={keyOf(item)}>
     {panelIdentifier(item.source)}（{panelIdentifier(item.sourceTitle)}） · 类别 {panelIdentifier(item.handle)}「{panelIdentifier(item.name)}」{item.label?` · 标签 ${panelIdentifier(item.label)}`:''} · 当前目标 → {panelIdentifier(item.target)}
    </option>)}
   </select>
  </label>
  {candidate&&active&&<div className="condition-case">
   <b>分类器 {panelIdentifier(candidate.source)} · {panelIdentifier(candidate.sourceTitle)}</b>
   <p>类别：{panelIdentifier(candidate.handle)} · {panelIdentifier(candidate.name)}{candidate.label?` · 标签 ${panelIdentifier(candidate.label)}`:''}</p>
   <p>未匹配回退：{candidate.first?'第一项 · 仅在可解析 JSON 缺少分类字段或未知标量 category_id 时，Dify 原生会回退到 classes 第一项（本类别）；JSON 解析、字段格式或供应商错误可能直接失败，不一定回退，也没有置信度保证。':'非第一项（模型选择分支；只有 classes 第一项才可能承接原生部分未匹配回退，JSON 解析、字段格式或供应商错误不一定回退。）'}</p>
   <p>当前目标共用：{candidate.sharedWith.length?`与类别 ${candidate.sharedWith.map(panelIdentifier).join('、')} 共用当前目标 ${panelIdentifier(candidate.target)}`:'没有其它类别共用当前目标'}</p>
   <p>当前目标：{panelIdentifier(candidate.target)} · {panelIdentifier(candidate.targetTitle)}（{candidate.targetType}）</p>
   <label className="field"><span>选择新目标节点（需你明确选择）</span>
    <select aria-label={`将分类器 ${panelIdentifier(candidate.source)} 类别 ${panelIdentifier(candidate.handle)} 改到新目标`} value={selectedTarget} disabled={disabled} onChange={e=>chooseTarget(e.target.value)}>
     <option value="">请选择新目标节点</option>
     {candidate.targets.map(item=><option key={item.id} value={item.id}>{panelIdentifier(item.id)} · {panelIdentifier(item.title)} · {item.type}</option>)}
    </select>
   </label>
   {candidate.targets.length===0&&<p className="callout amber">没有可选的合法新目标（已排除入口、自身、当前目标及会成环的节点）。</p>}
   {selectedTarget&&preview&&(preview.ok?(()=>{
    const p=preview.preview;
    return <div className="callout">
     <b>调整预览（尚未写入草稿）</b>
     <p>{panelIdentifier(p.source)} · 类别 {panelIdentifier(p.handle)}：{panelIdentifier(p.oldTarget)} → {panelIdentifier(p.newTarget)}</p>
     <p>从入口可达变化：新增 {p.newlyReachableCount} 个节点{p.newlyReachableCount>0?`（${sampleText(p.newlyReachableCount,p.newlyReachableSample)}）`:''}；不再可达 {p.lostReachableCount} 个节点{p.lostReachableCount>0?`（${sampleText(p.lostReachableCount,p.lostReachableSample)}）`:''}。</p>
     <p>无法到达终点：修改前 {p.deadEndBeforeCount} 个，修改后 {p.deadEndAfterCount} 个；新增无法到达终点 {p.becameDeadEndCount} 个{p.becameDeadEndCount>0?`（${sampleText(p.becameDeadEndCount,p.becameDeadEndSample)}）`:''}；恢复可到达终点 {p.recoveredTerminalCount} 个{p.recoveredTerminalCount>0?`（${sampleText(p.recoveredTerminalCount,p.recoveredTerminalSample)}）`:''}。</p>
     {p.lostReachableCount>0&&<p className="callout amber" role="alert"><b>警告：</b>修改后 {p.lostReachableCount} 个原本可从入口到达的节点将不再可达{p.oldTargetLostReachable?`，其中包括旧目标 ${panelIdentifier(p.oldTarget)}`:''}。示例：{sampleText(p.lostReachableCount,p.lostReachableSample)}。</p>}
     {p.becameDeadEndCount>0&&<p className="callout amber" role="alert"><b>警告：</b>修改后新增 {p.becameDeadEndCount} 个无法到达终点的节点。示例：{sampleText(p.becameDeadEndCount,p.becameDeadEndSample)}。</p>}
     <p className="hint">以上仅按当前根层连线计算结构变化；仍需后台静态检查、保存并重新确认配置，不代表分类准确性或业务已验证。</p>
    </div>;
   })():<p role="alert" className="callout amber">{preview.error}</p>)}
   <label className="repair-ack"><input aria-label="确认调整分类出口并写入未保存草稿" type="checkbox" checked={!!active.confirmed} disabled={disabled||!preview?.ok} onChange={e=>setConfirmed(e.target.checked)}/><span>我已核对以上预览，明确仅将该分类连线的目标写入未保存草稿（不自动保存、不改其它字段）</span></label>
   <div className="actions">
    <button className="secondary" onClick={cancel}>取消</button>
    <button className="primary" disabled={disabled||!preview?.ok||!active.confirmed} onClick={()=>adopt(candidate,selectedTarget)}>写入未保存草稿</button>
   </div>
   <p className="hint">写入后仍需后台静态检查、保存并重新确认；取消不会修改草稿。</p>
  </div>}
  {active&&!candidate&&<div className="actions"><button className="secondary" onClick={cancel}>取消</button></div>}
  {error&&<p role="alert" className="callout amber">{error}</p>}
 </details>;
}
