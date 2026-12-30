import {
 MISSING_BRANCH_MAX_TEXT,
 MAX_PANEL_ROOT_NODES,
 MAX_PANEL_EDGES,
 MAX_PANEL_DECLARED_EXITS,
 scanJsonPaths,
 jsonPathKey,
 panelIdentifier,
 type JsonPathSegment,
} from './missingBranch';

export const MAX_RETRIEVAL_SPLIT_TEXT=MISSING_BRANCH_MAX_TEXT;
export const MAX_RETRIEVAL_REPLY_LENGTH=500;
export const MAX_RETRIEVAL_SPLIT_BLOCKED=12;
export const COLLECT_CODE='def main(documents: list) -> dict:\n    if not isinstance(documents, list):\n        raise ValueError("检索结果须为列表，不将异常当无命中。")\n    return {"has_result": bool(documents)}\n';

export type RetrievalSplitConsumerType='answer'|'end'|'template-transform';
export type RetrievalSplitEdge={source:string;source_handle?:string;target:string};
export type RetrievalSplitCandidate={
 key:string;
 source:string;sourceTitle:string;
 llm:string;llmTitle:string;
 consumer:string;consumerTitle:string;
 consumerType:RetrievalSplitConsumerType;
 oldEdges:[RetrievalSplitEdge,RetrievalSplitEdge];
 consumerTemplate:string|null;
 consumerTrim:boolean;
};
export type RetrievalSplitBlocked={source:string;error:string};
export type RetrievalSplitAnalysis={
 ok:boolean;error:string;limited:boolean;relevant:boolean;
 candidates:RetrievalSplitCandidate[];blocked:RetrievalSplitBlocked[];
 rootNodeCount:number;
};
export type RetrievalSplitChoice={appType?:string;source?:string;reply?:string};
export type RetrievalSplitPlanResult=
 |{
  ok:true;text:string;key:string;
  source:string;llm:string;consumer:string;consumerType:RetrievalSplitConsumerType;
  oldEdges:[RetrievalSplitEdge,RetrievalSplitEdge];
  newEdges:RetrievalSplitEdge[];
  addedNodes:{id:string;type:string}[];
  reply:string;consumerTemplate:string|null;consumerTrim:boolean;warnings:string[];
 }
 |{ok:false;error:string};

type JsonObject=Record<string,unknown>;
const isObject=(value:unknown):value is JsonObject=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const hasOwn=(value:JsonObject,key:string)=>Object.prototype.hasOwnProperty.call(value,key);
const LEGAL_NODE_ID=/^[A-Za-z0-9_-]{1,64}$/;
const CONTAINER_TYPES=new Set(['iteration','loop','iteration-start','loop-start']);
const TERMINAL_TYPES=new Set(['answer','end']);

type NodeInfo={id:string;type:string;title:string;raw:JsonObject;index:number};
type EdgeInfo={index:number;source:string;handle:string;target:string;raw:JsonObject};
type Context={
 text:string;parsed:JsonObject;nodes:Map<string,NodeInfo>;order:string[];
 edges:EdgeInfo[];
 outgoing:Map<string,EdgeInfo[]>;incoming:Map<string,EdgeInfo[]>;
 exitHandles:Map<string,string[]>;
};
type BuildResult={ok:true;ctx:Context}|{ok:false;error:string;limited?:boolean};

function selectorEquals(selector:unknown,source:string,field:string):boolean{
 return Array.isArray(selector)&&selector.length===2&&selector[0]===source&&selector[1]===field;
}
const escapeRegExp=(value:string)=>value.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
function pathText(path:JsonPathSegment[]):string{
 let text='';
 for(const part of path)text+=typeof part==='number'?`[${part}]`:`.${part}`;
 return text.length>100?text.slice(0,99)+'…':text;
}
const potentialRelevant=(text:unknown)=>typeof text==='string'&&text.includes('knowledge-retrieval');

type HandleResult={ok:true;value:string;explicit:boolean}|{ok:false;error:string};
function resolveHandle(edge:JsonObject,snake:string,camel:string,fallback:string):HandleResult{
 const hasSnake=hasOwn(edge,snake),hasCamel=hasOwn(edge,camel);
 if(!hasSnake&&!hasCamel)return {ok:true,value:fallback,explicit:false};
 const values:unknown[]=[];
 if(hasSnake)values.push(edge[snake]);
 if(hasCamel)values.push(edge[camel]);
 for(const value of values)if(typeof value!=='string')return {ok:false,error:`${snake}/${camel} 必须是字符串`};
 if(values.length===2&&values[0]!==values[1])return {ok:false,error:`${snake} 与 ${camel} 不一致，存在歧义`};
 return {ok:true,value:values[0] as string,explicit:true};
}
function ifElseExits(raw:JsonObject):string[]|null{
 const config=raw.config;
 if(!isObject(config))return null;
 const cases=config.cases;
 if(!Array.isArray(cases)||cases.length===0)return null;
 const seen=new Set<string>(),ids:string[]=[];
 for(const item of cases){
  if(!isObject(item))return null;
  const caseId=item.case_id;
  if(typeof caseId!=='string'||!caseId||caseId==='false')return null;
  if(seen.has(caseId))return null;
  seen.add(caseId);
  ids.push(caseId);
 }
 ids.push('false');
 return ids;
}

