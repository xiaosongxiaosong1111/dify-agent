import {MISSING_BRANCH_MAX_TEXT,MAX_PANEL_ROOT_NODES,MAX_PANEL_EDGES,panelIdentifier,scanJsonPaths,jsonPathKey} from './missingBranch';

type JsonObject=Record<string,unknown>;
const object=(value:unknown):value is JsonObject=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const ENTRY_TYPES=new Set(['start','trigger-schedule']);
const TERMINAL_TYPES=new Set(['end','answer']);
const AGGREGATOR_TYPE='variable-aggregator';
const SAFE_NODE_ID=/^[A-Za-z0-9_-]{1,40}$/;
const SAFE_VARIABLE=/^[A-Za-z0-9_-]{1,64}$/;
const OUTPUT_TYPES=new Set(['string','number','boolean','object','array[string]','array[number]','array[object]']);
export const MAX_AGGREGATION_CANDIDATES=12;

type NodeInfo={id:string;type:string;title:string;raw:JsonObject};
type EdgeInfo={index:number;source:string;target:string;handle:string};
type Context={
 nodes:Map<string,NodeInfo>;order:string[];
 adjacency:Map<string,string[]>;reverseAdjacency:Map<string,string[]>;
 outEdges:Map<string,EdgeInfo[]>;incomingEdges:Map<string,EdgeInfo[]>;
 edges:EdgeInfo[];entry:string;reachable:Set<string>;terminalReachable:Set<string>;
};
type ContextResult={ok:true;ctx:Context}|{ok:false;error:string;limited?:boolean};
type HandleResult={ok:true;value:string;explicit:boolean}|{ok:false;error:string};

export type AggregationCandidateView={index:number;node:string;field:string;label:string;kind:'node'|'sys';producer:string};
export type AggregationChainCandidate={
 source:string;sourceTitle:string;
 target:string;targetTitle:string;targetType:string;
 orphan:string;orphanTitle:string;
 edgeIndex:number;
 orphanCandidates:AggregationCandidateView[];
 selectionModeLabel:string;
 outputTypeLabel:string;
 oldPathText:string;newPathText:string;
 coverageNote:string;
 reasons:string[];suggestion:string;actionable:boolean;
};
export type AggregationChainAnalysis={
 ok:boolean;error:string;limited:boolean;chains:AggregationChainCandidate[];
 entry:string|null;rootNodeCount:number;
};
export type AggregationChainChoice={source:string;orphan:string;appType?:string};
export type AggregationChainPreview=AggregationChainCandidate;
export type AggregationChainPlanResult=
 |{ok:true;text:string;preview:AggregationChainPreview}
 |{ok:false;error:string};
export type AggregationChainDraft={taskId:string;revision:number;sourceText:string;text:string};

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

