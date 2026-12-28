import {useEffect,useMemo,useRef,useState} from 'react';
import {panelIdentifier} from './missingBranch';
import {analyzeTemplateBindings,fixTemplateBinding,type TemplateBindingCandidate,type TemplateBindingDraft} from './templateBinding';
type Props={taskId:string;revision:number;appType:string;text:string;disabled:boolean;onAdopt:(draft:TemplateBindingDraft)=>boolean};
export default function TemplateBindingPanel({taskId,revision,appType,text,disabled,onAdopt}:Props){
 const stamp=JSON.stringify([taskId,revision,appType,text,disabled]);
 const current=useRef(stamp);current.current=stamp;
 const [error,setError]=useState('');
 useEffect(()=>{setError('')},[stamp]);
 const analysis=useMemo(()=>appType==='advanced-chat'?analyzeTemplateBindings(text,appType):null,[text,appType]);
 if(appType!=='advanced-chat'||!analysis)return null;
 if(!analysis.ok){
  if(!analysis.limited)return null;
  return <section className="template-binding-panel configuration-proposal"><div className="listhead"><b>模板状态类型修正</b><small>本机草稿</small></div><p className="callout amber" role="status">{analysis.error}可继续用高级 JSON 编辑，并由后台静态检查核对。</p></section>;
 }
 if(analysis.candidates.length===0)return null;
 const apply=(candidate:TemplateBindingCandidate)=>{
  if(disabled||current.current!==stamp){setError('任务、修订、原文或禁用状态已变化，请重新核对。');return}
  const fresh=fixTemplateBinding(text,{
   appType,nodeId:candidate.nodeId,bindingIndex:candidate.bindingIndex,variable:candidate.variable,
   sourceName:candidate.sourceName,currentType:candidate.currentType,inserted:candidate.inserted,targetType:candidate.targetType,
  });
  if(!fresh.ok){setError(fresh.error);return}
  if(!onAdopt({taskId,revision,sourceText:text,text:fresh.text})){setError('任务、修订或原文已变化，未加入草稿；请保留当前编辑后重新核对。');return}
  setError('');
 };
 return <section className="template-binding-panel configuration-proposal">
  <div className="listhead"><b>模板状态类型修正</b><small>本机草稿 · 仅改 value_type</small></div>
  <p className="hint">以下根层模板变量绑定了当前会话状态，但 value_type 与声明不一致。点击对应按钮只会按声明修正这一处 value_type，不改来源、模板、声明或代码；只写入未保存草稿，请再次检查、保存并重新确认。</p>
  {analysis.candidates.map((candidate,index)=><div className="condition-case" key={index}>
   <b>模板 {panelIdentifier(candidate.nodeId)} · 变量 {panelIdentifier(candidate.variable)}</b>
   <p>模板内容：<code>{candidate.templateSnippet||'（空）'}</code></p>
   <p>已有来源：conversation.{panelIdentifier(candidate.sourceName)}（声明 {candidate.targetType}）</p>
   <p>当前类型：{candidate.currentType}{candidate.inserted?'（缺省，默认 string）':''} → 目标类型：{candidate.targetType}</p>
   <div className="actions"><button className="secondary" disabled={disabled} onClick={()=>apply(candidate)}>按声明修正到草稿</button></div>
  </div>)}
  {error&&<p role="alert" className="callout amber">{error}</p>}
 </section>;
}
