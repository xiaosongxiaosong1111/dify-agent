export const MISSING_BRANCH_MAX_TEXT=2_000_000;
export const MAX_PANEL_ROOT_NODES=500;
export const MAX_PANEL_EDGES=2000;
export const MAX_PANEL_DECLARED_EXITS=2000;
export const MAX_PANEL_MISSING_EXITS=60;
export const MAX_PANEL_MISSING_TARGET_PAIRS=5000;
export const MAX_PANEL_ID_LENGTH=64;
export const MAX_PANEL_TITLE_LENGTH=40;
const MAX_DEPTH=128,MAX_CONTAINER_DEPTH=16;
const ENTRY_TYPES=new Set(['start','trigger-schedule']);
type JsonObject=Record<string,unknown>;
const object=(value:unknown):value is JsonObject=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const clampText=(value:string,max:number)=>value.length>max?value.slice(0,max-1)+'…':value;
export function panelIdentifier(value:string):string{return clampText(value,MAX_PANEL_ID_LENGTH)}
export function panelTitle(value:string):string{return clampText(value,MAX_PANEL_TITLE_LENGTH)}

export type MissingBranchTarget={id:string;title:string;type:string;unreachable:boolean};
export type MissingBranchCandidate={source:string;sourceTitle:string;handle:string;kind:'case'|'false';label:string;targets:MissingBranchTarget[]};
export type ExtractionRouteStep={source:string;target:string;handle:string};
export type ExtractionRouteWarning={
 extractorId:string;guardId:string;successCaseId:string;
 condition:{variable_selector:[string,string];varType:'number';comparison_operator:'=';value:'1'};
 falseExit:ExtractionRouteStep;
 knowledgeNodeId:string;
 samplePath:ExtractionRouteStep[];
 pathText:string;pathTotalSteps:number;pathTruncated:boolean;
 reachability:'only_failure_exit'|'alternative_path';
 reachabilityLabel:'仅经此失败出口可达'|'另有路径可达';
};
export type TemplateSharingWarning={
 extractorId:string;guardId:string;successCaseId:string;
 condition:{variable_selector:[string,string];varType:'number';comparison_operator:'=';value:'1'};
 falseExit:ExtractionRouteStep;
 knowledgeNodeId:string;
 otherConditionId:string;otherHandle:string;
 templateNodeId:string;
 samplePath:ExtractionRouteStep[];
 pathText:string;pathTotalSteps:number;pathTruncated:boolean;
};
export type MissingBranchAnalysis={
 ok:boolean;error:string;limited:boolean;candidates:MissingBranchCandidate[];
 entry:string|null;rootNodeCount:number;
 warnings:ExtractionRouteWarning[];warningNote:string;
 templateWarnings:TemplateSharingWarning[];templateWarningNote:string;
};
export type MissingBranchDraft={taskId:string;revision:number;sourceText:string;text:string};
export type MissingBranchChoice={source:string;handle:string;target:string;appType?:string};
export type MissingEdge={source:string;source_handle:string;target:string};
export type MissingEdgeResult=
 |{ok:true;text:string;edge:MissingEdge;newlyReachable:number|null;sourceWasUnreachable:boolean;warnings:ExtractionRouteWarning[];warningNote:string;templateWarnings:TemplateSharingWarning[];templateWarningNote:string}
 |{ok:false;error:string};
export const MAX_EXTRACTION_WARNINGS=12;
export const MAX_EXTRACTION_PATH_STEPS=12;
export const MAX_TEMPLATE_SHARING_WARNINGS=12;
export const MAX_TEMPLATE_SHARING_PATH_STEPS=12;

type EdgesSpan={start:number;insertAt:number;empty:boolean};
type ScanResult={ok:true;edges:EdgesSpan}|{ok:false;error:string};
export type JsonPathSegment=string|number;
export type JsonPropertySpan={valueStart:number;valueEnd:number};
export type JsonObjectSpan={kind:'object';start:number;end:number;empty:boolean;insertAt:number;props:Map<string,JsonPropertySpan>};
export type JsonArraySpan={kind:'array';start:number;end:number;empty:boolean;insertAt:number};
export type JsonValueSpan=JsonObjectSpan|JsonArraySpan;
export type JsonPathScanResult={ok:true;locations:Map<string,JsonValueSpan>}|{ok:false;error:string;limited?:boolean};
export const jsonPathKey=(path:JsonPathSegment[])=>JSON.stringify(path);

