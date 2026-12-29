import {useEffect,useMemo,useRef,useState} from 'react';
import {jsonErrorRange,type EditorRange} from './planErrorLocation';
import {panelIdentifier} from './missingBranch';
import {analyzePlanConnectivity,type ConnectivityDirection,type ConnectivityProblemNode} from './planConnectivity';
type Result={valid:boolean;errors:string[];warnings:string[];nodes:number;json_location:{line:number;column:number}|null;source_text_sha256:string;verification:string;task_changed:boolean;network_requested:boolean;code_executed:boolean;platform_checked:boolean;business_verified:boolean;task_id:string;revision:number;request_nonce:string};
const keys='business_verified,code_executed,errors,json_location,network_requested,nodes,platform_checked,request_nonce,revision,source_text_sha256,task_changed,task_id,valid,verification,warnings';
function connectivityReason(node:ConnectivityProblemNode,direction:ConnectivityDirection):string{
 if(node.flag==='no_upstream')return '优先检查：无上游连线，请核对是否漏接入口侧';
 if(node.flag==='no_downstream')return '优先检查：无下游连线，请核对是否漏接终点侧';
 if(node.flag==='cycle')return '位于有向环中：环内不指定唯一断点，请人工核对环内连线';
 return direction==='unreachable'?'上游均来自同样不可达的节点':'下游均无法到达终点';
}
function sampleText(ids:string[],total:number):string{
 if(!ids.length)return '';
 return `，如 ${ids.map(id=>panelIdentifier(id)).join('、')}${total>ids.length?' 等':''}`;
}
export default function PlanCheckPanel({taskId,revision,appType,text,disabled,onLocate}:{taskId:string;revision:number;appType:string;text:string;disabled:boolean;onLocate?:(source:string,range:EditorRange)=>boolean}){
 const [result,setResult]=useState<(Result&{checkedText:string})|null>(null),[checking,setChecking]=useState(false),[error,setError]=useState('');const epoch=useRef(0),controller=useRef<AbortController|null>(null);
 useEffect(()=>{epoch.current++;controller.current?.abort();setResult(null);setChecking(false);setError('');return()=>{epoch.current++;controller.current?.abort()}},[taskId,revision,appType,text,disabled]);
 async function check(){if(disabled||checking||!text.trim())return;const ticket=++epoch.current,nonce=crypto.randomUUID(),abort=new AbortController();controller.current=abort;setChecking(true);setResult(null);setError('');const timer=setTimeout(()=>abort.abort(),15000);
  try{const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text))),b=>b.toString(16).padStart(2,'0')).join('');if(ticket!==epoch.current)return;
   const response=await fetch(`/api/tasks/${encodeURIComponent(taskId)}/plan-check`,{method:'POST',signal:abort.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({revision,plan_text:text,request_nonce:nonce})});if(ticket!==epoch.current)return;if(!response.ok)throw Error();
   const v=await response.json() as Result;if(ticket!==epoch.current)return;
   if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).sort().join(',')!==keys||v.task_id!==taskId||v.revision!==revision||v.request_nonce!==nonce||v.source_text_sha256!==hash||typeof v.valid!=='boolean'||!Number.isSafeInteger(v.nodes)||v.nodes<0||v.verification!=='local_plan_structure_only'||['task_changed','network_requested','code_executed','platform_checked','business_verified'].some(k=>v[k as keyof Result]!==false))throw Error();
   if(!Array.isArray(v.errors)||!Array.isArray(v.warnings)||v.errors.length+v.warnings.length>200||[...v.errors,...v.warnings].some(m=>typeof m!=='string'||!m.trim()||[...m].length>4000)||v.valid!==(v.errors.length===0)||new TextEncoder().encode(JSON.stringify([...v.errors,...v.warnings])).length>256000)throw Error();
   if(v.json_location!==null&&(!v.json_location||typeof v.json_location!=='object'||Object.keys(v.json_location).sort().join(',')!=='column,line'||![v.json_location.line,v.json_location.column].every(n=>Number.isSafeInteger(n)&&n>=1&&n<=2000001)))throw Error();
   setResult({...v,checkedText:text});
  }catch{if(ticket===epoch.current)setError('草稿检查未完成或响应不匹配，请核对当前任务、修订与原文后主动重试；当前编辑保持。')}
  finally{clearTimeout(timer);if(ticket===epoch.current)setChecking(false)}
 }
 const visible=result&&result.checkedText===text&&result.task_id===taskId&&result.revision===revision&&!disabled?result:null;
 const position=visible?.json_location?jsonErrorRange(text,visible.json_location):null;
 const connectivity=useMemo(()=>visible&&!visible.valid?analyzePlanConnectivity(text,appType,visible.errors):null,[visible,text,appType]);
 const conn=connectivity&&connectivity.ok?connectivity.data:null;
 const locateNode=(node:ConnectivityProblemNode)=>{if(!onLocate)return;if(!onLocate(text,node.range))setError('原文或编辑器已变化，未定位；当前编辑保持，请重新检查。')};
 const renderConnectivityNode=(node:ConnectivityProblemNode,direction:ConnectivityDirection)=><li key={node.id}>
  {onLocate?<button className="secondary" onClick={()=>locateNode(node)}>定位 {panelIdentifier(node.id)}</button>:<b>{panelIdentifier(node.id)}</b>}
  {' · '}{panelIdentifier(node.type)}{' · '}上游 {node.incoming} 条边{sampleText(node.upstreamSample,node.incoming)}{' · '}下游 {node.outgoing} 条边{sampleText(node.downstreamSample,node.outgoing)}
  {node.both?' · 同时属于两类':''} · {connectivityReason(node,direction)}
 </li>;
 const cycleCount=conn?new Set([...conn.unreachable,...conn.deadEnds].filter(node=>node.flag==='cycle').map(node=>node.id)).size:0;
 return <section className="plan-check-panel configuration-proposal"><div className="listhead"><b>当前草稿静态检查</b><small>只读 · 不保存</small></div><p className="hint">使用当前已保存任务配置检查这份原文；不编译、执行代码、调用模型或请求Dify。通过只表示支持的计划结构通过，不代表资源可用或业务正确。</p><button className="secondary" disabled={disabled||checking||!text.trim()} onClick={()=>void check()}>检查当前草稿（不保存）</button>
 {checking&&<p role="status">正在检查本机草稿...</p>}{error&&<p role="alert">{error}</p>}{visible&&<div className="plan-check-result"><p role="status">{visible.valid?'计划结构检查通过':'计划结构检查未通过或未完成'} · {visible.nodes} 个节点</p><small>输入修订 v{revision} · SHA256 {visible.source_text_sha256.slice(0,12)}</small>{visible.json_location&&<p>JSON 第{visible.json_location.line}行，第{visible.json_location.column}列附近需要检查。{position&&onLocate&&<button className="secondary" onClick={()=>{if(!onLocate(text,position))setError('原文或编辑器已变化，未定位；当前编辑保持，请重新检查。')}}>定位到 JSON 错误</button>}</p>}{visible.errors.length>0&&<div role="alert"><b>需要处理的问题</b><ul>{visible.errors.map((m,i)=><li key={i}>{m}</li>)}</ul></div>}{visible.warnings.length>0&&<details><summary>范围与未验证事项 · {visible.warnings.length}</summary><ul>{visible.warnings.map((m,i)=><li key={i}>{m}</li>)}</ul></details>}{conn&&<div className="plan-connectivity-location" aria-label="节点连通性定位">
  <b>节点连通性定位（只读辅助）</b>
  <p className="hint">仅依据当前原文根层节点、边和上方后台诊断辅助定位，不替代后台检查结果，不判定业务正确；不会自动改图，也不建议随意连线。</p>
  <p>唯一入口：{panelIdentifier(conn.entryId)} · 终点 {conn.terminalIds.length} 个：{conn.terminalIds.slice(0,6).map(id=>panelIdentifier(id)).join('、')}{conn.terminalIds.length>6?' 等':''}</p>
  <p>入口走不到 {conn.unreachableCount} 个 · 无法到达终点 {conn.deadEndCount} 个 · 两类重叠 {conn.overlapCount} 个 · 去重合计 {conn.totalCount} 个</p>
  <p>优先核对断点：入口侧无上游 {conn.unreachable.filter(node=>node.flag==='no_upstream').length} 个；终点侧无下游 {conn.deadEnds.filter(node=>node.flag==='no_downstream').length} 个。{cycleCount>0&&'有向环内节点不指定唯一断点，请人工核对环内连线。'}</p>
  <div><b>入口走不到 · {conn.unreachableCount} 个</b>{conn.unreachable.length?<ul>{conn.unreachable.map(node=>renderConnectivityNode(node,'unreachable'))}</ul>:<p>无此类节点。</p>}</div>
  <div><b>无法到达终点 · {conn.deadEndCount} 个</b>{conn.deadEnds.length?<ul>{conn.deadEnds.map(node=>renderConnectivityNode(node,'dead_end'))}</ul>:<p>无此类节点。</p>}</div>
 </div>}<p className="hint">结果仅对应当前原文和任务修订；编辑后失效。当前草稿、正式方案、确认与试跑记录均未改变，正式保存仍会重新校验。</p></div>}
 </section>;
}