function buildContext(text:string,appType:unknown):BuildResult{
 const fail=(error:string):BuildResult=>({ok:false,error});
 if(appType!=='workflow'&&appType!=='advanced-chat')return fail('仅支持 Workflow/Chatflow 根层草稿；Agent 不启用空检索分流。');
 if(typeof text!=='string')return fail('流程原文无效。');
 if(text.length>MAX_RETRIEVAL_SPLIT_TEXT)return {ok:false,limited:true,error:'流程原文超过本面板扫描上限，未提供空检索分流。'};
 const scanned=scanJsonPaths(text,[]);
 if(!scanned.ok)return {ok:false,error:scanned.error,limited:scanned.limited===true};
 let parsedValue:unknown;
 try{parsedValue=JSON.parse(text)}catch{return fail('流程计划不是有效 JSON，未提供空检索分流。')}
 if(!isObject(parsedValue))return fail('流程计划顶层必须是 JSON 对象。');
 if(parsedValue.schema_version!==1)return fail('空检索分流仅支持 schema_version 1 的流程计划草稿。');
 const nodesValue=parsedValue.nodes,edgesValue=parsedValue.edges;
 if(Array.isArray(nodesValue)&&nodesValue.length>MAX_PANEL_ROOT_NODES)return {ok:false,limited:true,error:`根层节点超过面板上限（${MAX_PANEL_ROOT_NODES} 个），请用高级 JSON 编辑并由后台检查。`};
 if(Array.isArray(edgesValue)&&edgesValue.length>MAX_PANEL_EDGES)return {ok:false,limited:true,error:`根层边超过面板上限（${MAX_PANEL_EDGES} 条），请用高级 JSON 编辑并由后台检查。`};
 if(!Array.isArray(nodesValue)||nodesValue.length===0)return fail('根层 nodes 必须是非空数组。');
 if(!Array.isArray(edgesValue))return fail('根层 edges 必须是数组。');
 const parsedNodes:unknown[]=nodesValue,parsedEdges:unknown[]=edgesValue;
 const parsed=parsedValue;
 const nodes=new Map<string,NodeInfo>(),order:string[]=[];
 for(let index=0;index<parsedNodes.length;index++){
  const raw=parsedNodes[index];
  if(!isObject(raw))return fail(`nodes[${index}] 必须是对象。`);
  const id=raw.id;
  if(typeof id!=='string'||!id.trim())return fail(`nodes[${index}].id 必须是非空字符串。`);
  if(!LEGAL_NODE_ID.test(id))return fail(`节点 id 无效：需为 1—64 位字母、数字、下划线或连字符（nodes[${index}]）。`);
  if(nodes.has(id))return fail(`节点 id 重复：${panelIdentifier(id)}`);
  const type=raw.type;
  if(typeof type!=='string'||!type.trim())return fail(`节点 ${panelIdentifier(id)} 的类型无效。`);
  if(CONTAINER_TYPES.has(type))return fail(`节点 ${panelIdentifier(id)} 是容器类型，超出空检索分流的安全处理范围，请手工核查。`);
  const config=raw.config;
  if(isObject(config)&&hasOwn(config,'nodes'))return fail(`节点 ${panelIdentifier(id)} 包含嵌套 nodes 容器，超出空检索分流的安全处理范围，请手工核查。`);
  const title=typeof raw.title==='string'&&raw.title.trim()?raw.title:id;
  nodes.set(id,{id,type,title,raw,index});
  order.push(id);
 }
 const exitHandles=new Map<string,string[]>();
 let declaredTotal=0;
 for(const id of order){
  const node=nodes.get(id)!;
  if(node.type!=='if-else')continue;
  const exits=ifElseExits(node.raw);
  if(!exits)return fail(`if-else ${panelIdentifier(id)} 的分支声明无效（需要非空且不等于 false 的唯一 case_id）。`);
  declaredTotal+=exits.length;
  if(declaredTotal>MAX_PANEL_DECLARED_EXITS)return {ok:false,limited:true,error:`已声明条件出口超过面板上限（${MAX_PANEL_DECLARED_EXITS} 个），请用高级 JSON 编辑并由后台检查。`};
  exitHandles.set(id,exits);
 }
 const edges:EdgeInfo[]=[],outgoing=new Map<string,EdgeInfo[]>(),incoming=new Map<string,EdgeInfo[]>();
 for(const id of order){outgoing.set(id,[]);incoming.set(id,[])}
 const edgeKeys=new Set<string>();
 for(let index=0;index<parsedEdges.length;index++){
  const raw=parsedEdges[index];
  if(!isObject(raw))return fail(`edges[${index}] 必须是对象。`);
  const source=raw.source,target=raw.target;
  if(typeof source!=='string'||typeof target!=='string')return fail(`edges[${index}].source 和 target 必须是字符串。`);
  if(!nodes.has(source)||!nodes.has(target))return fail(`edges[${index}] 引用了不存在或非根层的节点。`);
  const sourceNode=nodes.get(source)!;
  if(TERMINAL_TYPES.has(sourceNode.type))return fail(`终点节点 ${panelIdentifier(source)} 不能再有出边。`);
  const handleResult=resolveHandle(raw,'source_handle','sourceHandle','source');
  if(!handleResult.ok)return fail(`edges[${index}]：${handleResult.error}。`);
  const targetHandleResult=resolveHandle(raw,'target_handle','targetHandle','target');
  if(!targetHandleResult.ok)return fail(`edges[${index}]：${targetHandleResult.error}。`);
  if(targetHandleResult.value!=='target')return fail(`edges[${index}].target_handle/targetHandle 必须是 target。`);
  const handle=handleResult.value;
  if(sourceNode.type==='if-else'){
   const exits=exitHandles.get(source)!;
   if(!exits.includes(handle))return fail(`条件 ${panelIdentifier(source)} 的现有边使用了未声明出口「${panelIdentifier(handle)}」。`);
  }else if(sourceNode.type==='question-classifier'||sourceNode.type==='human-input'){
   if(!handleResult.explicit)return fail(`边 ${panelIdentifier(source)} -> ${panelIdentifier(target)} 必须明确写出分支出口。`);
  }else if(handle!=='source'){
   return fail(`普通节点 ${panelIdentifier(source)} 的现有边只能使用 source 出口。`);
  }
  const edgeKey=JSON.stringify([source,handle,target]);
  if(edgeKeys.has(edgeKey))return fail(`存在重复边：${panelIdentifier(source)} · ${panelIdentifier(handle)} -> ${panelIdentifier(target)}。`);
  edgeKeys.add(edgeKey);
  const info:EdgeInfo={index,source,handle,target,raw};
  edges.push(info);
  outgoing.get(source)!.push(info);
  incoming.get(target)!.push(info);
 }
 for(const [source,exits] of exitHandles){
  const sourceEdges=outgoing.get(source)!;
  for(const handle of exits){
   if(sourceEdges.filter(edge=>edge.handle===handle).length>1)return fail(`条件 ${panelIdentifier(source)} 的出口「${panelIdentifier(handle)}」存在多条现有边，请先人工核对。`);
  }
 }
 const indegree=new Map<string,number>();
 for(const id of order)indegree.set(id,0);
 for(const edge of edges)indegree.set(edge.target,(indegree.get(edge.target)??0)+1);
 const queue:string[]=[];
 for(const id of order)if((indegree.get(id)??0)===0)queue.push(id);
 let visited=0;
 for(let head=0;head<queue.length;head++){
  const id=queue[head];
  visited++;
  for(const edge of outgoing.get(id)!){
   const next=(indegree.get(edge.target)??0)-1;
   indegree.set(edge.target,next);
   if(next===0)queue.push(edge.target);
  }
 }
 if(visited!==order.length)return fail('根层连线存在有向环，未提供空检索分流。');
 return {ok:true,ctx:{text,parsed,nodes,order,edges,outgoing,incoming,exitHandles}};
}