export function scanJsonPaths(text:string,paths:JsonPathSegment[][]):JsonPathScanResult{
 if(text.length>MISSING_BRANCH_MAX_TEXT)return {ok:false,limited:true,error:'文本超过面板扫描上限，请用高级 JSON 编辑并由后台检查。'};
 const len=text.length,isWs=(c:string)=>c===' '||c==='\t'||c==='\n'||c==='\r';
 const skipWs=(pos:number)=>{while(pos<len&&isWs(text[pos]))pos++;return pos};
 const fail=(message:string):never=>{throw new Error(message)};
 const readString=(pos:number):number=>{
  if(text[pos]!=='"')fail('字符串起点无效');
  let j=pos+1;
  while(j<len){
   const c=text[j];
   if(c==='\\'){j+=2;continue}
   if(c==='"')return j+1;
   j++;
  }
  return fail('字符串未闭合');
 };
 const decodeKey=(raw:string):string=>{
  try{const value:unknown=JSON.parse(raw);if(typeof value==='string')return value}catch{}
  return fail('对象键无法解析');
 };
 const requested=new Set<string>(),prefixes=new Set<string>();
 for(const path of paths){
  requested.add(jsonPathKey(path));
  for(let i=0;i<=path.length;i++)prefixes.add(jsonPathKey(path.slice(0,i)));
 }
 const trackPaths=requested.size>0,locations=new Map<string,JsonValueSpan>();
 function parseObject(pos:number,depth:number,path:JsonPathSegment[]|null):number{
  const start=pos,keyPath=path?jsonPathKey(path):null,record=!!keyPath&&requested.has(keyPath);
  const props=record?new Map<string,JsonPropertySpan>():null;
  let j=skipWs(pos+1);
  if(text[j]==='}'){
   const end=j+1;
   if(record&&keyPath)locations.set(keyPath,{kind:'object',start,end,empty:true,insertAt:start+1,props:props!});
   return end;
  }
  const seen=new Set<string>();
  let lastValueEnd=-1;
  while(true){
   j=skipWs(j);
   if(text[j]!=='"')fail('对象键必须是字符串');
   const keyEnd=readString(j),key=decodeKey(text.slice(j,keyEnd));
   if(seen.has(key))fail(`存在重复键：${key.length>32?key.slice(0,32)+'…':key}`);
   seen.add(key);
   j=skipWs(keyEnd);
   if(text[j]!==':')fail('对象缺少冒号');
   const valueStart=skipWs(j+1);
   let childPath:JsonPathSegment[]|null=null;
   if(path){
    const candidate=[...path,key];
    if(prefixes.has(jsonPathKey(candidate)))childPath=candidate;
   }
   lastValueEnd=parseValue(valueStart,depth+1,childPath);
   if(props)props.set(key,{valueStart,valueEnd:lastValueEnd});
   j=skipWs(lastValueEnd);
   if(text[j]===','){j++;continue}
   if(text[j]==='}'){
    const end=j+1;
    if(record&&keyPath)locations.set(keyPath,{kind:'object',start,end,empty:false,insertAt:lastValueEnd,props:props!});
    return end;
   }
   fail('对象未正确结束');
  }
  return fail('对象未正确结束');
 }
 function parseArray(pos:number,depth:number,path:JsonPathSegment[]|null):number{
  const start=pos,keyPath=path?jsonPathKey(path):null,record=!!keyPath&&requested.has(keyPath);
  let j=skipWs(pos+1);
  if(text[j]===']'){
   const end=j+1;
   if(record&&keyPath)locations.set(keyPath,{kind:'array',start,end,empty:true,insertAt:start+1});
   return end;
  }
  let index=0,lastEnd=-1;
  while(true){
   j=skipWs(j);
   let childPath:JsonPathSegment[]|null=null;
   if(path){
    const candidate=[...path,index];
    if(prefixes.has(jsonPathKey(candidate)))childPath=candidate;
   }
   lastEnd=parseValue(j,depth+1,childPath);
   index++;
   j=skipWs(lastEnd);
   if(text[j]===','){j++;continue}
   if(text[j]===']'){
    const end=j+1;
    if(record&&keyPath)locations.set(keyPath,{kind:'array',start,end,empty:false,insertAt:lastEnd});
    return end;
   }
   fail('数组未正确结束');
  }
  return fail('数组未正确结束');
 }
 function parseValue(pos:number,depth:number,path:JsonPathSegment[]|null):number{
  if(depth>MAX_DEPTH)fail('JSON 嵌套超过限制');
  let j=skipWs(pos);
  if(j>=len)fail('JSON 提前结束');
  const c=text[j];
  if(c==='"')return readString(j);
  if(c==='{')return parseObject(j,depth,path);
  if(c==='[')return parseArray(j,depth,path);
  const start=j;
  while(j<len){const d=text[j];if(isWs(d)||d===','||d===']'||d==='}')break;j++}
  if(j===start)fail('JSON 值无效');
  return j;
 }
 try{
  const start=skipWs(0);
  if(text[start]!=='{')return {ok:false,error:'流程计划顶层必须是 JSON 对象。'};
  const end=parseValue(start,0,trackPaths?[]:null);
  if(skipWs(end)!==len)return {ok:false,error:'JSON 末尾存在多余内容。'};
  return {ok:true,locations};
 }catch(e){
  return {ok:false,error:e instanceof Error?e.message:'JSON 扫描失败。'};
 }
}

function scanPlanText(text:string):ScanResult{
 if(text.length>MISSING_BRANCH_MAX_TEXT)return {ok:false,error:'流程原文超过本面板扫描上限，未提供补接。'};
 const scanned=scanJsonPaths(text,[['edges']]);
 if(!scanned.ok)return {ok:false,error:scanned.error};
 const span=scanned.locations.get(jsonPathKey(['edges']));
 if(!span||span.kind!=='array')return {ok:false,error:'未找到根层 edges 数组。'};
 return {ok:true,edges:{start:span.start,insertAt:span.insertAt,empty:span.empty}};
}

type NodeInfo={id:string;type:string;title:string;raw:JsonObject};
type HandleResult={ok:true;value:string;explicit:boolean}|{ok:false;error:string};
type Context={
 text:string;scan:EdgesSpan;nodes:Map<string,NodeInfo>;order:string[];
 exitHandles:Map<string,string[]>;outgoing:Map<string,Map<string,number>>;
 adjacency:Map<string,string[]>;reverseAdjacency:Map<string,string[]>;
 links:Map<string,{target:string;handle:string}[]>;
 entry:string|null;reachable:Set<string>|null;edgeCount:number;
};
type ContextResult={ok:true;ctx:Context}|{ok:false;error:string;limited?:boolean};