function buildContext(text:string,appType?:string):ContextResult{
 if(appType!==undefined&&appType!=='workflow'&&appType!=='advanced-chat')return {ok:false,error:'仅支持 Workflow/Chatflow 根层草稿；Agent 不启用此面板。'};
 if(typeof text!=='string')return {ok:false,error:'流程原文无效。'};
 if(text.length>MISSING_BRANCH_MAX_TEXT)return {ok:false,limited:true,error:'流程原文超过本面板扫描上限，未提供聚合串接。'};
 let parsed:unknown;
 try{parsed=JSON.parse(text)}catch{return {ok:false,error:'流程计划不是有效 JSON，未提供聚合串接。'}}
 if(!object(parsed))return {ok:false,error:'流程计划顶层必须是 JSON 对象。'};
 if(Array.isArray(parsed.nodes)&&parsed.nodes.length>MAX_PANEL_ROOT_NODES)return {ok:false,limited:true,error:`根层节点超过面板上限（${MAX_PANEL_ROOT_NODES} 个），请用高级 JSON 编辑并由后台检查。`};
 if(Array.isArray(parsed.edges)&&parsed.edges.length>MAX_PANEL_EDGES)return {ok:false,limited:true,error:`根层边超过面板上限（${MAX_PANEL_EDGES} 条），请用高级 JSON 编辑并由后台检查。`};
 const scanned=scanJsonPaths(text,[['schema_version'],['nodes'],['edges']]);
 if(!scanned.ok)return {ok:false,error:scanned.error,limited:scanned.limited===true};
 if(parsed.schema_version!==1)return {ok:false,error:'仅支持 schema_version=1 的根层流程草稿。'};
 if(!Array.isArray(parsed.nodes)||parsed.nodes.length===0)return {ok:false,error:'根层 nodes 必须是非空数组。'};
 if(!Array.isArray(parsed.edges))return {ok:false,error:'根层 edges 必须是数组。'};

 const nodes=new Map<string,NodeInfo>(),order:string[]=[];
 for(let index=0;index<parsed.nodes.length;index++){
  const raw:unknown=parsed.nodes[index];
  if(!object(raw))return {ok:false,error:`nodes[${index}] 必须是对象。`};
  const id=raw.id;
  if(typeof id!=='string')return {ok:false,error:`nodes[${index}].id 必须是字符串。`};
  if(!SAFE_NODE_ID.test(id))return {ok:false,error:`节点 ID 不合法（需为 1—40 位字母、数字、下划线或连字符）：nodes[${index}]。`};
  if(nodes.has(id))return {ok:false,error:`节点 id 重复：${panelIdentifier(id)}`};
  const type=raw.type;
  if(typeof type!=='string'||!type)return {ok:false,error:`节点 ${panelIdentifier(id)} 的类型无效。`};
  if(type==='iteration'||type==='loop')return {ok:false,error:`根层存在容器节点 ${panelIdentifier(id)}，本面板仅支持无容器的根层草稿。`};
  const config=raw.config;
  if(object(config)&&Object.prototype.hasOwnProperty.call(config,'nodes'))return {ok:false,error:`根层节点 ${panelIdentifier(id)} 含容器结构，本面板仅支持无容器的根层草稿。`};
  const title=typeof raw.title==='string'&&raw.title.trim()?raw.title:id;
  nodes.set(id,{id,type,title,raw});
  order.push(id);
 }

 const adjacency=new Map<string,string[]>(),reverseAdjacency=new Map<string,string[]>();
 const outEdges=new Map<string,EdgeInfo[]>(),incomingEdges=new Map<string,EdgeInfo[]>();
 for(const id of order){
  adjacency.set(id,[]);reverseAdjacency.set(id,[]);outEdges.set(id,[]);incomingEdges.set(id,[]);
 }
 const edges:EdgeInfo[]=[],edgeKeys=new Set<string>();
 const rawEdges=parsed.edges;
 for(let index=0;index<rawEdges.length;index++){
  const edge:unknown=rawEdges[index];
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
  if(sourceNode.type!=='if-else'&&sourceNode.type!=='question-classifier'&&sourceNode.type!=='human-input'&&handle!=='source')return {ok:false,error:`普通节点 ${panelIdentifier(source)} 的现有边只能使用 source 出口。`};
  const edgeKey=JSON.stringify([source,handle,target]);
  if(edgeKeys.has(edgeKey))return {ok:false,error:`存在重复边：${panelIdentifier(source)} · ${panelIdentifier(handle)} -> ${panelIdentifier(target)}。`};
  edgeKeys.add(edgeKey);
  const info:EdgeInfo={index,source,target,handle};
  edges.push(info);
  adjacency.get(source)!.push(target);
  reverseAdjacency.get(target)!.push(source);
  outEdges.get(source)!.push(info);
  incomingEdges.get(target)!.push(info);
 }

 const indegree=new Map<string,number>();
 for(const id of order)indegree.set(id,(incomingEdges.get(id)||[]).length);
 const queue:string[]=[];
 for(const id of order)if((indegree.get(id)??0)===0)queue.push(id);
 let visited=0;
 for(let head=0;head<queue.length;head++){
  const current=queue[head];
  visited++;
  for(const next of adjacency.get(current)||[]){
   const remaining=(indegree.get(next)??0)-1;
   indegree.set(next,remaining);
   if(remaining===0)queue.push(next);
  }
 }
 if(visited!==order.length)return {ok:false,error:'根层连线存在有向环，未提供聚合串接。'};

 const entryIds=order.filter(id=>ENTRY_TYPES.has(nodes.get(id)!.type));
 if(entryIds.length!==1)return {ok:false,error:'当前草稿必须恰有一个根层入口节点（start），未提供聚合串接。'};
 const entry=entryIds[0];
 const reachable=new Set<string>(),pending=[entry];
 while(pending.length){
  const current=pending.pop()!;
  if(reachable.has(current))continue;
  reachable.add(current);
  for(const next of adjacency.get(current)||[])if(!reachable.has(next))pending.push(next);
 }
 const terminalReachable=new Set<string>(),reversePending:string[]=[];
 for(const id of order){
  if(TERMINAL_TYPES.has(nodes.get(id)!.type)){terminalReachable.add(id);reversePending.push(id)}
 }
 while(reversePending.length){
  const current=reversePending.pop()!;
  for(const previous of reverseAdjacency.get(current)||[]){
   if(terminalReachable.has(previous))continue;
   terminalReachable.add(previous);
   reversePending.push(previous);
  }
 }
 return {ok:true,ctx:{nodes,order,adjacency,reverseAdjacency,outEdges,incomingEdges,edges,entry,reachable,terminalReachable}};
}