type TemplateTransformKind='passthrough'|'trim';
function templateTransformKind(name:string,template:string):TemplateTransformKind|null{
 const escaped=escapeRegExp(name);
 if(new RegExp('^\\{\\{[ \\t]*'+escaped+'[ \\t]*\\}\\}$').test(template))return 'passthrough';
 if(new RegExp('^\\{\\{[ \\t]*'+escaped+'[ \\t]*\\|[ \\t]*trim[ \\t]*\\}\\}$').test(template))return 'trim';
 return null;
}
type ConsumerCheck=
 |{ok:true;type:RetrievalSplitConsumerType;template:string|null;trim:boolean}
 |{ok:false;error:string};
function validateConsumer(L:string,C:string,node:NodeInfo):ConsumerCheck{
 const config=node.raw.config;
 if(!isObject(config))return {ok:false,error:`下游节点 ${C} 缺少有效 config。`};
 if(node.type==='answer'){
  if(typeof config.answer!=='string'||config.answer!==`{{#${L}.text#}}`)return {ok:false,error:`answer 节点 ${C} 的 answer 必须严格为 {{#${L}.text#}}，不能安全自动改写。`};
  return {ok:true,type:'answer',template:null,trim:false};
 }
 if(node.type==='end'){
  const outputs=config.outputs;
  if(!Array.isArray(outputs)||outputs.length!==1)return {ok:false,error:`end 节点 ${C} 必须只有一个输出。`};
  const output=outputs[0];
  if(!isObject(output)||!selectorEquals(output.value_selector,L,'text'))return {ok:false,error:`end 节点 ${C} 的唯一输出 value_selector 必须严格为 [${L}, "text"]。`};
  return {ok:true,type:'end',template:null,trim:false};
 }
 if(node.type==='template-transform'){
  const variables=config.variables;
  if(!Array.isArray(variables)||variables.length!==1)return {ok:false,error:`template-transform 节点 ${C} 必须只有一个变量绑定。`};
  const binding=variables[0];
  if(!isObject(binding)||!selectorEquals(binding.value_selector,L,'text'))return {ok:false,error:`template-transform 节点 ${C} 的唯一绑定必须严格引用 [${L}, "text"]。`};
  const name=binding.variable;
  if(typeof name!=='string'||!/^[A-Za-z_][A-Za-z0-9_]*$/.test(name))return {ok:false,error:`template-transform 节点 ${C} 的变量名不是简单标识符，不能安全保留原模板。`};
  const template=config.template;
  if(typeof template!=='string')return {ok:false,error:`template-transform 节点 ${C} 缺少文字模板。`};
  const kind=templateTransformKind(name,template);
  if(!kind)return {ok:false,error:`template-transform 节点 ${C} 的模板不是简单原样转发或严格单次 trim（仅允许 {{ ${name} }} 或 {{ ${name} | trim }}，花括号外不得有任何文字或空白），请手工核查。`};
  return {ok:true,type:'template-transform',template,trim:kind==='trim'};
 }
 return {ok:false,error:`下游节点 ${C} 类型为 ${node.type}，仅支持 answer、end 或简单原样转发/严格单次 trim 的 template-transform。`};
}