function ifElseExits(raw:JsonObject):string[]|null{
 const config=raw.config;
 if(!object(config))return null;
 const cases=config.cases;
 if(!Array.isArray(cases)||cases.length===0)return null;
 const seen=new Set<string>(),ids:string[]=[];
 for(const item of cases){
  if(!object(item))return null;
  const caseId=item.case_id;
  if(typeof caseId!=='string'||!caseId||caseId==='false')return null;
  if(seen.has(caseId))return null;
  seen.add(caseId);
  ids.push(caseId);
 }
 ids.push('false');
 return ids;
}

function resolveHandle(edge:JsonObject,snake:string,camel:string,fallback:string):HandleResult{
 const hasSnake=Object.prototype.hasOwnProperty.call(edge,snake);
 const hasCamel=Object.prototype.hasOwnProperty.call(edge,camel);
 if(!hasSnake&&!hasCamel)return {ok:true,value:fallback,explicit:false};
 const values:unknown[]=[];
 if(hasSnake)values.push(edge[snake]);
 if(hasCamel)values.push(edge[camel]);
 for(const value of values)if(typeof value!=='string')return {ok:false,error:`${snake}/${camel} 必须是字符串`};
 if(values.length===2&&values[0]!==values[1])return {ok:false,error:`${snake} 与 ${camel} 不一致，存在歧义`};
 return {ok:true,value:values[0] as string,explicit:true};
}

function collectReachable(adjacency:Map<string,string[]>,starts:string[],extra?:{source:string;target:string}):Set<string>{
 const seen=new Set<string>(),stack=[...starts];
 while(stack.length){
  const current=stack.pop()!;
  if(seen.has(current))continue;
  seen.add(current);
  if(extra&&current===extra.source&&!seen.has(extra.target))stack.push(extra.target);
  for(const next of adjacency.get(current)||[])if(!seen.has(next))stack.push(next);
 }
 return seen;
}

function reachesSource(ctx:Context,source:string):Set<string>{
 const seen=new Set<string>(),stack=[source];
 while(stack.length){
  const current=stack.pop()!;
  if(seen.has(current))continue;
  seen.add(current);
  for(const previous of ctx.reverseAdjacency.get(current)||[])if(!seen.has(previous))stack.push(previous);
 }
 return seen;
}

function targetBlockReason(ctx:Context,source:string,target:string,cycleTargets:Set<string>):string|null{
 const node=ctx.nodes.get(target);
 if(!node)return '目标节点不存在或不是根层节点';
 if(ENTRY_TYPES.has(node.type))return '不能把分支指向入口节点';
 if(target===source)return '不能补接为自环';
 if(cycleTargets.has(target))return '加入后会形成有向环';
 return null;
}