function reachesNode(ctx:Context,from:string,to:string):boolean{
 if(from===to)return ctx.nodes.has(from);
 const seen=new Set<string>([from]),pending=[from];
 while(pending.length){
  const current=pending.pop()!;
  for(const next of ctx.adjacency.get(current)||[]){
   if(next===to)return true;
   if(seen.has(next))continue;
   seen.add(next);pending.push(next);
  }
 }
 return false;
}

function findUncoveredPath(ctx:Context,nid:string,producers:Set<string>):string[]|null{
 const start=ctx.entry;
 if(producers.has(start))return null;
 if(start===nid)return [start];
 const parent=new Map<string,string|null>([[start,null]]),queue=[start];
 for(let head=0;head<queue.length;head++){
  const current=queue[head];
  for(const next of ctx.adjacency.get(current)||[]){
   if(parent.has(next)||producers.has(next))continue;
   parent.set(next,current);
   if(next===nid){
    const path:string[]=[];
    let cursor:string|null=next;
    while(cursor!==null){path.push(cursor);cursor=parent.get(cursor)??null}
    path.reverse();
    return path;
   }
   queue.push(next);
  }
 }
 return null;
}

function formatPath(path:string[]):string{
 const shown=path.map(panelIdentifier);
 if(shown.length<=8)return shown.join(' → ');
 return `${shown.slice(0,3).join(' → ')} → …（省略 ${shown.length-6} 个中间节点）… → ${shown.slice(-3).join(' → ')}`;
}