const isIdChar=(char:string)=>/[A-Za-z0-9_-]/.test(char);
const isFieldChar=(char:string)=>/[A-Za-z0-9_]/.test(char);
function interpolationLlmField(value:string,L:string):string|null{
 const prefix=L+'.';
 let cursor=0;
 while(cursor<value.length){
  const open=value.indexOf('{{',cursor);
  if(open<0)return null;
  const close=value.indexOf('}}',open+2);
  if(close<0)return null;
  const inner=value.slice(open+2,close);
  let pos=inner.indexOf(prefix);
  while(pos>=0){
   const before=pos>0?inner[pos-1]:'';
   if(!before||!isIdChar(before)){
    const rest=inner.slice(pos+prefix.length);
    let end=0;
    while(end<rest.length&&isFieldChar(rest[end]))end++;
    return rest.slice(0,end);
   }
   pos=inner.indexOf(prefix,pos+1);
  }
  cursor=close+2;
 }
 return null;
}

function checkLlmTextElsewhere(
 parsed:JsonObject,L:string,consumerType:RetrievalSplitConsumerType,cIndex:number,
):{ok:true}|{ok:false;error:string}{
 const allowedSelectorPath:JsonPathSegment[]=consumerType==='end'
  ?['nodes',cIndex,'config','outputs',0,'value_selector']
  :['nodes',cIndex,'config','variables',0,'value_selector'];
 const allowedAnswerPath:JsonPathSegment[]=['nodes',cIndex,'config','answer'];
 const samePath=(a:JsonPathSegment[],b:JsonPathSegment[])=>a.length===b.length&&a.every((part,index)=>part===b[index]);
 let found:string|null=null;
 const walk=(value:unknown,path:JsonPathSegment[])=>{
  if(found)return;
  if(Array.isArray(value)){
   if(value.length>=2&&value[0]===L){
    const field=typeof value[1]==='string'?value[1]:'?';
    const allowed=value.length===2&&value[1]==='text'&&consumerType!=='answer'&&samePath(path,allowedSelectorPath);
    if(!allowed){found=`选择器 ${pathText(path)}（${L}.${field}）`;return;}
   }
   for(let index=0;index<value.length;index++){walk(value[index],[...path,index]);if(found)return;}
   return;
  }
  if(typeof value==='string'){
   const field=interpolationLlmField(value,L);
   if(field!==null){
    const allowed=consumerType==='answer'&&field==='text'&&samePath(path,allowedAnswerPath);
    if(!allowed){found=`文字插值 ${pathText(path)}（${L}.${field||'?'}）`;return;}
   }
   return;
  }
  if(isObject(value)){
   for(const key of Object.keys(value)){walk(value[key],[...path,key]);if(found)return;}
  }
 };
 walk(parsed,[]);
 if(found)return {ok:false,error:`回答节点 ${L} 的输出仍被其它位置使用（${found}），不能安全分流，请手工核查。`};
 return {ok:true};
}

function collectCandidates(ctx:Context):{candidates:RetrievalSplitCandidate[];blocked:RetrievalSplitBlocked[]}{
 const candidates:RetrievalSplitCandidate[]=[],blocked:RetrievalSplitBlocked[]=[];
 const pushBlocked=(source:string,error:string)=>{
  if(blocked.length>=MAX_RETRIEVAL_SPLIT_BLOCKED)return;
  blocked.push({source,error});
 };
 for(const id of ctx.order){
  const node=ctx.nodes.get(id)!;
  if(node.type!=='knowledge-retrieval')continue;
  const outR=ctx.outgoing.get(id)??[];
  if(!outR.some(edge=>ctx.nodes.get(edge.target)?.type==='llm'))continue;
  if(outR.length!==1){pushBlocked(id,`知识检索 ${panelIdentifier(id)} 有多条出边，无法安全确定唯一分流路径。`);continue;}
  const e1=outR[0];
  if(e1.handle!=='source'){pushBlocked(id,`知识检索 ${panelIdentifier(id)} 的出边不是普通 source 出口。`);continue;}
  const L=e1.target,llmNode=ctx.nodes.get(L)!;
  if((ctx.incoming.get(L)??[]).length!==1){pushBlocked(id,`回答节点 ${panelIdentifier(L)} 有多条入边，无法安全分流。`);continue;}
  const llmConfig=llmNode.raw.config;
  if(!isObject(llmConfig)||!selectorEquals(llmConfig.context_variable_selector,id,'result')){
   pushBlocked(id,`回答节点 ${panelIdentifier(L)} 的 context_variable_selector 必须严格为 [${panelIdentifier(id)}, "result"]，不能安全分流。`);
   continue;
  }
  const outL=ctx.outgoing.get(L)??[];
  if(outL.length!==1){pushBlocked(id,`回答节点 ${panelIdentifier(L)} 的出边不唯一或不存在，无法安全确定下游消费者。`);continue;}
  const e2=outL[0];
  if(e2.handle!=='source'){pushBlocked(id,`回答节点 ${panelIdentifier(L)} 的出边不是普通 source 出口。`);continue;}
  const C=e2.target;
  if(C===id||C===L){pushBlocked(id,`下游节点 ${panelIdentifier(C)} 与检索或回答节点相同，不能安全分流。`);continue;}
  const incomingC=ctx.incoming.get(C)??[];
  if(incomingC.length!==1||incomingC[0].source!==L){pushBlocked(id,`下游节点 ${panelIdentifier(C)} 有多条入边，无法安全替换其唯一引用。`);continue;}
  const consumerNode=ctx.nodes.get(C)!;
  const consumer=validateConsumer(L,C,consumerNode);
  if(!consumer.ok){pushBlocked(id,consumer.error);continue;}
  const usage=checkLlmTextElsewhere(ctx.parsed,L,consumer.type,consumerNode.index);
  if(!usage.ok){pushBlocked(id,usage.error);continue;}
  candidates.push({
   key:JSON.stringify([id,L,C]),
   source:id,sourceTitle:node.title,
   llm:L,llmTitle:llmNode.title,
   consumer:C,consumerTitle:consumerNode.title,
   consumerType:consumer.type,
   oldEdges:[
    {source:id,source_handle:e1.handle,target:L},
    {source:L,source_handle:e2.handle,target:C},
   ],
   consumerTemplate:consumer.type==='template-transform'?consumer.template:null,
   consumerTrim:consumer.trim,
  });
 }
 return {candidates,blocked};
}