function buildContext(text:string,appType?:string):ContextResult{
 if(appType!==undefined&&appType!=='workflow'&&appType!=='advanced-chat')return {ok:false,error:'仅支持 Workflow/Chatflow 根层草稿；Agent 不启用此面板。'};
 if(typeof text!=='string')return {ok:false,error:'流程原文无效。'};
 if(text.length>MISSING_BRANCH_MAX_TEXT)return {ok:false,error:'流程原文超过本面板扫描上限，未提供补接。'};
 let parsed:unknown;
 try{parsed=JSON.parse(text)}catch{return {ok:false,error:'流程计划不是有效 JSON，未提供补接。'}}
 if(!object(parsed))return {ok:false,error:'流程计划顶层必须是 JSON 对象。'};
 if(Array.isArray(parsed.nodes)&&parsed.nodes.length>MAX_PANEL_ROOT_NODES)return {ok:false,limited:true,error:`根层节点超过面板上限（${MAX_PANEL_ROOT_NODES} 个），请用高级 JSON 编辑并由后台检查。`};
 if(Array.isArray(parsed.edges)&&parsed.edges.length>MAX_PANEL_EDGES)return {ok:false,limited:true,error:`根层边超过面板上限（${MAX_PANEL_EDGES} 条），请用高级 JSON 编辑并由后台检查。`};
 const scanned=scanPlanText(text);
 if(!scanned.ok)return {ok:false,error:scanned.error};
 if(!Array.isArray(parsed.nodes)||parsed.nodes.length===0)return {ok:false,error:'根层 nodes 必须是非空数组。'};
 if(!Array.isArray(parsed.edges))return {ok:false,error:'根层 edges 必须是数组。'};

 const nodes=new Map<string,NodeInfo>(),order:string[]=[];
 for(let index=0;index<parsed.nodes.length;index++){
  const raw=parsed.nodes[index];
  if(!object(raw))return {ok:false,error:`nodes[${index}] 必须是对象。`};
  const id=raw.id;
  if(typeof id!=='string'||!id.trim())return {ok:false,error:`nodes[${index}].id 必须是非空字符串。`};
  if(nodes.has(id))return {ok:false,error:`节点 id 重复：${panelIdentifier(id)}`};
  const type=raw.type;
  if(typeof type!=='string'||!type)return {ok:false,error:`节点 ${panelIdentifier(id)} 的类型无效。`};
  const title=typeof raw.title==='string'&&raw.title.trim()?raw.title:id;
  nodes.set(id,{id,type,title,raw});
  order.push(id);
 }

 const nestedIds=new Set<string>();
 const stack:{node:unknown;depth:number}[]=[];
 for(const id of order){
  const raw=nodes.get(id)!.raw;
  if(raw.type!=='iteration'&&raw.type!=='loop')continue;
  const config=raw.config;
  if(!object(config))continue;
  if(Object.prototype.hasOwnProperty.call(config,'nodes')){
   if(!Array.isArray(config.nodes))return {ok:false,error:`容器 ${panelIdentifier(id)} 的 config.nodes 必须是数组。`};
   for(const child of config.nodes)stack.push({node:child,depth:1});
  }
 }
 while(stack.length){
  const {node,depth}=stack.pop()!;
  if(depth>MAX_CONTAINER_DEPTH)return {ok:false,error:'容器嵌套超过限制。'};
  if(!object(node))return {ok:false,error:'容器内部节点结构无效。'};
  const id=node.id;
  if(typeof id!=='string'||!id.trim())return {ok:false,error:'容器内部节点 id 无效。'};
  if(nodes.has(id)||nestedIds.has(id))return {ok:false,error:`容器内部节点 id 重复或与根层冲突：${panelIdentifier(id)}`};
  nestedIds.add(id);
  const config=node.config;
  if(object(config)&&Array.isArray(config.nodes))for(const child of config.nodes)stack.push({node:child,depth:depth+1});
 }

 const exitHandles=new Map<string,string[]>();
 let declaredTotal=0;
 for(const id of order){
  const node=nodes.get(id)!;
  if(node.type!=='if-else')continue;
  const exits=ifElseExits(node.raw);
  if(!exits)return {ok:false,error:`if-else ${panelIdentifier(id)} 的分支声明无效（需要非空且不等于 false 的唯一 case_id）。`};
  declaredTotal+=exits.length;
  if(declaredTotal>MAX_PANEL_DECLARED_EXITS)return {ok:false,limited:true,error:`已声明条件出口超过面板上限（${MAX_PANEL_DECLARED_EXITS} 个），请用高级 JSON 编辑并由后台检查。`};
  exitHandles.set(id,exits);
 }

 const rawEdges=parsed.edges,outgoing=new Map<string,Map<string,number>>();
 const adjacency=new Map<string,string[]>(),reverseAdjacency=new Map<string,string[]>(),links=new Map<string,{target:string;handle:string}[]>();
 for(const id of order){adjacency.set(id,[]);reverseAdjacency.set(id,[]);links.set(id,[])}
 const edgeKeys=new Set<string>();
 for(let index=0;index<rawEdges.length;index++){
  const edge=rawEdges[index];
  if(!object(edge))return {ok:false,error:`edges[${index}] 必须是对象。`};
  const source=edge.source,target=edge.target;
  if(typeof source!=='string'||typeof target!=='string')return {ok:false,error:`edges[${index}].source 和 target 必须是字符串。`};
  if(!nodes.has(source)||!nodes.has(target))return {ok:false,error:`edges[${index}] 引用了不存在或非根层的节点。`};
  const handleResult=resolveHandle(edge,'source_handle','sourceHandle','source');
  if(!handleResult.ok)return {ok:false,error:`edges[${index}]：${handleResult.error}。`};
  const targetHandleResult=resolveHandle(edge,'target_handle','targetHandle','target');
  if(!targetHandleResult.ok)return {ok:false,error:`edges[${index}]：${targetHandleResult.error}。`};
  if(targetHandleResult.value!=='target')return {ok:false,error:`edges[${index}].target_handle/targetHandle 必须是 target。`};
  const handle=handleResult.value,sourceNode=nodes.get(source)!;
  if(sourceNode.type==='if-else'){
   const exits=exitHandles.get(source)!;
   if(!exits.includes(handle))return {ok:false,error:`条件 ${panelIdentifier(source)} 的现有边使用了未声明出口「${panelIdentifier(handle)}」。`};
  }else if(sourceNode.type==='loop'){
   if(handle!=='source')return {ok:false,error:`循环 ${panelIdentifier(source)} 的现有边只能使用 source 出口。`};
  }else if(sourceNode.type==='question-classifier'||sourceNode.type==='human-input'){
   if(!handleResult.explicit)return {ok:false,error:`边 ${panelIdentifier(source)} -> ${panelIdentifier(target)} 必须明确写出分支出口。`};
  }else if(handle!=='source'){
   return {ok:false,error:`普通节点 ${panelIdentifier(source)} 的现有边只能使用 source 出口。`};
  }
  const edgeKey=JSON.stringify([source,handle,target]);
  if(edgeKeys.has(edgeKey))return {ok:false,error:`存在重复边：${panelIdentifier(source)} · ${panelIdentifier(handle)} -> ${panelIdentifier(target)}。`};
  edgeKeys.add(edgeKey);
  const sourceMap=outgoing.get(source)??new Map<string,number>();
  sourceMap.set(handle,(sourceMap.get(handle)??0)+1);
  outgoing.set(source,sourceMap);
  adjacency.get(source)!.push(target);
  reverseAdjacency.get(target)!.push(source);
  links.get(source)!.push({target,handle});
 }
 for(const [source,exits] of exitHandles){
  const sourceMap=outgoing.get(source);
  if(!sourceMap)continue;
  for(const handle of exits)if((sourceMap.get(handle)??0)>1)return {ok:false,error:`条件 ${panelIdentifier(source)} 的出口「${panelIdentifier(handle)}」存在多条现有边，请先人工核对。`};
 }
 const entryIds=order.filter(id=>ENTRY_TYPES.has(nodes.get(id)!.type));
 const entry=entryIds.length===1?entryIds[0]:null;
 const reachable=entry?collectReachable(adjacency,[entry]):null;
 return {ok:true,ctx:{text,scan:scanned.edges,nodes,order,exitHandles,outgoing,adjacency,reverseAdjacency,links,entry,reachable,edgeCount:rawEdges.length}};
}