function buildChain(ctx:Context,appType:string|undefined,nodeA:NodeInfo,edgeAC:EdgeInfo,nodeB:NodeInfo,nodeC:NodeInfo):AggregationChainCandidate{
 const reasons:string[]=[];
 const candidatesView:AggregationCandidateView[]=[];
 const producers=new Set<string>();
 const cfg=nodeB.raw.config;
 let selectionModeLabel='',outputTypeLabel='（输出类型由后台检查）';
 if(!object(cfg)){
  reasons.push(`聚合 B（${panelIdentifier(nodeB.id)}）缺少有效的 config 配置，无法核对候选。`);
 }else{
  selectionModeLabel=cfg.selection_mode==='first_available'?'first_available':'（不是 first_available）';
  if(cfg.selection_mode!=='first_available')reasons.push(`聚合 B（${panelIdentifier(nodeB.id)}）必须明确设置为 selection_mode=first_available（不支持分组或其它选择策略）。`);
  const outputType=cfg.output_type;
  if(typeof outputType==='string'&&OUTPUT_TYPES.has(outputType))outputTypeLabel=outputType;
  const vars=cfg.variables;
  if(!Array.isArray(vars)){
   reasons.push(`聚合 B（${panelIdentifier(nodeB.id)}）缺少 variables 候选列表，须配置 1—${MAX_AGGREGATION_CANDIDATES} 个互异选择器。`);
  }else{
   if(vars.length<1||vars.length>MAX_AGGREGATION_CANDIDATES)reasons.push(`聚合 B（${panelIdentifier(nodeB.id)}）的候选数量为 ${vars.length} 项，须为 1—${MAX_AGGREGATION_CANDIDATES} 项。`);
   const inspectCount=Math.min(vars.length,MAX_AGGREGATION_CANDIDATES);
   const seen=new Set<string>();
   for(let index=0;index<inspectCount;index++){
    const label=`第 ${index+1} 个候选`;
    const selector=vars[index];
    if(!Array.isArray(selector)||selector.length!==2||typeof selector[0]!=='string'||typeof selector[1]!=='string'||!selector[0]||!selector[1]){
     reasons.push(`聚合 B 的${label}格式无效，必须是 [节点 ID, 输出变量]。`);continue;
    }
    const source=selector[0],name=selector[1];
    if(!SAFE_NODE_ID.test(source)){reasons.push(`聚合 B 的${label}节点 ID 不合法（需为 1—40 位字母、数字、下划线或连字符）。`);continue;}
    if(!SAFE_VARIABLE.test(name)){reasons.push(`聚合 B 的${label}输出变量名不合法（需为 1—64 位字母、数字、下划线或连字符）。`);continue;}
    const key=JSON.stringify([source,name]);
    if(seen.has(key)){reasons.push(`聚合 B 的${label}与前序候选重复，不能隐式改变优先级。`);continue;}
    seen.add(key);
    if(source==='sys'){
     if(appType!=='advanced-chat'||name!=='query'){reasons.push(`聚合 B 的${label}只允许 Chatflow 的 sys.query。`);continue;}
     producers.add(ctx.entry);
     candidatesView.push({index:index+1,node:source,field:name,label:'sys.query',kind:'sys',producer:ctx.entry});
     continue;
    }
    if(source===nodeB.id){reasons.push(`聚合 B 的${label}引用了聚合 B 自身，必须来自实际上游节点。`);continue;}
    if(!ctx.nodes.has(source)){reasons.push(`聚合 B 的${label}引用的节点不存在或不是根层节点。`);continue;}
    if(!ctx.reachable.has(source)){reasons.push(`聚合 B 的${label}的生产者当前从入口不可达。`);continue;}
    if(!reachesNode(ctx,source,nodeA.id)){reasons.push(`聚合 B 的${label}的生产者在接入 A→B 后不是 B 的上游（必须位于入口到 A 的路径上，可含 A 自身）。`);continue;}
    producers.add(source);
    candidatesView.push({index:index+1,node:source,field:name,label:`${panelIdentifier(source)}.${panelIdentifier(name)}`,kind:'node',producer:source});
   }
  }
 }
 const uncoveredPath=findUncoveredPath(ctx,nodeA.id,producers);
 if(uncoveredPath){
  reasons.push(`存在从入口到 A 的路径不经过任何 B 候选生产者（${formatPath(uncoveredPath)}），接入 A→B 后该路径上 B 可能没有可用变量。`);
 }
 const coverageNote=uncoveredPath
  ?`未覆盖：存在从入口到 A 的路径不经过任何候选生产者（${formatPath(uncoveredPath)}）。`
  :'已校验：从入口到 A 的每条路径都至少经过一个 B 候选生产者（排除全部候选生产者后线性遍历不能到达 A，未枚举指数路径）。';
 const actionable=reasons.length===0;
 const suggestion=actionable?'':'请回到原流程核对并修正聚合 B 的配置/候选（本面板不会自动删除、补充或改写任何候选，也不会写入草稿）；也可改用高级 JSON 编辑后由后台静态检查核对。';
 return {
  source:nodeA.id,sourceTitle:panelIdentifier(nodeA.title),
  target:nodeC.id,targetTitle:panelIdentifier(nodeC.title),targetType:nodeC.type,
  orphan:nodeB.id,orphanTitle:panelIdentifier(nodeB.title),
  edgeIndex:edgeAC.index,
  orphanCandidates:actionable?candidatesView:[],
  selectionModeLabel,outputTypeLabel,
  oldPathText:`${panelIdentifier(nodeA.id)} → ${panelIdentifier(nodeC.id)}`,
  newPathText:`${panelIdentifier(nodeA.id)} → ${panelIdentifier(nodeB.id)} → ${panelIdentifier(nodeC.id)}`,
  coverageNote,reasons,suggestion,actionable,
 };
}

