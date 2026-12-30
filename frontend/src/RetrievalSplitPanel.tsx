import {useEffect,useMemo,useRef,useState} from 'react';
import {panelIdentifier} from './missingBranch';
import {
 analyzeRetrievalSplits,
 planRetrievalSplit,
 type RetrievalSplitCandidate,
 type RetrievalSplitEdge,
} from './retrievalSplit';

type Props={
 taskId:string;revision:number;appType:string;text:string;disabled:boolean;
 onAdopt:(draft:{taskId:string;revision:number;sourceText:string;text:string})=>boolean;
};
type Selection={stamp:string;key:string;reply:string;confirmed:boolean};
const keyOf=(candidate:{key:string})=>candidate.key;
const edgeText=(edge:RetrievalSplitEdge)=>{
 const handle=edge.source_handle&&edge.source_handle!=='source'?` -[${panelIdentifier(edge.source_handle)}]-> `:' → ';
 return `${panelIdentifier(edge.source)}${handle}${panelIdentifier(edge.target)}`;
};

export default function RetrievalSplitPanel({taskId,revision,appType,text,disabled,onAdopt}:Props){
 const stamp=JSON.stringify([taskId,revision,appType,text,disabled]);
 const current=useRef(stamp);current.current=stamp;
 const [selection,setSelection]=useState<Selection|null>(null);
 const [error,setError]=useState('');
 useEffect(()=>{setSelection(null);setError('')},[stamp]);
 const analysis=useMemo(
  ()=>appType==='workflow'||appType==='advanced-chat'?analyzeRetrievalSplits(text,appType):null,
  [text,appType],
 );
 const active=selection&&selection.stamp===stamp?selection:null;
 const candidate=useMemo(()=>{
  if(!analysis?.ok||!active)return null;
  return analysis.candidates.find(item=>keyOf(item)===active.key)??null;
 },[analysis,active]);
 const preview=useMemo(()=>{
  if(!analysis?.ok||!candidate||!active)return null;
  return planRetrievalSplit(text,{appType,source:candidate.key,reply:active.reply});
 },[analysis,candidate,active,text,appType]);
 if(appType!=='workflow'&&appType!=='advanced-chat')return null;
 if(!analysis)return null;
 if(!analysis.ok){
  if(!analysis.relevant)return null;
  return <section className="retrieval-split-panel configuration-proposal">
   <div className="listhead"><b>空检索分流</b><small>本机草稿</small></div>
   <p className="callout amber" role="status">{analysis.error}请手工核查；本面板不会修改草稿，也不会把空检索结果当作已处理。</p>
  </section>;
 }
 if(analysis.candidates.length===0&&analysis.blocked.length===0)return null;
 const chooseCandidate=(value:string)=>{
  setError('');
  if(value===''){setSelection(null);return}
  if(!analysis.candidates.some(item=>keyOf(item)===value))return;
  setSelection({stamp,key:value,reply:'',confirmed:false});
 };
 const editReply=(value:string)=>{
  if(!active)return;
  setError('');
  setSelection({...active,reply:value,confirmed:false});
 };
 const setConfirmed=(confirmed:boolean)=>{
  if(!active)return;
  setError('');
  setSelection({...active,confirmed});
 };
 const cancel=()=>{setSelection(null);setError('')};
 const adopt=(chosen:RetrievalSplitCandidate,reply:string)=>{
  if(disabled||current.current!==stamp||!active||active.stamp!==stamp||active.key!==keyOf(chosen)||active.reply!==reply||!active.confirmed){
   setError('请先选择分支、填写固定回复并明确勾选确认。');return;
  }
  if(!preview?.ok){setError(preview?.error||'当前输入无法应用，请重新核对。');return}
  const fresh=planRetrievalSplit(text,{appType,source:chosen.key,reply});
  if(!fresh.ok){setError(fresh.error);return}
  if(!onAdopt({taskId,revision,sourceText:text,text:fresh.text})){
   setError('任务、修订、原文或禁用状态已变化，未写入草稿；请保留当前编辑后重新核对。');return;
  }
  setError('');setSelection(null);
 };
 const renderPreview=()=>{
  if(!preview)return null;
  if(!preview.ok)return <p role="alert" className="callout amber">{preview.error}</p>;
  return <div className="callout">
   <b>空检索分流预览（尚未写入草稿）</b>
   <p>原连接：<code>{edgeText(preview.oldEdges[0])}</code>；<code>{edgeText(preview.oldEdges[1])}</code></p>
   <p>新增节点：{preview.addedNodes.map(node=>`${panelIdentifier(node.id)}（${node.type}）`).join('、')}</p>
   <p>将替换的边与新增路径：</p>
   <ul>{preview.newEdges.map((edge,index)=><li key={index}><code>{edgeText(edge)}</code></li>)}</ul>
   <p>固定回复实际模板文本：</p>
   <pre>{preview.reply}</pre>
   {preview.consumerTemplate!==null&&<>
    <p>下游 template-transform 原模板（保留不变）：</p>
    <pre>{preview.consumerTemplate}</pre>
    {preview.consumerTrim&&<p>下游仍保留 trim，会处理有结果与无命中两支：无命中固定回复也会经过 trim。为使空回复保持原文，固定回复首尾不能带空白（含全角空格、BOM 等）；本面板不会隐式 trim。</p>}
   </>}
   <p>影响与限制：仅替换原连接的两条普通边和下游节点的该处唯一引用，新增 4 个节点；不改回答提示（LLM 配置与提示保持原样）、既有代码、下游其它配置或其他分支。未改回答提示，有检索片段但证据不足时的回复文案仍需你另行核对；空结果按代码检查检索结果列表是否非空，非列表会抛错，不会当作无命中。</p>
   {preview.warnings.map((warning,index)=><p key={index} className="callout amber" role="alert">{warning}</p>)}
   <p className="hint">以上仅本机草稿预览；仍需后台静态检查、保存并重新确认，不代表整图、运行或业务已验证。</p>
  </div>;
 };
 return <section className="retrieval-split-panel configuration-proposal">
  <div className="listhead"><b>空检索分流</b><small>本机草稿</small></div>
  <p className="hint">仅列出根层知识检索→回答 LLM→唯一下游节点的合格分支。请先明确选择分支并手工填写固定回复；预览确认后仅写入未保存草稿，不自动保存、不联网、不执行代码。未改回答提示，仍需核对有片段但不足时的文案；写入后需后台静态检查、保存并重新确认。</p>
  {analysis.blocked.length>0&&<div className="callout amber" role="status">
   <b>以下相关连接暂不能安全自动分流（请手工核查）</b>
   {analysis.blocked.map((item,index)=><p key={index}>{item.error}</p>)}
   <p className="hint">本面板不会修改这些连接，也不会把空检索结果当作已处理。</p>
  </div>}
  {analysis.candidates.length>0&&<>
   <label className="field"><span>选择要分流的知识检索分支（默认不选）</span>
    <select aria-label="选择要分流的知识检索分支" value={active&&candidate?active.key:''} disabled={disabled} onChange={e=>chooseCandidate(e.target.value)}>
     <option value="">请选择知识检索分支</option>
     {analysis.candidates.map(item=><option key={item.key} value={item.key}>
      {panelIdentifier(item.source)} → {panelIdentifier(item.llm)} → {panelIdentifier(item.consumer)}（{item.consumerType}）
     </option>)}
    </select>
   </label>
   {candidate&&active&&<div className="condition-case">
    <b>原连接与节点</b>
    <p><code>{edgeText(candidate.oldEdges[0])}</code>；<code>{edgeText(candidate.oldEdges[1])}</code></p>
    <p>知识检索：{panelIdentifier(candidate.source)} · {panelIdentifier(candidate.sourceTitle)}；回答 LLM：{panelIdentifier(candidate.llm)} · {panelIdentifier(candidate.llmTitle)}；下游：{panelIdentifier(candidate.consumer)} · {panelIdentifier(candidate.consumerTitle)}（{candidate.consumerType}）</p>
    {candidate.consumerType==='template-transform'&&candidate.consumerTemplate!==null&&<p className="callout amber">
     {candidate.consumerTrim
      ?<>下游是 template-transform，原模板为 <code>{candidate.consumerTemplate}</code>。写回后下游仍保留 trim，会处理有结果与无命中两支（无命中固定回复也会经过 trim）。为使空回复保持原文，固定回复首尾不能带空白（含全角空格、BOM 等会被 Python str.strip()/JS trim 去除的空白）；本面板不会隐式 trim，请手工核对。</>
      :<>下游是 template-transform，原模板为 <code>{candidate.consumerTemplate}</code>。写回后它仍会处理空结果回复（无命中固定回复也会经过它），本面板仅支持简单原样转发或严格单次 trim 模板，请核对原模板。</>}
    </p>}
    <label className="field"><span>固定回复（纯文本，1—500 字，禁控制字符及模板/表达式注入）</span>
     <textarea aria-label="空检索固定回复" rows={3} value={active.reply} disabled={disabled} placeholder="输入无检索结果时的固定回复" onChange={e=>editReply(e.target.value)}/>
    </label>
    {renderPreview()}
    <label className="repair-ack"><input aria-label="确认空检索分流并写入未保存草稿" type="checkbox" checked={!!active.confirmed} disabled={disabled||!preview?.ok} onChange={e=>setConfirmed(e.target.checked)}/><span>我已核对以上预览，明确仅将该空检索分流写入未保存草稿（不自动保存、不联网、不改回答提示）</span></label>
    <div className="actions">
     <button className="secondary" onClick={cancel}>取消</button>
     <button className="primary" disabled={disabled||!preview?.ok||!active.confirmed} onClick={()=>adopt(candidate,active.reply)}>写入未保存草稿</button>
    </div>
    <p className="hint">写入前会按当前原文重检；取消或失败不会修改草稿。任务、修订、应用类型、原文、禁用状态或选择/输入变化后旧预览作废。写入后仍需后台静态检查、保存并重新确认。</p>
   </div>}
   {active&&!candidate&&<div className="actions"><button className="secondary" onClick={cancel}>取消</button></div>}
  </>}
  {error&&<p role="alert" className="callout amber">{error}</p>}
 </section>;
}