type MissingExitInfo={source:string;handle:string;label:string};
function collectMissingExits(ctx:Context):{ok:true;missing:MissingExitInfo[]}|{ok:false;error:string;limited:boolean}{
 const missing:MissingExitInfo[]=[];
 for(const source of ctx.order){
  const node=ctx.nodes.get(source)!;
  if(node.type!=='if-else')continue;
  const exits=ctx.exitHandles.get(source)!,sourceMap=ctx.outgoing.get(source);
  for(const handle of exits){
   if((sourceMap?.get(handle)??0)>0)continue;
   const nextCount=missing.length+1;
   if(nextCount>MAX_PANEL_MISSING_EXITS)return {ok:false,limited:true,error:`缺失出口超过面板上限（${MAX_PANEL_MISSING_EXITS} 个），请用高级 JSON 编辑并由后台检查。`};
   if(nextCount*ctx.order.length>MAX_PANEL_MISSING_TARGET_PAIRS)return {ok:false,limited:true,error:`缺口与节点组合超过面板计算上限（${MAX_PANEL_MISSING_TARGET_PAIRS}），请用高级 JSON 编辑并由后台检查。`};
   const isFalse=handle==='false';
   const label=isFalse?'false 出口（无条件匹配时的兜底路径：未命中任一条件分支）':`声明分支 ${exits.indexOf(handle)+1} · case_id「${panelIdentifier(handle)}」`;
   missing.push({source,handle,label});
  }
 }
 return {ok:true,missing};
}