function collectChains(ctx:Context,appType:string|undefined):AggregationChainCandidate[]{
 const chains:AggregationChainCandidate[]=[];
 for(const nodeA of ctx.nodes.values()){
  if(nodeA.type!==AGGREGATOR_TYPE)continue;
  if(!ctx.reachable.has(nodeA.id))continue;
  if((ctx.incomingEdges.get(nodeA.id)||[]).length===0)continue;
  const aEdges=ctx.outEdges.get(nodeA.id)||[];
  if(aEdges.length!==1)continue;
  const edgeAC=aEdges[0];
  if(edgeAC.handle!=='source')continue;
  const targetId=edgeAC.target;
  if(targetId===nodeA.id)continue;
  const cIncoming=ctx.incomingEdges.get(targetId)||[];
  if(cIncoming.length!==2)continue;
  const edgeBC=cIncoming.find(edge=>edge!==edgeAC);
  if(!edgeBC||edgeBC.handle!=='source')continue;
  const nodeB=ctx.nodes.get(edgeBC.source),nodeC=ctx.nodes.get(targetId);
  if(!nodeB||!nodeC||nodeB.type!==AGGREGATOR_TYPE||nodeB.id===nodeA.id||nodeB.id===nodeC.id)continue;
  if((ctx.incomingEdges.get(nodeB.id)||[]).length!==0)continue;
  const bEdges=ctx.outEdges.get(nodeB.id)||[];
  if(bEdges.length!==1||bEdges[0]!==edgeBC||bEdges[0].target!==nodeC.id||bEdges[0].handle!=='source')continue;
  if(!ctx.terminalReachable.has(nodeC.id))continue;
  chains.push(buildChain(ctx,appType,nodeA,edgeAC,nodeB,nodeC));
 }
 return chains;
}

export function analyzeAggregationChains(text:string,appType?:string):AggregationChainAnalysis{
 const built=buildContext(text,appType);
 if(!built.ok)return {ok:false,error:built.error,limited:built.limited===true,chains:[],entry:null,rootNodeCount:0};
 const ctx=built.ctx;
 return {ok:true,error:'',limited:false,chains:collectChains(ctx,appType),entry:ctx.entry,rootNodeCount:ctx.order.length};
}