export function analyzeRetrievalSplits(text:string,appType?:string):RetrievalSplitAnalysis{
 const built=buildContext(text,appType);
 if(!built.ok){
  const supported=appType==='workflow'||appType==='advanced-chat';
  return {ok:false,error:built.error,limited:built.limited===true,relevant:supported&&potentialRelevant(text),candidates:[],blocked:[],rootNodeCount:0};
 }
 const collected=collectCandidates(built.ctx);
 return {
  ok:true,error:'',limited:false,
  relevant:collected.candidates.length>0||collected.blocked.length>0,
  candidates:collected.candidates,blocked:collected.blocked,
  rootNodeCount:built.ctx.order.length,
 };
}

function hasLoneSurrogate(value:string):boolean{
 for(let index=0;index<value.length;index++){
  const code=value.charCodeAt(index);
  if(code>=0xd800&&code<=0xdbff){
   const next=value.charCodeAt(index+1);
   if(next>=0xdc00&&next<=0xdfff){index++;continue}
   return true;
  }
  if(code>=0xdc00&&code<=0xdfff)return true;
 }
 return false;
}

function hasStrippedEdgeWhitespace(reply:string):boolean{
 const chars=Array.from(reply);
 if(chars.length===0)return false;
 const isWhitespace=(char:string)=>{
  const cp=char.codePointAt(0)!;
  return (cp>=0x0009&&cp<=0x000d)||(cp>=0x001c&&cp<=0x001f)||cp===0x0020||cp===0x0085
   ||cp===0x00a0||cp===0x1680||(cp>=0x2000&&cp<=0x200a)||cp===0x2028||cp===0x2029
   ||cp===0x202f||cp===0x205f||cp===0x3000||cp===0xfeff;
 };
 return isWhitespace(chars[0])||isWhitespace(chars[chars.length-1]);
}

function validateReply(reply:string):string|null{
 if(hasLoneSurrogate(reply))return '固定回复不能包含孤立代理项（无效 Unicode 字符）。';
 const count=Array.from(reply).length;
 if(count<1||count>MAX_RETRIEVAL_REPLY_LENGTH)return `固定回复需为 1—${MAX_RETRIEVAL_REPLY_LENGTH} 字（当前 ${count} 字）。`;
 if(/[\u0000-\u001f\u007f-\u009f]/.test(reply))return '固定回复不能包含控制字符或换行。';
 if(!reply.trim())return '固定回复不能为空或仅空白。';
 if(/[{}]/.test(reply)||/<%|%>/.test(reply))return '固定回复不能包含花括号或模板/表达式注入字符。';
 return null;
}

function collectReservedSplitIds(root:unknown,taken:Set<string>):void{
 const scanString=(value:string)=>{
  const pattern=/(?:rs_collect|rs_check|rs_merge|rs_nohit)(?:_\d+)?/g;
  const matches=value.match(pattern);
  if(!matches)return;
  for(const match of matches)taken.add(match);
 };
 const walk=(value:unknown)=>{
  if(typeof value==='string'){scanString(value);return}
  if(Array.isArray(value)){for(const item of value)walk(item);return}
  if(isObject(value)){
   for(const key of Object.keys(value)){scanString(key);walk(value[key])}
  }
 };
 walk(root);
}

function allocateId(base:string,taken:Set<string>):string{
 for(let index=1;index<100000;index++){
  const suffix=index===1?'':`_${index}`;
  const candidate=base.slice(0,64-suffix.length)+suffix;
  if(LEGAL_NODE_ID.test(candidate)&&!taken.has(candidate))return candidate;
 }
 throw new Error('无法分配新节点 id');
}