type GraphEdgeLink={source:string;target:string;handle:string};
function outgoingLinks(ctx:Context,source:string,extra?:GraphEdgeLink):{target:string;handle:string}[]{
 const base=ctx.links.get(source)||[];
 if(!extra||extra.source!==source)return base;
 return [...base,{target:extra.target,handle:extra.handle}];
}
function reachableFrom(ctx:Context,start:string,extra?:GraphEdgeLink,excluded?:GraphEdgeLink):Set<string>{
 const seen=new Set<string>();
 if(!ctx.nodes.has(start))return seen;
 seen.add(start);
 const queue=[start];
 for(let head=0;head<queue.length;head++){
  const source=queue[head];
  for(const link of outgoingLinks(ctx,source,extra)){
   if(excluded&&source===excluded.source&&link.target===excluded.target&&link.handle===excluded.handle)continue;
   if(!ctx.nodes.has(link.target)||seen.has(link.target))continue;
   seen.add(link.target);
   queue.push(link.target);
  }
 }
 return seen;
}
function findExtractionKnowledgeTargets(ctx:Context,start:string,extra?:GraphEdgeLink):{parent:Map<string,{prev:string|null;handle:string|null}>;knowledgeIds:string[]}|null{
 if(!ctx.nodes.has(start))return null;
 const parent=new Map<string,{prev:string|null;handle:string|null}>();
 parent.set(start,{prev:null,handle:null});
 const queue=[start],knowledgeIds:string[]=[];
 for(let head=0;head<queue.length;head++){
  const current=queue[head],node=ctx.nodes.get(current)!;
  if(node.type==='knowledge-retrieval')knowledgeIds.push(current);
  for(const link of outgoingLinks(ctx,current,extra)){
   if(!ctx.nodes.has(link.target)||parent.has(link.target))continue;
   parent.set(link.target,{prev:current,handle:link.handle});
   queue.push(link.target);
  }
 }
 return {parent,knowledgeIds};
}
function extractionPathTo(parent:Map<string,{prev:string|null;handle:string|null}>,target:string):ExtractionRouteStep[]{
 const reverse:ExtractionRouteStep[]=[];
 let cursor=target;
 while(true){
  const info=parent.get(cursor);
  if(!info||info.prev===null)break;
  reverse.push({source:info.prev,target:cursor,handle:info.handle!});
  cursor=info.prev;
 }
 reverse.reverse();
 return reverse;
}
function extractionGuardCase(ctx:Context,guardId:string,extractorId:string):{caseId:string}|null{
 const guard=ctx.nodes.get(guardId);
 if(!guard||guard.type!=='if-else')return null;
 const config=guard.raw.config;
 if(!object(config)||!Array.isArray(config.cases)||config.cases.length!==1)return null;
 const row=config.cases[0];
 if(!object(row)||row.logical_operator!=='and')return null;
 const conditions=row.conditions;
 if(!Array.isArray(conditions)||conditions.length!==1)return null;
 const condition=conditions[0];
 if(!object(condition))return null;
 const selector=condition.variable_selector;
 if(!Array.isArray(selector)||selector.length!==2||selector[0]!==extractorId||selector[1]!=='__is_success')return null;
 if(condition.varType!=='number'||condition.comparison_operator!=='='||condition.value!=='1')return null;
 const caseId=row.case_id;
 if(typeof caseId!=='string'||!caseId||caseId==='false')return null;
 return {caseId};
}
function formatExtractionPath(steps:ExtractionRouteStep[]):string{
 if(!steps.length)return '（无路径）';
 let text=panelIdentifier(steps[0].source);
 for(const step of steps)text+=step.handle==='source'?` → ${panelIdentifier(step.target)}`:` -[${panelIdentifier(step.handle)}]-> ${panelIdentifier(step.target)}`;
 return text;
}
function buildExtractionWarning(ctx:Context,extractorId:string,guardId:string,caseId:string,falseLink:GraphEdgeLink,extra?:GraphEdgeLink):ExtractionRouteWarning|null{
 const found=findExtractionKnowledgeTargets(ctx,falseLink.target,extra);
 if(!found||!found.knowledgeIds.length)return null;
 const reachableWithoutFalse=reachableFrom(ctx,ctx.entry!,extra,{source:falseLink.source,target:falseLink.target,handle:falseLink.handle});
 const knowledgeId=found.knowledgeIds.find(id=>!reachableWithoutFalse.has(id))??found.knowledgeIds[0];
 const steps=extractionPathTo(found.parent,knowledgeId);
 const first:ExtractionRouteStep={source:falseLink.source,target:falseLink.target,handle:falseLink.handle};
 const fullSteps=[first,...steps],pathTotalSteps=fullSteps.length;
 let samplePath=fullSteps,pathTruncated=false,pathText:string;
 if(fullSteps.length>MAX_EXTRACTION_PATH_STEPS){
  pathTruncated=true;
  const tailCount=Math.min(4,MAX_EXTRACTION_PATH_STEPS-1),headCount=MAX_EXTRACTION_PATH_STEPS-tailCount;
  const head=fullSteps.slice(0,headCount),tail=fullSteps.slice(fullSteps.length-tailCount);
  samplePath=[...head,...tail];
  const omitted=fullSteps.length-samplePath.length;
  const headText=formatExtractionPath(head);
  let tailText='';
  for(const step of tail)tailText+=step.handle==='source'?` → ${panelIdentifier(step.target)}`:` -[${panelIdentifier(step.handle)}]-> ${panelIdentifier(step.target)}`;
  pathText=`${headText} …（省略 ${omitted} 步）…${tailText}`;
 }else pathText=formatExtractionPath(fullSteps);
 const onlyFailure=!reachableWithoutFalse.has(knowledgeId);
 return {
  extractorId,guardId,successCaseId:caseId,
  condition:{variable_selector:[extractorId,'__is_success'],varType:'number',comparison_operator:'=',value:'1'},
  falseExit:first,knowledgeNodeId:knowledgeId,samplePath,pathText,pathTotalSteps,pathTruncated,
  reachability:onlyFailure?'only_failure_exit':'alternative_path',
  reachabilityLabel:onlyFailure?'仅经此失败出口可达':'另有路径可达',
 };
}
function computeExtractionWarnings(ctx:Context,extra?:GraphEdgeLink):{warnings:ExtractionRouteWarning[];warningNote:string}{
 if(!ctx.entry)return {warnings:[],warningNote:''};
 const reachable=reachableFrom(ctx,ctx.entry,extra),warnings:ExtractionRouteWarning[]=[];
 let truncated=false;
 for(const extractorId of ctx.order){
  const extractor=ctx.nodes.get(extractorId)!;
  if(extractor.type!=='parameter-extractor'||!reachable.has(extractorId))continue;
  const extractorLinks=outgoingLinks(ctx,extractorId,extra);
  if(extractorLinks.length!==1)continue;
  const next=extractorLinks[0];
  if(next.handle!=='source')continue;
  const guard=ctx.nodes.get(next.target);
  if(!guard||guard.type!=='if-else')continue;
  const guardCase=extractionGuardCase(ctx,guard.id,extractorId);
  if(!guardCase)continue;
  const guardLinks=outgoingLinks(ctx,guard.id,extra);
  const successLinks=guardLinks.filter(link=>link.handle===guardCase.caseId);
  const falseLinks=guardLinks.filter(link=>link.handle==='false');
  if(successLinks.length!==1||falseLinks.length!==1)continue;
  const falseLink={source:guard.id,...falseLinks[0]};
  const warning=buildExtractionWarning(ctx,extractorId,guard.id,guardCase.caseId,falseLink,extra);
  if(!warning)continue;
  if(warnings.length>=MAX_EXTRACTION_WARNINGS){truncated=true;break;}
  warnings.push(warning);
 }
 return {warnings,warningNote:truncated?`提取失败路径提示超过上限（${MAX_EXTRACTION_WARNINGS} 条），已仅显示前 ${MAX_EXTRACTION_WARNINGS} 条，请人工核对其它参数提取节点。`:''};
}