export function planAggregationChain(text:string,choice:AggregationChainChoice):AggregationChainPlanResult{
 const fail=(error:string):AggregationChainPlanResult=>({ok:false,error});
 if(!object(choice)||typeof choice.source!=='string'||typeof choice.orphan!=='string'||!choice.source||!choice.orphan)return fail('串接参数不完整或无效。');
 const built=buildContext(text,choice.appType);
 if(!built.ok)return fail(built.error);
 const ctx=built.ctx;
 const chain=collectChains(ctx,choice.appType).find(item=>item.source===choice.source&&item.orphan===choice.orphan);
 if(!chain)return fail('当前草稿中未找到匹配的聚合串接形状（A 可达且有入边、B 无入边、A→C 与 B→C 为 C 仅有的两条标准普通入边），可能已变化。');
 if(!chain.actionable)return fail(`当前串接不可写入：${chain.reasons.join(' ')}${chain.suggestion?` ${chain.suggestion}`:''}`);
 const scanned=scanJsonPaths(text,[['edges',chain.edgeIndex]]);
 if(!scanned.ok)return fail(scanned.error);
 const edgeSpan=scanned.locations.get(jsonPathKey(['edges',chain.edgeIndex]));
 if(!edgeSpan||edgeSpan.kind!=='object'||edgeSpan.empty)return fail('无法定位 A 的现有出边对象，未修改。');
 const targetSpan=edgeSpan.props.get('target');
 if(!targetSpan)return fail('无法定位 A 的现有出边 target 字段，未修改。');
 const token=text.slice(targetSpan.valueStart,targetSpan.valueEnd);
 if(token[0]!=='"'||token[token.length-1]!=='"')return fail('A 的现有出边 target 不是字符串原文，未修改。');
 if(token!==JSON.stringify(chain.target))return fail('A 的现有出边 target 原文与解析结果不一致，未修改。');
 const replacement=JSON.stringify(chain.orphan);
 const newText=text.slice(0,targetSpan.valueStart)+replacement+text.slice(targetSpan.valueEnd);
 if(newText.length>MISSING_BRANCH_MAX_TEXT)return fail('修改后草稿超过大小上限，未修改。');

 const rebuilt=buildContext(newText,choice.appType);
 if(!rebuilt.ok)return fail(`修改后校验失败，未修改：${rebuilt.error}`);
 const newCtx=rebuilt.ctx;
 const newEdge=newCtx.edges.find(edge=>edge.index===chain.edgeIndex);
 if(!newEdge||newEdge.source!==chain.source||newEdge.target!==chain.orphan||newEdge.handle!=='source')return fail('修改后校验失败，未修改。');
 const newAEdges=newCtx.outEdges.get(chain.source)||[];
 if(newAEdges.length!==1||newAEdges[0].target!==chain.orphan)return fail('修改后 A 的出边不唯一或未指向 B，未修改。');
 const newBIncoming=newCtx.incomingEdges.get(chain.orphan)||[];
 if(newBIncoming.length!==1||newBIncoming[0].source!==chain.source)return fail('修改后 B 的入边不是唯一的 A→B，未修改。');
 const newCIncoming=newCtx.incomingEdges.get(chain.target)||[];
 if(newCIncoming.length!==1||newCIncoming[0].source!==chain.orphan)return fail('修改后 C 的入边不唯一为 B→C，未修改。');
 try{
  const beforeRaw:unknown=JSON.parse(text),afterRaw:unknown=JSON.parse(newText);
  if(!object(beforeRaw)||!object(afterRaw))return fail('修改后校验失败，未修改。');
  const beforeKeys=Object.keys(beforeRaw),afterKeys=Object.keys(afterRaw);
  if(JSON.stringify(beforeKeys)!==JSON.stringify(afterKeys))return fail('修改后顶层结构变化，未修改。');
  for(const key of beforeKeys)if(key!=='edges'&&JSON.stringify(beforeRaw[key])!==JSON.stringify(afterRaw[key]))return fail('修改后其它字段发生变化，未修改。');
  const beforeEdges=beforeRaw.edges,afterEdges=afterRaw.edges;
  if(!Array.isArray(beforeEdges)||!Array.isArray(afterEdges)||beforeEdges.length!==afterEdges.length)return fail('修改后校验失败，未修改。');
  for(let index=0;index<beforeEdges.length;index++){
   const beforeEdge:unknown=beforeEdges[index],afterEdge:unknown=afterEdges[index];
   if(index===chain.edgeIndex){
    if(!object(beforeEdge)||!object(afterEdge))return fail('修改后校验失败，未修改。');
    if(afterEdge.source!==beforeEdge.source||afterEdge.target!==chain.orphan)return fail('修改后校验失败，未修改。');
    const beforeKeys2=Object.keys(beforeEdge).filter(key=>key!=='target');
    const afterKeys2=Object.keys(afterEdge).filter(key=>key!=='target');
    if(JSON.stringify(beforeKeys2)!==JSON.stringify(afterKeys2))return fail('修改后校验失败，未修改。');
    for(const key of beforeKeys2)if(JSON.stringify(beforeEdge[key])!==JSON.stringify(afterEdge[key]))return fail('修改后校验失败，未修改。');
    if(JSON.stringify(beforeEdge)===JSON.stringify(afterEdge))return fail('修改后校验失败，未修改。');
   }else if(JSON.stringify(afterEdge)!==JSON.stringify(beforeEdge))return fail('修改后其它边发生变化，未修改。');
  }
  if(text.slice(0,targetSpan.valueStart)!==newText.slice(0,targetSpan.valueStart))return fail('修改超出目标字段，未修改。');
  if(text.slice(targetSpan.valueEnd)!==newText.slice(targetSpan.valueStart+replacement.length))return fail('修改超出目标字段，未修改。');
 }catch{return fail('修改后校验失败，未修改。')}
 return {ok:true,text:newText,preview:chain};
}
