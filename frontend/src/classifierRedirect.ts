import {MAX_PANEL_DECLARED_EXITS,MAX_PANEL_EDGES,MAX_PANEL_ROOT_NODES,MISSING_BRANCH_MAX_TEXT,jsonPathKey,panelIdentifier,panelTitle,scanJsonPaths,type JsonPathSegment} from './missingBranch';

export const MAX_CLASSIFIER_REDIRECT_CLASSES=20;
export const MAX_CLASSIFIER_REDIRECT_EDGES=100;
export const MAX_CLASSIFIER_REDIRECT_TARGET_PAIRS=5000;
export const MAX_CLASSIFIER_REDIRECT_SAMPLE=5;
export const MAX_CLASSIFIER_REDIRECT_TEXT=MISSING_BRANCH_MAX_TEXT;

export type ClassifierRedirectTarget={id:string;title:string;type:string};
export type ClassifierRedirectCandidate={
 source:string;sourceTitle:string;handle:string;name:string;label:string;
 first:boolean;sharedWith:string[];
 target:string;targetTitle:string;targetType:string;
 targets:ClassifierRedirectTarget[];
};
export type ClassifierRedirectAnalysis={ok:boolean;error:string;limited:boolean;candidates:ClassifierRedirectCandidate[]};
export type ClassifierRedirectChoice={source:string;handle:string;target:string;appType?:string};
export type ClassifierRedirectDraft={taskId:string;revision:number;sourceText:string;text:string};
export type ClassifierRedirectPreview={
 source:string;handle:string;oldTarget:string;newTarget:string;
 newlyReachableCount:number;newlyReachableSample:string[];
 lostReachableCount:number;lostReachableSample:string[];
 becameDeadEndCount:number;becameDeadEndSample:string[];
 recoveredTerminalCount:number;recoveredTerminalSample:string[];
 deadEndBeforeCount:number;deadEndAfterCount:number;
 oldTargetLostReachable:boolean;
};
export type ClassifierRedirectResult=
 |{ok:true;text:string;preview:ClassifierRedirectPreview}
 |{ok:false;error:string};

type JsonObject=Record<string,unknown>;
const object=(value:unknown):value is JsonObject=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const ENTRY_TYPES=new Set(['start','trigger-schedule']);
const TERMINAL_TYPES=new Set(['end','answer']);
const CLASS_ID_PATTERN=/^[A-Za-z0-9_-]{1,64}$/;

type ClassInfo={id:string;name:string;label:string};
type NodeInfo={id:string;type:string;title:string;raw:JsonObject;classes:ClassInfo[]|null};
type EdgeInfo={index:number;source:string;handle:string;target:string};
type Context={
 text:string;order:string[];nodes:Map<string,NodeInfo>;
 edges:EdgeInfo[];successors:Map<string,EdgeInfo[]>;predecessors:Map<string,EdgeInfo[]>;
 classifierLinks:Map<string,Map<string,EdgeInfo>>;
 targetSpans:({start:number;end:number}|undefined)[];
 entry:string;
};
type ContextResult={ok:true;ctx:Context}|{ok:false;error:string;limited?:boolean};
type HandleResult={ok:true;value:string;explicit:boolean}|{ok:false;error:string};
type GraphModification={remove:number;source:string;target:string};