function boundTemplatePath(fullSteps:ExtractionRouteStep[]):{samplePath:ExtractionRouteStep[];pathText:string;pathTruncated:boolean}{
 const pathTotalSteps=fullSteps.length;
 if(pathTotalSteps<=MAX_TEMPLATE_SHARING_PATH_STEPS)return {samplePath:fullSteps,pathText:formatExtractionPath(fullSteps),pathTruncated:false};
 const tailCount=Math.min(4,MAX_TEMPLATE_SHARING_PATH_STEPS-1),headCount=MAX_TEMPLATE_SHARING_PATH_STEPS-tailCount;
 const head=fullSteps.slice(0,headCount),tail=fullSteps.slice(pathTotalSteps-tailCount);
 const samplePath=[...head,...tail],omitted=pathTotalSteps-samplePath.length;
 const headText=formatExtractionPath(head);
 let tailText='';
 for(const step of tail)tailText+=step.handle==='source'?` → ${panelIdentifier(step.target)}`:` -[${panelIdentifier(step.handle)}]-> ${panelIdentifier(step.target)}`;
 return {samplePath,pathText:`${headText} …（省略 ${omitted} 步）…${tailText}`,pathTruncated:true};
}
function findKnowledgeBranchToTemplate(ctx:Context,templateId:string,guardId:string,falseLink:GraphEdgeLink,extra?:GraphEdgeLink):{knowledgeId:string;otherConditionId:string;otherHandle:string;steps:ExtractionRouteStep[]}|null{
 if(!ctx.entry||!ctx.nodes.has(ctx.entry))return null;
 type State={node:string;passed:boolean;prev:number;edge:ExtractionRouteStep|null};
 const entryPassed=ctx.nodes.get(ctx.entry)!.type==='knowledge-retrieval';
 const states:State[]=[{node:ctx.entry,passed:entryPassed,prev:-1,edge:null}];
 const seen=new Map<string,number>([[JSON.stringify([ctx.entry,entryPassed]),0]]);
 const maxStates=ctx.order.length*2+2;
 for(let head=0;head<states.length;head++){
  if(states.length>maxStates)break;
  const state=states[head],node=ctx.nodes.get(state.node);
  if(!node)continue;
  for(const link of outgoingLinks(ctx,state.node,extra)){
   if(state.node===falseLink.source&&link.handle===falseLink.handle&&link.target===falseLink.target)continue;
   const targetNode=ctx.nodes.get(link.target);
   if(!targetNode)continue;
   if(link.target===templateId){
    if(state.passed&&node.type==='if-else'&&state.node!==guardId){
     const prior:ExtractionRouteStep[]=[];
     let cursor=head;
     while(cursor>0){const item=states[cursor];prior.push(item.edge!);cursor=item.prev}
     prior.reverse();
     const full=[...prior,{source:state.node,target:link.target,handle:link.handle}];
     const knowledgeId=[ctx.entry,...full.map(step=>step.target)].find(id=>ctx.nodes.get(id)?.type==='knowledge-retrieval');
     if(!knowledgeId)continue;
     return {knowledgeId,otherConditionId:state.node,otherHandle:link.handle,steps:full};
    }
    continue;
   }
   const passed=state.passed||targetNode.type==='knowledge-retrieval';
   const key=JSON.stringify([link.target,passed]);
   if(seen.has(key))continue;
   if(seen.size>=maxStates)break;
   seen.set(key,states.length);
   states.push({node:link.target,passed,prev:head,edge:{source:state.node,target:link.target,handle:link.handle}});
  }
 }
 return null;
}
function buildTemplateSharingWarning(ctx:Context,extractorId:string,guardId:string,caseId:string,falseLink:GraphEdgeLink,extra?:GraphEdgeLink):TemplateSharingWarning|null{
 const template=ctx.nodes.get(falseLink.target);
 if(!template||template.type!=='template-transform')return null;
 const found=findKnowledgeBranchToTemplate(ctx,template.id,guardId,falseLink,extra);
 if(!found)return null;
 const falseExit:ExtractionRouteStep={source:falseLink.source,target:falseLink.target,handle:falseLink.handle};
 const bounded=boundTemplatePath(found.steps);
 return {
  extractorId,guardId,successCaseId:caseId,
  condition:{variable_selector:[extractorId,'__is_success'],varType:'number',comparison_operator:'=',value:'1'},
  falseExit,knowledgeNodeId:found.knowledgeId,
  otherConditionId:found.otherConditionId,otherHandle:found.otherHandle,templateNodeId:template.id,
  samplePath:bounded.samplePath,pathText:bounded.pathText,pathTotalSteps:found.steps.length,pathTruncated:bounded.pathTruncated,
 };
}
function computeTemplateSharingWarnings(ctx:Context,extra?:GraphEdgeLink):{warnings:TemplateSharingWarning[];warningNote:string}{
 if(!ctx.entry)return {warnings:[],warningNote:''};
 const reachable=reachableFrom(ctx,ctx.entry,extra),warnings:TemplateSharingWarning[]=[];
 let truncated=false;
 for(const extractorId of ctx.order){
  const extractor=ctx.nodes.get(extractorId)!;
  if(extractor.type!=='parameter-extractor'||!reachable.has(extractorId))continue;
  const extractorLinks=outgoingLinks(ctx,extractorId,extra);
  if(extractorLinks.length!==1)continue;
  const next=extractorLinks[0];
  if(next.handle!=='source')continue;
  const guard=ctx.nodes.get(next.target);
  if(!guard||guard.type!=='if-else')continue;
  const guardCase=extractionGuardCase(ctx,guard.id,extractorId);
  if(!guardCase)continue;
  const guardLinks=outgoingLinks(ctx,guard.id,extra);
  const falseLinks=guardLinks.filter(link=>link.handle==='false');
  if(falseLinks.length!==1)continue;
  const falseLink={source:guard.id,...falseLinks[0]};
  const warning=buildTemplateSharingWarning(ctx,extractorId,guard.id,guardCase.caseId,falseLink,extra);
  if(!warning)continue;
  if(warnings.length>=MAX_TEMPLATE_SHARING_WARNINGS){truncated=true;break;}
  warnings.push(warning);
 }
 return {warnings,warningNote:truncated?`提取失败共用模板提示超过上限（${MAX_TEMPLATE_SHARING_WARNINGS} 条），已仅显示前 ${MAX_TEMPLATE_SHARING_WARNINGS} 条，请人工核对其它参数提取节点。`:''};
}