type TextEdit={start:number;end:number;text:string};
type PropertySpan={valueStart:number;valueEnd:number};
function tokenEdit(text:string,span:PropertySpan,expected:string,next:string,label:string):TextEdit{
 const raw=text.slice(span.valueStart,span.valueEnd);
 let decoded:unknown;
 try{decoded=JSON.parse(raw)}catch{throw new Error(`${label} 原文无法解析，未修改。`)}
 if(decoded!==expected||raw[0]!=='"')throw new Error(`${label} 与结构分析不一致，未修改。`);
 return {start:span.valueStart,end:span.valueEnd,text:JSON.stringify(next)};
}
function selectorTokenEdits(
 text:string,span:PropertySpan,expectedFirst:string,expectedSecond:string,nextFirst:string,nextSecond:string,label:string,
):TextEdit[]{
 const start=span.valueStart,end=span.valueEnd;
 const fail=(message:string):never=>{throw new Error(`${label} ${message}，未修改。`)};
 const isWs=(char:string)=>char===' '||char==='\t'||char==='\n'||char==='\r';
 const skipWs=(pos:number)=>{while(pos<end&&isWs(text[pos]))pos++;return pos};
 const readStringToken=(pos:number):{start:number;end:number;raw:string}=>{
  if(text[pos]!=='"')fail('不是预期数组');
  let cursor=pos+1;
  while(cursor<end){
   if(text[cursor]==='\\'){cursor+=2;continue}
   if(text[cursor]==='"')return {start:pos,end:cursor+1,raw:text.slice(pos,cursor+1)};
   cursor++;
  }
  return fail('字符串未闭合');
 };
 if(text[start]!=='[')fail('不是预期数组');
 let cursor=skipWs(start+1);
 const first=readStringToken(cursor);
 cursor=skipWs(first.end);
 if(text[cursor]!==',')fail('不是两元素数组');
 cursor=skipWs(cursor+1);
 const second=readStringToken(cursor);
 cursor=skipWs(second.end);
 if(text[cursor]!==']'||cursor+1!==end)fail('包含额外内容');
 let decodedFirst:unknown=null,decodedSecond:unknown=null;
 try{decodedFirst=JSON.parse(first.raw);decodedSecond=JSON.parse(second.raw)}catch{fail('元素无法解析')}
 if(decodedFirst!==expectedFirst||decodedSecond!==expectedSecond)fail('引用与结构分析不一致');
 return [
  {start:first.start,end:first.end,text:JSON.stringify(nextFirst)},
  {start:second.start,end:second.end,text:JSON.stringify(nextSecond)},
 ];
}
const sameJson=(a:unknown,b:unknown)=>JSON.stringify(a)===JSON.stringify(b);