function parseClasses(nodeId:string,raw:JsonObject):{ok:true;classes:ClassInfo[]}|{ok:false;error:string}{
 const config=raw.config;
 if(!object(config))return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的配置无效。`};
 const rows=config.classes;
 if(!Array.isArray(rows)||rows.length<2||rows.length>MAX_CLASSIFIER_REDIRECT_CLASSES)return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的类别声明无效（需要 2—${MAX_CLASSIFIER_REDIRECT_CLASSES} 项类别）。`};
 const seen=new Set<string>(),classes:ClassInfo[]=[];
 for(const row of rows){
  if(!object(row))return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的类别声明无效。`};
  const id=row.id;
  if(typeof id!=='string')return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的类别 id 必须是字符串。`};
  if(!CLASS_ID_PATTERN.test(id)||id==='source'||id==='false'||id==='true')return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的类别 id 无效。`};
  if(seen.has(id))return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的类别 id 重复：${panelIdentifier(id)}`};
  const name=row.name;
  if(typeof name!=='string'||!name.trim())return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的类别 ${panelIdentifier(id)} 缺少有效名称。`};
  if(row.label!==undefined&&typeof row.label!=='string')return {ok:false,error:`分类 ${panelIdentifier(nodeId)} 的类别 ${panelIdentifier(id)} 标签必须是字符串。`};
  const label=typeof row.label==='string'?row.label:'';
  seen.add(id);
  classes.push({id,name,label});
 }
 return {ok:true,classes};
}

function nestedIdError(order:string[],nodes:Map<string,NodeInfo>):string|null{
 const nestedIds=new Set<string>();
 const stack:{node:unknown;depth:number}[]=[];
 for(const id of order){
  const raw=nodes.get(id)!.raw;
  if(raw.type!=='iteration'&&raw.type!=='loop')continue;
  const config=raw.config;
  if(!object(config))continue;
  if(Object.prototype.hasOwnProperty.call(config,'nodes')){
   if(!Array.isArray(config.nodes))return `容器 ${panelIdentifier(id)} 的 config.nodes 必须是数组。`;
   for(const child of config.nodes)stack.push({node:child,depth:1});
  }
 }
 while(stack.length){
  const {node,depth}=stack.pop()!;
  if(depth>16)return '容器嵌套超过限制。';
  if(!object(node))return '容器内部节点结构无效。';
  const id=node.id;
  if(typeof id!=='string'||!id.trim())return '容器内部节点 id 无效。';
  if(nodes.has(id)||nestedIds.has(id))return `容器内部节点 id 重复或与根层冲突：${panelIdentifier(id)}`;
  nestedIds.add(id);
  const config=node.config;
  if(object(config)&&Array.isArray(config.nodes))for(const child of config.nodes)stack.push({node:child,depth:depth+1});
 }
 return null;
}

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

function hasDirectedCycle(order:string[],successors:Map<string,EdgeInfo[]>):boolean{
 const indegree=new Map<string,number>();
 for(const id of order)indegree.set(id,0);
 for(const id of order)for(const edge of successors.get(id)||[])indegree.set(edge.target,(indegree.get(edge.target)??0)+1);
 const queue=order.filter(id=>indegree.get(id)===0);
 for(let head=0;head<queue.length;head++){
  const current=queue[head];
  for(const edge of successors.get(current)||[]){
   const next=(indegree.get(edge.target)??0)-1;
   indegree.set(edge.target,next);
   if(next===0)queue.push(edge.target);
  }
 }
 return queue.length!==order.length;
}

function buildContext(text:string,appType?:string):ContextResult{
 if(appType!==undefined&&appType!=='workflow'&&appType!=='advanced-chat')return {ok:false,error:'仅支持 Workflow/Chatflow 根层草稿；Agent 不启用此面板。'};
 if(typeof text!=='string')return {ok:false,error:'流程原文无效。'};
 if(text.length>MISSING_BRANCH_MAX_TEXT)return {ok:false,error:'流程原文超过本面板扫描上限，请用高级 JSON 编辑并由后台检查。'};
 let parsed:unknown;
 try{parsed=JSON.parse(text)}catch{return {ok:false,error:'流程计划不是有效 JSON。'}};
 if(!object(parsed))return {ok:false,error:'流程计划顶层必须是 JSON 对象。'};
 const rawNodes=parsed.nodes,rawEdges=parsed.edges;
 if(!Array.isArray(rawNodes)||rawNodes.length===0)return {ok:false,error:'根层 nodes 必须是非空数组。'};
 if(rawNodes.length>MAX_PANEL_ROOT_NODES)return {ok:false,limited:true,error:`根层节点超过面板上限（${MAX_PANEL_ROOT_NODES} 个），请用高级 JSON 编辑并由后台检查。`};
 if(!Array.isArray(rawEdges))return {ok:false,error:'根层 edges 必须是数组。'};
 if(rawEdges.length>MAX_PANEL_EDGES)return {ok:false,limited:true,error:`根层边超过面板上限（${MAX_PANEL_EDGES} 条），请用高级 JSON 编辑并由后台检查。`};
 const edgePaths:JsonPathSegment[][]=rawEdges.map((_,index)=>['edges',index]);
 const scanned=scanJsonPaths(text,edgePaths);
 if(!scanned.ok)return {ok:false,error:scanned.error,limited:scanned.limited===true};

 const nodes=new Map<string,NodeInfo>(),order:string[]=[];
 let declaredExits=0;
 for(let index=0;index<rawNodes.length;index++){
  const raw=rawNodes[index];
  if(!object(raw))return {ok:false,error:`nodes[${index}] 必须是对象。`};
  const id=raw.id;
  if(typeof id!=='string'||!id.trim())return {ok:false,error:`nodes[${index}].id 必须是非空字符串。`};
  if(nodes.has(id))return {ok:false,error:`节点 id 重复：${panelIdentifier(id)}`};
  const type=raw.type;
  if(typeof type!=='string'||!type)return {ok:false,error:`节点 ${panelIdentifier(id)} 的类型无效。`};
  const title=typeof raw.title==='string'&&raw.title.trim()?raw.title:id;
  let classes:ClassInfo[]|null=null;
  if(type==='question-classifier'){
   const parsedClasses=parseClasses(id,raw);
   if(!parsedClasses.ok)return {ok:false,error:parsedClasses.error};
   classes=parsedClasses.classes;
   declaredExits+=classes.length;
   if(declaredExits>MAX_PANEL_DECLARED_EXITS)return {ok:false,limited:true,error:`已声明出口超过面板上限（${MAX_PANEL_DECLARED_EXITS} 个），请用高级 JSON 编辑并由后台检查。`};
  }
  nodes.set(id,{id,type,title,raw,classes});
  order.push(id);
 }
 const nestedError=nestedIdError(order,nodes);
 if(nestedError)return {ok:false,error:nestedError};

 const exitHandles=new Map<string,string[]>();
 for(const id of order){
  const node=nodes.get(id)!;
  if(node.type!=='if-else')continue;
  const exits=ifElseExits(node.raw);
  if(!exits)return {ok:false,error:`if-else ${panelIdentifier(id)} 的分支声明无效（需要非空且不等于 false 的唯一 case_id）。`};
  declaredExits+=exits.length;
  if(declaredExits>MAX_PANEL_DECLARED_EXITS)return {ok:false,limited:true,error:`已声明出口超过面板上限（${MAX_PANEL_DECLARED_EXITS} 个），请用高级 JSON 编辑并由后台检查。`};
  exitHandles.set(id,exits);
 }

 const edges:EdgeInfo[]=[],successors=new Map<string,EdgeInfo[]>(),predecessors=new Map<string,EdgeInfo[]>();
 for(const id of order){successors.set(id,[]);predecessors.set(id,[])}
 const outgoingByHandle=new Map<string,Map<string,EdgeInfo[]>>();
 const targetSpans:({start:number;end:number}|undefined)[]=[];
 const edgeKeys=new Set<string>();
 for(let index=0;index<rawEdges.length;index++){
  const edge=rawEdges[index];
  if(!object(edge))return {ok:false,error:`edges[${index}] 必须是对象。`};
  const source=edge.source,target=edge.target;
  if(typeof source!=='string'||typeof target!=='string')return {ok:false,error:`edges[${index}].source 和 target 必须是字符串。`};
  const sourceNode=nodes.get(source);
  if(!sourceNode||!nodes.has(target))return {ok:false,error:`edges[${index}] 引用了不存在或非根层的节点。`};
  const handleResult=resolveHandle(edge,'source_handle','sourceHandle','source');
  if(!handleResult.ok)return {ok:false,error:`edges[${index}]：${handleResult.error}。`};
  const targetHandleResult=resolveHandle(edge,'target_handle','targetHandle','target');
  if(!targetHandleResult.ok)return {ok:false,error:`edges[${index}]：${targetHandleResult.error}。`};
  if(targetHandleResult.value!=='target')return {ok:false,error:`edges[${index}].target_handle/targetHandle 必须是 target。`};
  const handle=handleResult.value;
  if(sourceNode.type==='question-classifier'){
   if(!handleResult.explicit)return {ok:false,error:`分类 ${panelIdentifier(source)} 的边 ${panelIdentifier(target)} 必须明确写出类别出口。`};
   if(!sourceNode.classes!.some(row=>row.id===handle))return {ok:false,error:`分类 ${panelIdentifier(source)} 的现有边使用了未声明类别「${panelIdentifier(handle)}」。`};
  }else if(sourceNode.type==='if-else'){
   const exits=exitHandles.get(source)!;
   if(!exits.includes(handle))return {ok:false,error:`条件 ${panelIdentifier(source)} 的现有边使用了未声明出口「${panelIdentifier(handle)}」。`};
  }else if(sourceNode.type==='loop'){
   if(handle!=='source')return {ok:false,error:`循环 ${panelIdentifier(source)} 的现有边只能使用 source 出口。`};
  }else if(sourceNode.type==='human-input'){
   if(!handleResult.explicit)return {ok:false,error:`边 ${panelIdentifier(source)} -> ${panelIdentifier(target)} 必须明确写出分支出口。`};
  }else if(handle!=='source'){
   return {ok:false,error:`普通节点 ${panelIdentifier(source)} 的现有边只能使用 source 出口。`};
  }
  if(TERMINAL_TYPES.has(sourceNode.type))return {ok:false,error:`终点 ${panelIdentifier(source)} 不能再有出边。`};
  const edgeKey=JSON.stringify([source,handle,target]);
  if(edgeKeys.has(edgeKey))return {ok:false,error:`存在重复边：${panelIdentifier(source)} · ${panelIdentifier(handle)} -> ${panelIdentifier(target)}。`};
  edgeKeys.add(edgeKey);
  const span=scanned.locations.get(jsonPathKey(['edges',index]));
  if(!span||span.kind!=='object')return {ok:false,error:`无法定位 edges[${index}] 原文。`};
  const targetProp=span.props.get('target');
  if(!targetProp)return {ok:false,error:`edges[${index}] 缺少可定位的 target。`};
  targetSpans[index]={start:targetProp.valueStart,end:targetProp.valueEnd};
  const info={index,source,handle,target};
  edges.push(info);
  successors.get(source)!.push(info);
  predecessors.get(target)!.push(info);
  let handleMap=outgoingByHandle.get(source);
  if(!handleMap){handleMap=new Map<string,EdgeInfo[]>();outgoingByHandle.set(source,handleMap)}
  let list=handleMap.get(handle);
  if(!list){list=[];handleMap.set(handle,list)}
  list.push(info);
 }

 if(hasDirectedCycle(order,successors))return {ok:false,error:'现状根层连线存在有向环，请先用高级 JSON 编辑核对，不提供分类出口调整。'};
 const entries=order.filter(id=>ENTRY_TYPES.has(nodes.get(id)!.type));
 if(entries.length!==1)return {ok:false,error:'根层需要唯一入口节点（start 或 trigger-schedule），当前不提供分类出口调整。'};
 const entry=entries[0];

 const classifierLinks=new Map<string,Map<string,EdgeInfo>>();
 let completeEdgeCount=0;
 for(const id of order){
  const node=nodes.get(id)!;
  if(node.type!=='question-classifier')continue;
  const handleMap=outgoingByHandle.get(id)??new Map<string,EdgeInfo[]>();
  let complete=true;
  for(const cls of node.classes!){
   const list=handleMap.get(cls.id);
   if(list&&list.length>1)return {ok:false,error:`分类 ${panelIdentifier(id)} 的类别出口「${panelIdentifier(cls.id)}」存在多条现有边，声明出口与出边不是一一对应。`};
   if(!list||list.length===0)complete=false;
  }
  if(!complete)continue;
  const links=new Map<string,EdgeInfo>();
  for(const cls of node.classes!)links.set(cls.id,handleMap.get(cls.id)![0]);
  classifierLinks.set(id,links);
  completeEdgeCount+=node.classes!.length;
 }
 if(completeEdgeCount>MAX_CLASSIFIER_REDIRECT_EDGES)return {ok:false,limited:true,error:`可调整的分类连线超过面板上限（${MAX_CLASSIFIER_REDIRECT_EDGES} 条），请用高级 JSON 编辑并由后台检查。`};
 if(completeEdgeCount*order.length>MAX_CLASSIFIER_REDIRECT_TARGET_PAIRS)return {ok:false,limited:true,error:`分类连线与节点组合超过面板计算上限（${MAX_CLASSIFIER_REDIRECT_TARGET_PAIRS}），请用高级 JSON 编辑并由后台检查。`};

 return {ok:true,ctx:{text,order,nodes,edges,successors,predecessors,classifierLinks,targetSpans,entry}};
}

function collectAncestors(ctx:Context,source:string):Set<string>{
 const seen=new Set<string>([source]),stack=[source];
 while(stack.length){
  const current=stack.pop()!;
  for(const edge of ctx.predecessors.get(current)||[]){
   if(seen.has(edge.source))continue;
   seen.add(edge.source);
   stack.push(edge.source);
  }
 }
 return seen;
}

function redirectTargetBlockReason(ctx:Context,source:string,oldTarget:string,target:string,ancestors:Set<string>):string|null{
 const node=ctx.nodes.get(target);
 if(!node)return '目标节点不存在或不是根层节点';
 if(target===ctx.entry||ENTRY_TYPES.has(node.type))return '不能把分类出口指向入口节点';
 if(target===source)return '不能把分类出口改回自身（会形成自环）';
 if(target===oldTarget)return '新目标与当前旧目标相同';
 if(ancestors.has(target))return '改到该目标会形成有向环';
 return null;
}

function reachableFrom(ctx:Context,starts:string[],mod?:GraphModification):Set<string>{
 const seen=new Set<string>(),stack=[...starts];
 while(stack.length){
  const current=stack.pop()!;
  if(seen.has(current))continue;
  seen.add(current);
  for(const edge of ctx.successors.get(current)||[]){
   if(mod&&edge.index===mod.remove)continue;
   if(!seen.has(edge.target))stack.push(edge.target);
  }
  if(mod&&current===mod.source&&!seen.has(mod.target))stack.push(mod.target);
 }
 return seen;
}

function canReachTerminals(ctx:Context,mod?:GraphModification):Set<string>{
 const terminals=ctx.order.filter(id=>TERMINAL_TYPES.has(ctx.nodes.get(id)!.type));
 const seen=new Set<string>(terminals),stack=[...terminals];
 while(stack.length){
  const current=stack.pop()!;
  for(const edge of ctx.predecessors.get(current)||[]){
   if(mod&&edge.index===mod.remove)continue;
   if(!seen.has(edge.source)){seen.add(edge.source);stack.push(edge.source)}
  }
  if(mod&&current===mod.target&&!seen.has(mod.source)){seen.add(mod.source);stack.push(mod.source)}
 }
 return seen;
}

function buildPreview(ctx:Context,edge:EdgeInfo,newTarget:string):ClassifierRedirectPreview{
 const mod:GraphModification={remove:edge.index,source:edge.source,target:newTarget};
 const beforeEntry=reachableFrom(ctx,[ctx.entry]);
 const afterEntry=reachableFrom(ctx,[ctx.entry],mod);
 const beforeTerminal=canReachTerminals(ctx);
 const afterTerminal=canReachTerminals(ctx,mod);
 const newlyReachable:string[]=[],lostReachable:string[]=[],becameDeadEnd:string[]=[],recoveredTerminal:string[]=[];
 let deadEndBefore=0,deadEndAfter=0;
 for(const id of ctx.order){
  if(afterEntry.has(id)&&!beforeEntry.has(id))newlyReachable.push(id);
  if(beforeEntry.has(id)&&!afterEntry.has(id))lostReachable.push(id);
  if(!beforeTerminal.has(id))deadEndBefore++;
  if(!afterTerminal.has(id))deadEndAfter++;
  if(beforeTerminal.has(id)&&!afterTerminal.has(id))becameDeadEnd.push(id);
  if(!beforeTerminal.has(id)&&afterTerminal.has(id))recoveredTerminal.push(id);
 }
 return {
  source:edge.source,handle:edge.handle,oldTarget:edge.target,newTarget,
  newlyReachableCount:newlyReachable.length,newlyReachableSample:newlyReachable.slice(0,MAX_CLASSIFIER_REDIRECT_SAMPLE),
  lostReachableCount:lostReachable.length,lostReachableSample:lostReachable.slice(0,MAX_CLASSIFIER_REDIRECT_SAMPLE),
  becameDeadEndCount:becameDeadEnd.length,becameDeadEndSample:becameDeadEnd.slice(0,MAX_CLASSIFIER_REDIRECT_SAMPLE),
  recoveredTerminalCount:recoveredTerminal.length,recoveredTerminalSample:recoveredTerminal.slice(0,MAX_CLASSIFIER_REDIRECT_SAMPLE),
  deadEndBeforeCount:deadEndBefore,deadEndAfterCount:deadEndAfter,
  oldTargetLostReachable:beforeEntry.has(edge.target)&&!afterEntry.has(edge.target),
 };
}

function collectCandidates(ctx:Context):ClassifierRedirectCandidate[]{
 const candidates:ClassifierRedirectCandidate[]=[],ancestorsCache=new Map<string,Set<string>>();
 for(const source of ctx.order){
  const node=ctx.nodes.get(source)!;
  if(node.type!=='question-classifier')continue;
  const links=ctx.classifierLinks.get(source);
  if(!links)continue;
  const byTarget=new Map<string,string[]>();
  for(const cls of node.classes!){
   const edge=links.get(cls.id)!;
   const group=byTarget.get(edge.target)??[];
   group.push(cls.id);
   byTarget.set(edge.target,group);
  }
  let ancestors=ancestorsCache.get(source);
  if(!ancestors){ancestors=collectAncestors(ctx,source);ancestorsCache.set(source,ancestors)}
  node.classes!.forEach((cls,index)=>{
   const edge=links.get(cls.id)!;
   const oldTarget=edge.target;
   const sharedWith=(byTarget.get(oldTarget)||[]).filter(id=>id!==cls.id);
   const targets:ClassifierRedirectTarget[]=[];
   for(const targetId of ctx.order){
    if(redirectTargetBlockReason(ctx,source,oldTarget,targetId,ancestors))continue;
    const targetNode=ctx.nodes.get(targetId)!;
    targets.push({id:targetId,title:panelTitle(targetNode.title),type:targetNode.type});
   }
   const targetNode=ctx.nodes.get(oldTarget)!;
   candidates.push({
    source,sourceTitle:panelTitle(node.title),handle:cls.id,name:cls.name,label:cls.label,
    first:index===0,sharedWith,
    target:oldTarget,targetTitle:panelTitle(targetNode.title),targetType:targetNode.type,
    targets,
   });
  });
 }
 return candidates;
}

export function analyzeClassifierRedirects(text:string,appType?:string):ClassifierRedirectAnalysis{
 const built=buildContext(text,appType);
 if(!built.ok)return {ok:false,error:built.error,limited:built.limited===true,candidates:[]};
 return {ok:true,error:'',limited:false,candidates:collectCandidates(built.ctx)};
}

export function planClassifierRedirect(text:string,choice:ClassifierRedirectChoice):ClassifierRedirectResult{
 const fail=(error:string):ClassifierRedirectResult=>({ok:false,error});
 if(!object(choice)||typeof choice.source!=='string'||typeof choice.handle!=='string'||typeof choice.target!=='string'||!choice.source||!choice.handle||!choice.target)return fail('分类出口调整参数不完整或无效。');
 const built=buildContext(text,choice.appType);
 if(!built.ok)return fail(built.error);
 const ctx=built.ctx;
 const sourceNode=ctx.nodes.get(choice.source);
 if(!sourceNode||sourceNode.type!=='question-classifier')return fail('来源不是当前根层问题分类节点，可能已变化。');
 if(!sourceNode.classes!.some(row=>row.id===choice.handle))return fail('所选类别不是当前分类器已声明类别，可能已变化。');
 const links=ctx.classifierLinks.get(choice.source);
 if(!links)return fail('所选分类器的声明出口与现有出边不是一一对应，未修改。');
 const edge=links.get(choice.handle);
 if(!edge)return fail('所选类别的现有出口不唯一或缺失，未修改。');
 if(!ctx.nodes.has(choice.target))return fail('目标节点不存在或不是根层节点。');
 const ancestors=collectAncestors(ctx,choice.source);
 const blocked=redirectTargetBlockReason(ctx,choice.source,edge.target,choice.target,ancestors);
 if(blocked)return fail(`${blocked}，未修改。`);
 const span=ctx.targetSpans[edge.index];
 if(!span)return fail('无法定位该边的 target 原文，未修改。');
 const oldToken=text.slice(span.start,span.end);
 let oldParsed:unknown;
 try{oldParsed=JSON.parse(oldToken)}catch{return fail('现有 target 原文无法解析，未修改。')}
 if(oldParsed!==edge.target||text[span.start]!=='"'||text[span.end-1]!=='"')return fail('现有 target 原文与结构不一致，未修改。');
 const newToken=JSON.stringify(choice.target);
 const newText=text.slice(0,span.start)+newToken+text.slice(span.end);
 if(newText.length>MISSING_BRANCH_MAX_TEXT)return fail('修改后草稿超过大小上限，未修改。');
 try{
  const parsed:unknown=JSON.parse(newText);
  if(!object(parsed)||!Array.isArray(parsed.edges)||parsed.edges.length!==ctx.edges.length)return fail('修改后校验失败，未修改。');
  const changed=parsed.edges[edge.index];
  if(!object(changed)||changed.source!==edge.source||changed.target!==choice.target)return fail('修改后校验失败，未修改。');
  const handleCheck=resolveHandle(changed,'source_handle','sourceHandle','source');
  if(!handleCheck.ok||handleCheck.value!==edge.handle||!handleCheck.explicit)return fail('修改后校验失败，未修改。');
 }catch{return fail('修改后校验失败，未修改。')}
 return {ok:true,text:newText,preview:buildPreview(ctx,edge,choice.target)};
}