export function analyzeMissingBranches(text:string,appType?:string):MissingBranchAnalysis{
 const built=buildContext(text,appType);
 if(!built.ok)return {ok:false,error:built.error,limited:built.limited===true,candidates:[],entry:null,rootNodeCount:0,warnings:[],warningNote:'',templateWarnings:[],templateWarningNote:''};
 const ctx=built.ctx,missing=collectMissingExits(ctx);
 if(!missing.ok)return {ok:false,error:missing.error,limited:missing.limited,candidates:[],entry:ctx.entry,rootNodeCount:ctx.order.length,warnings:[],warningNote:'',templateWarnings:[],templateWarningNote:''};
 const candidates:MissingBranchCandidate[]=[],cycleCache=new Map<string,Set<string>>();
 for(const item of missing.missing){
  const source=item.source,node=ctx.nodes.get(source)!;
  let cycleTargets=cycleCache.get(source);
  if(!cycleTargets){cycleTargets=reachesSource(ctx,source);cycleCache.set(source,cycleTargets)}
  const targets:MissingBranchTarget[]=[];
  for(const targetId of ctx.order){
   if(targetBlockReason(ctx,source,targetId,cycleTargets))continue;
   const targetNode=ctx.nodes.get(targetId)!;
   targets.push({id:targetId,title:panelTitle(targetNode.title),type:targetNode.type,unreachable:ctx.reachable!==null&&!ctx.reachable.has(targetId)});
  }
  targets.sort((a,b)=>Number(b.unreachable)-Number(a.unreachable));
  candidates.push({source,sourceTitle:panelTitle(node.title),handle:item.handle,kind:item.handle==='false'?'false':'case',label:item.label,targets});
 }
 const extraction=computeExtractionWarnings(ctx);
 const templateSharing=computeTemplateSharingWarnings(ctx);
 return {ok:true,error:'',limited:false,candidates,entry:ctx.entry,rootNodeCount:ctx.order.length,warnings:extraction.warnings,warningNote:extraction.warningNote,templateWarnings:templateSharing.warnings,templateWarningNote:templateSharing.warningNote};
}

export function planMissingEdge(text:string,choice:MissingBranchChoice):MissingEdgeResult{
 const fail=(error:string):MissingEdgeResult=>({ok:false,error});
 if(!object(choice)||typeof choice.source!=='string'||typeof choice.handle!=='string'||typeof choice.target!=='string'||!choice.source||!choice.handle||!choice.target)return fail('补接参数不完整或无效。');
 const built=buildContext(text,choice.appType);
 if(!built.ok)return fail(built.error);
 const ctx=built.ctx,missing=collectMissingExits(ctx);
 if(!missing.ok)return fail(missing.error);
 const sourceNode=ctx.nodes.get(choice.source);
 if(!sourceNode||sourceNode.type!=='if-else')return fail('来源不是当前根层条件节点，可能已变化。');
 const exits=ctx.exitHandles.get(choice.source);
 if(!exits||!exits.includes(choice.handle))return fail('所选出口不是当前已声明出口或 false，可能已变化。');
 if((ctx.outgoing.get(choice.source)?.get(choice.handle)??0)>0)return fail('该条件出口已有连接，不会覆盖或重复添加。');
 if(!ctx.nodes.has(choice.target))return fail('目标节点不存在或不是根层节点。');
 const reason=targetBlockReason(ctx,choice.source,choice.target,reachesSource(ctx,choice.source));
 if(reason)return fail(`${reason}，未加入。`);
 const edge:MissingEdge={source:choice.source,source_handle:choice.handle,target:choice.target};
 const edgeJson=JSON.stringify(edge);
 const newText=text.slice(0,ctx.scan.insertAt)+(ctx.scan.empty?edgeJson:','+edgeJson)+text.slice(ctx.scan.insertAt);
 if(newText.length>MISSING_BRANCH_MAX_TEXT)return fail('插入后草稿超过大小上限，未加入。');
 try{
  const parsed:unknown=JSON.parse(newText);
  if(!object(parsed)||!Array.isArray(parsed.edges)||parsed.edges.length!==ctx.edgeCount+1)return fail('插入后校验失败，未加入。');
  const last=parsed.edges[parsed.edges.length-1];
  if(!object(last)||Object.keys(last).length!==3||last.source!==edge.source||last.source_handle!==edge.source_handle||last.target!==edge.target)return fail('插入后校验失败，未加入。');
 }catch{return fail('插入后校验失败，未加入。')}
 let newlyReachable:number|null=null,sourceWasUnreachable=false;
 if(ctx.entry&&ctx.reachable){
  sourceWasUnreachable=!ctx.reachable.has(choice.source);
  const after=collectReachable(ctx.adjacency,[ctx.entry],{source:choice.source,target:choice.target});
  let count=0;
  for(const id of after)if(!ctx.reachable.has(id))count++;
  newlyReachable=count;
 }
 const extraction=computeExtractionWarnings(ctx,{source:choice.source,target:choice.target,handle:choice.handle});
 const templateSharing=computeTemplateSharingWarnings(ctx,{source:choice.source,target:choice.target,handle:choice.handle});
 return {ok:true,text:newText,edge,newlyReachable,sourceWasUnreachable,warnings:extraction.warnings,warningNote:extraction.warningNote,templateWarnings:templateSharing.warnings,templateWarningNote:templateSharing.warningNote};
}