export function planRetrievalSplit(text:string,choice:RetrievalSplitChoice|null|undefined):RetrievalSplitPlanResult{
 const fail=(error:string):RetrievalSplitPlanResult=>({ok:false,error});
 if(!isObject(choice))return fail('空检索分流参数不完整或无效。');
 const appType=choice.appType,source=choice.source,reply=choice.reply;
 if(typeof appType!=='string'||!appType||typeof source!=='string'||!source||typeof reply!=='string')return fail('空检索分流参数不完整或无效。');
 const built=buildContext(text,appType);
 if(!built.ok)return fail(built.error);
 const ctx=built.ctx;
 const collected=collectCandidates(ctx);
 const candidate=collected.candidates.find(item=>item.key===source)??collected.candidates.find(item=>item.source===source);
 if(!candidate){
  const blocked=collected.blocked.find(item=>item.source===source);
  return fail(blocked?blocked.error:'所选知识检索分支不存在或不满足安全分流条件，可能已变化。');
 }
 if(candidate.consumerTrim&&hasStrippedEdgeWhitespace(reply))return fail('下游 template-transform 模板含 trim，会去除首尾空白；固定回复首尾不能包含会被 Python str.strip()/JS trim 去除的空白（如全角空格、BOM 等），否则空结果原文会被改变。请手工确认，本面板不会隐式 trim。');
 const replyError=validateReply(reply);
 if(replyError)return fail(replyError);
 const edge1=(ctx.outgoing.get(candidate.source)??[]).find(edge=>edge.target===candidate.llm);
 const edge2=(ctx.outgoing.get(candidate.llm)??[]).find(edge=>edge.target===candidate.consumer);
 const consumerNode=ctx.nodes.get(candidate.consumer)!;
 if(!edge1||!edge2)return fail('分支连线已变化，请重新核对。');
 const paths:JsonPathSegment[][]=[['nodes'],['edges'],['edges',edge1.index],['edges',edge2.index]];
 if(candidate.consumerType==='answer')paths.push(['nodes',consumerNode.index,'config']);
 else if(candidate.consumerType==='end')paths.push(['nodes',consumerNode.index,'config','outputs',0]);
 else paths.push(['nodes',consumerNode.index,'config','variables',0]);
 const scanned=scanJsonPaths(text,paths);
 if(!scanned.ok)return fail(scanned.error);
 const locations=scanned.locations;
 let collectId='',checkId='',noHitId='',mergeId='';
 try{
  const taken=new Set(ctx.order);
  collectReservedSplitIds(ctx.parsed,taken);
  collectId=allocateId('rs_collect',taken);taken.add(collectId);
  checkId=allocateId('rs_check',taken);taken.add(checkId);
  noHitId=allocateId('rs_nohit',taken);taken.add(noHitId);
  mergeId=allocateId('rs_merge',taken);taken.add(mergeId);
 }catch(error){
  return fail(error instanceof Error?error.message:'无法分配新节点 id。');
 }
 const collectNode={
  id:collectId,type:'code',
  config:{
   code_language:'python3',code:COLLECT_CODE,
   variables:[{variable:'documents',value_selector:[candidate.source,'result']}],
   outputs:{has_result:{type:'boolean'}},
  },
 };
 const checkNode={
  id:checkId,type:'if-else',
  config:{cases:[{case_id:'has_result',logical_operator:'and',conditions:[
   {variable_selector:[collectId,'has_result'],varType:'boolean',comparison_operator:'is',value:true},
  ]}]},
 };
 const noHitNode={id:noHitId,type:'template-transform',config:{template:reply,variables:[]}};
 const mergeNode={
  id:mergeId,type:'variable-aggregator',
  config:{variables:[[candidate.llm,'text'],[noHitId,'output']],output_type:'string',selection_mode:'first_available'},
 };
 const addedNodes=[collectNode,checkNode,noHitNode,mergeNode];
 const appendedEdges:RetrievalSplitEdge[]=[
  {source:collectId,target:checkId},
  {source:checkId,source_handle:'has_result',target:candidate.llm},
  {source:checkId,source_handle:'false',target:noHitId},
  {source:candidate.llm,target:mergeId},
  {source:noHitId,target:mergeId},
 ];
 const newEdges:RetrievalSplitEdge[]=[
  {source:candidate.source,source_handle:'source',target:collectId},
  {source:collectId,source_handle:'source',target:checkId},
  {source:checkId,source_handle:'has_result',target:candidate.llm},
  {source:checkId,source_handle:'false',target:noHitId},
  {source:candidate.llm,source_handle:'source',target:mergeId},
  {source:noHitId,source_handle:'source',target:mergeId},
  {source:mergeId,source_handle:'source',target:candidate.consumer},
 ];
 let edits:TextEdit[]=[];
 try{
  const edge1Span=locations.get(jsonPathKey(['edges',edge1.index]));
  const edge2Span=locations.get(jsonPathKey(['edges',edge2.index]));
  if(!edge1Span||edge1Span.kind!=='object'||!edge1Span.props.get('source')||!edge1Span.props.get('target'))throw new Error('第一条旧边原文位置失效，未修改。');
  if(!edge2Span||edge2Span.kind!=='object'||!edge2Span.props.get('source')||!edge2Span.props.get('target'))throw new Error('第二条旧边原文位置失效，未修改。');
  edits=[
   tokenEdit(text,edge1Span.props.get('target')!,candidate.llm,collectId,'检索出边'),
   tokenEdit(text,edge2Span.props.get('source')!,candidate.llm,mergeId,'回答出边'),
  ];
  const configKey=jsonPathKey(['nodes',consumerNode.index,'config']);
  if(candidate.consumerType==='answer'){
   const configSpan=locations.get(configKey);
   if(!configSpan||configSpan.kind!=='object'||!configSpan.props.get('answer'))throw new Error('answer 引用原文位置失效，未修改。');
   edits.push(tokenEdit(text,configSpan.props.get('answer')!,`{{#${candidate.llm}.text#}}`,`{{#${mergeId}.output#}}`,'answer 引用'));
  }else if(candidate.consumerType==='end'){
   const outputSpan=locations.get(jsonPathKey(['nodes',consumerNode.index,'config','outputs',0]));
   if(!outputSpan||outputSpan.kind!=='object'||!outputSpan.props.get('value_selector'))throw new Error('end 引用原文位置失效，未修改。');
   edits.push(...selectorTokenEdits(text,outputSpan.props.get('value_selector')!,candidate.llm,'text',mergeId,'output','end 引用'));
  }else{
   const bindingSpan=locations.get(jsonPathKey(['nodes',consumerNode.index,'config','variables',0]));
   if(!bindingSpan||bindingSpan.kind!=='object'||!bindingSpan.props.get('value_selector'))throw new Error('template-transform 引用原文位置失效，未修改。');
   edits.push(...selectorTokenEdits(text,bindingSpan.props.get('value_selector')!,candidate.llm,'text',mergeId,'output','template-transform 引用'));
  }
  const nodesSpan=locations.get(jsonPathKey(['nodes']));
  const edgesSpan=locations.get(jsonPathKey(['edges']));
  if(!nodesSpan||nodesSpan.kind!=='array'||!edgesSpan||edgesSpan.kind!=='array')throw new Error('根层数组原文位置失效，未修改。');
  const nodesInsert:TextEdit={start:nodesSpan.insertAt,end:nodesSpan.insertAt,text:(nodesSpan.empty?'':',')+addedNodes.map(node=>JSON.stringify(node)).join(',')};
  const edgesInsert:TextEdit={start:edgesSpan.insertAt,end:edgesSpan.insertAt,text:(edgesSpan.empty?'':',')+appendedEdges.map(edge=>JSON.stringify(edge)).join(',')};
  edits.push(nodesInsert,edgesInsert);
 }catch(error){
  return fail(error instanceof Error?error.message:'读取原文位置失败，未修改。');
 }
 const ordered=[...edits].sort((a,b)=>a.start-b.start||a.end-b.end);
 for(let index=1;index<ordered.length;index++){
  if(ordered[index].start<ordered[index-1].end)return fail('编辑范围重叠，未修改草稿。');
 }
 let newText=text;
 try{
  for(const edit of [...edits].sort((a,b)=>b.start-a.start||b.end-a.end)){
   if(edit.start<0||edit.end>text.length||edit.start>edit.end)throw new Error('编辑范围无效，未修改草稿。');
   newText=newText.slice(0,edit.start)+edit.text+newText.slice(edit.end);
  }
 }catch(error){
  return fail(error instanceof Error?error.message:'编辑失败，未修改草稿。');
 }
 if(newText.length>MAX_RETRIEVAL_SPLIT_TEXT)return fail('修改后草稿超过大小上限，未修改。');
 const verified=buildContext(newText,appType);
 if(!verified.ok)return fail(`修改后结构校验失败，未修改草稿（${verified.error}）`);
 const newCtx=verified.ctx;
 if(newCtx.order.length!==ctx.order.length+4||newCtx.edges.length!==ctx.edges.length+5)return fail('修改后节点或边数量校验失败，未修改草稿。');
 try{
  const parsedNewNodes=newCtx.parsed.nodes as unknown[];
  const parsedNewEdges=newCtx.parsed.edges as unknown[];
  for(let index=0;index<ctx.order.length;index++){
   if(index===consumerNode.index)continue;
   if(!sameJson(parsedNewNodes[index],(ctx.parsed.nodes as unknown[])[index]))return fail('修改后校验失败：既有节点发生变化，未修改草稿。');
  }
  for(const added of addedNodes){
   const node=newCtx.nodes.get(added.id);
   if(!node||!sameJson(node.raw,added))return fail('修改后校验失败：新增节点不匹配，未修改草稿。');
  }
  const oldEdgeCount=ctx.edges.length;
  for(let index=0;index<appendedEdges.length;index++){
   if(!sameJson(parsedNewEdges[oldEdgeCount+index],appendedEdges[index]))return fail('修改后校验失败：新增边不匹配，未修改草稿。');
  }
  const expectedEdge1={...edge1.raw,target:collectId};
  const expectedEdge2={...edge2.raw,source:mergeId};
  for(let index=0;index<oldEdgeCount;index++){
   const expected=index===edge1.index?expectedEdge1:index===edge2.index?expectedEdge2:(ctx.parsed.edges as unknown[])[index];
   if(!sameJson(parsedNewEdges[index],expected))return fail('修改后校验失败：既有边发生变化，未修改草稿。');
  }
  const newEdge1=(newCtx.outgoing.get(candidate.source)??[]).find(edge=>edge.target===collectId&&edge.handle==='source');
  const newEdge2=(newCtx.outgoing.get(mergeId)??[]).find(edge=>edge.target===candidate.consumer&&edge.handle==='source');
  if(!newEdge1||!newEdge2)return fail('修改后校验失败：连线不匹配，未修改草稿。');
  const checkHas=(newCtx.outgoing.get(checkId)??[]).find(edge=>edge.handle==='has_result'&&edge.target===candidate.llm);
  const checkFalse=(newCtx.outgoing.get(checkId)??[]).find(edge=>edge.handle==='false'&&edge.target===noHitId);
  const llmToMerge=(newCtx.outgoing.get(candidate.llm)??[]).find(edge=>edge.handle==='source'&&edge.target===mergeId);
  const noHitToMerge=(newCtx.outgoing.get(noHitId)??[]).find(edge=>edge.handle==='source'&&edge.target===mergeId);
  if(!checkHas||!checkFalse||!llmToMerge||!noHitToMerge)return fail('修改后校验失败：分流连线不完整，未修改草稿。');
  if((newCtx.outgoing.get(candidate.source)??[]).some(edge=>edge.target===candidate.llm))return fail('修改后校验失败：旧检索出边仍存在，未修改草稿。');
  if((newCtx.outgoing.get(candidate.llm)??[]).some(edge=>edge.target===candidate.consumer))return fail('修改后校验失败：旧回答出边仍存在，未修改草稿。');
  const oldConsumer=consumerNode.raw;
  const newConsumer=newCtx.nodes.get(candidate.consumer)!.raw;
  const oldConfig=oldConsumer.config as JsonObject,newConfig=newConsumer.config as JsonObject;
  if(candidate.consumerType==='answer'){
   if(!sameJson(newConfig,{...oldConfig,answer:`{{#${mergeId}.output#}}`}))return fail('修改后校验失败：answer 引用未更新，未修改草稿。');
  }else if(candidate.consumerType==='end'){
   const outputs=newConfig.outputs;
   const oldOutputs=oldConfig.outputs;
   if(!Array.isArray(outputs)||outputs.length!==1||!Array.isArray(oldOutputs)||!isObject(outputs[0])||!isObject(oldOutputs[0]))return fail('修改后校验失败：end 引用未更新，未修改草稿。');
   if(!sameJson(newConfig,{...oldConfig,outputs:[{...oldOutputs[0],value_selector:[mergeId,'output']}]}))return fail('修改后校验失败：end 引用未更新，未修改草稿。');
  }else{
   const variables=newConfig.variables;
   const oldVariables=oldConfig.variables;
   if(!Array.isArray(variables)||variables.length!==1||!Array.isArray(oldVariables)||!isObject(variables[0])||!isObject(oldVariables[0]))return fail('修改后校验失败：template-transform 引用未更新，未修改草稿。');
   if(!sameJson(newConfig,{...oldConfig,variables:[{...oldVariables[0],value_selector:[mergeId,'output']}]}))return fail('修改后校验失败：template-transform 绑定或模板发生变化，未修改草稿。');
  }
 }catch{
  return fail('修改后校验失败，未修改草稿。');
 }
 const warnings=candidate.consumerType==='template-transform'
  ?[candidate.consumerTrim
    ?`下游 template-transform ${candidate.consumer} 的原模板 ${candidate.consumerTemplate} 保留不变，trim 仍会处理有结果与无命中两支：无命中固定回复也会经过 trim。为使空回复保持原文，固定回复首尾不能带空白（含全角空格、BOM 等）；本面板不会隐式 trim，请人工核对。`
    :`原模板仍会处理空结果回复：无命中固定回复会进入 template-transform ${candidate.consumer} 并按其原模板处理；这里只允许简单原样转发或严格单次 trim 模板，请人工核对。`]
  :[];
 return {
  ok:true,text:newText,key:candidate.key,
  source:candidate.source,llm:candidate.llm,consumer:candidate.consumer,consumerType:candidate.consumerType,
  oldEdges:candidate.oldEdges,newEdges,
  addedNodes:addedNodes.map(node=>({id:node.id,type:node.type})),
  reply,consumerTemplate:candidate.consumerTemplate,consumerTrim:candidate.consumerTrim,warnings,
 };
}
