import {MAX_PANEL_EDGES,MAX_PANEL_ROOT_NODES,MISSING_BRANCH_MAX_TEXT,jsonPathKey,scanJsonPaths} from './missingBranch';
import type {EditorRange} from './planErrorLocation';

export const MAX_CONNECTIVITY_TEXT=MISSING_BRANCH_MAX_TEXT;
export const MAX_CONNECTIVITY_NODES=MAX_PANEL_ROOT_NODES;
export const MAX_CONNECTIVITY_EDGES=MAX_PANEL_EDGES;
export const MAX_CONNECTIVITY_PROBLEM_NODES=200;
export const MAX_CONNECTIVITY_NEIGHBOR_SAMPLE=4;
export const UNREACHABLE_PREFIX='节点不可从 start 到达：';
export const DEAD_END_PREFIX='节点存在无法到达终点的死路径：';

export type ConnectivityDirection='unreachable'|'dead_end';
export type ConnectivityFlag='no_upstream'|'no_downstream'|'cycle'|'none';
export type ConnectivityProblemNode={
 id:string;type:string;incoming:number;outgoing:number;
 upstreamSample:string[];downstreamSample:string[];
 both:boolean;flag:ConnectivityFlag;range:EditorRange;
};
export type PlanConnectivity={
 entryId:string;terminalIds:string[];
 unreachable:ConnectivityProblemNode[];deadEnds:ConnectivityProblemNode[];
 unreachableCount:number;deadEndCount:number;overlapCount:number;totalCount:number;
};
export type PlanConnectivityResult={ok:true;data:PlanConnectivity}|{ok:false;reason:string};

const ENTRY_TYPES=new Set(['start','trigger-schedule']);
const TERMINAL_TYPES=new Set(['end','answer']);
type JsonObject=Record<string,unknown>;
const isObject=(value:unknown):value is JsonObject=>value!==null&&typeof value==='object'&&!Array.isArray(value);

type AliasResult={ok:true;value:string}|{ok:false};
function resolveAlias(edge:JsonObject,snake:string,camel:string,fallback:string):AliasResult{
 const hasSnake=Object.prototype.hasOwnProperty.call(edge,snake);
 const hasCamel=Object.prototype.hasOwnProperty.call(edge,camel);
 if(!hasSnake&&!hasCamel)return {ok:true,value:fallback};
 const values:unknown[]=[];
 if(hasSnake)values.push(edge[snake]);
 if(hasCamel)values.push(edge[camel]);
 for(const value of values)if(typeof value!=='string')return {ok:false};
 if(values.length===2&&values[0]!==values[1])return {ok:false};
 return {ok:true,value:values[0] as string};
}

/** Any container-style nested `nodes` field makes root-level location ambiguous. */
function hasNestedNodes(value:unknown):boolean{
 const stack:unknown[]=[value];let visited=0;
 while(stack.length){
  const current=stack.pop();
  if(++visited>50000)return true;
  if(Array.isArray(current)){
   for(const item of current)if(isObject(item)||Array.isArray(item))stack.push(item);
  }else if(isObject(current)){
   for(const [key,child] of Object.entries(current)){
    if(key==='nodes')return true;
    if(isObject(child)||Array.isArray(child))stack.push(child);
   }
  }
 }
 return false;
}

function crlfStarts(text:string):number[]{
 const starts:number[]=[];
 for(let i=0;i<text.length-1;i++)if(text[i]==='\r'&&text[i+1]==='\n')starts.push(i);
 return starts;
}
function normalizedOffset(rawOffset:number,starts:number[]):number{
 let lo=0,hi=starts.length,limit=rawOffset-1;
 while(lo<hi){const mid=(lo+hi)>>1;if(starts[mid]<limit)lo=mid+1;else hi=mid}
 return rawOffset-lo;
}

function collectFrom(starts:string[],adjacency:Map<string,string[]>):Set<string>{
 const seen=new Set<string>(),stack=[...starts];
 while(stack.length){
  const current=stack.pop()!;
  if(seen.has(current))continue;
  seen.add(current);
  for(const next of adjacency.get(current)||[])if(!seen.has(next))stack.push(next);
 }
 return seen;
}
function sameSet(a:Set<string>,b:Set<string>):boolean{
 if(a.size!==b.size)return false;
 for(const item of a)if(!b.has(item))return false;
 return true;
}

export function analyzePlanConnectivity(text:string,appType:string,errors:readonly string[]):PlanConnectivityResult{
 const fail=(reason:string):PlanConnectivityResult=>({ok:false,reason});
 if(appType!=='workflow'&&appType!=='advanced-chat')return fail('app-type');
 if(typeof text!=='string'||text.length>MAX_CONNECTIVITY_TEXT)return fail('text-too-large');
 if(!Array.isArray(errors))return fail('no-diagnostics');
 const reportedUnreachable=new Set<string>(),reportedDead=new Set<string>();
 for(const message of errors){
  if(typeof message!=='string')continue;
  if(message.startsWith(UNREACHABLE_PREFIX))reportedUnreachable.add(message.slice(UNREACHABLE_PREFIX.length));
  else if(message.startsWith(DEAD_END_PREFIX))reportedDead.add(message.slice(DEAD_END_PREFIX.length));
 }
 if(reportedUnreachable.size===0&&reportedDead.size===0)return fail('no-diagnostics');

 let parsed:unknown;
 try{parsed=JSON.parse(text)}catch{return fail('json-invalid')}
 if(!isObject(parsed))return fail('json-invalid');
 const rawNodes=parsed.nodes,rawEdges=parsed.edges;
 if(!Array.isArray(rawNodes)||rawNodes.length===0)return fail('nodes-invalid');
 if(rawNodes.length>MAX_CONNECTIVITY_NODES)return fail('nodes-limit');
 if(!Array.isArray(rawEdges))return fail('edges-invalid');
 if(rawEdges.length>MAX_CONNECTIVITY_EDGES)return fail('edges-limit');

 type NodeInfo={id:string;type:string;index:number};
 const nodesById=new Map<string,NodeInfo>(),order:NodeInfo[]=[];
 for(let index=0;index<rawNodes.length;index++){
  const raw=rawNodes[index];
  if(!isObject(raw))return fail('node-invalid');
  const id=raw.id;
  if(typeof id!=='string'||!id.trim())return fail('node-id-invalid');
  if(nodesById.has(id))return fail('duplicate-node-id');
  const type=raw.type;
  if(typeof type!=='string'||!type)return fail('node-type-invalid');
  if(hasNestedNodes(raw))return fail('nested-container');
  const node={id,type,index};
  nodesById.set(id,node);order.push(node);
 }

 const scan=scanJsonPaths(text,order.map(node=>['nodes',node.index]));
 if(!scan.ok)return fail('scan-failed');
 const crlf=text.indexOf('\r\n')>=0?crlfStarts(text):[];
 const ranges=new Map<string,EditorRange>();
 for(const node of order){
  const span=scan.locations.get(jsonPathKey(['nodes',node.index]));
  if(!span||span.kind!=='object')return fail('location-unavailable');
  const prop=span.props.get('id');
  if(!prop)return fail('location-unavailable');
  ranges.set(node.id,{start:normalizedOffset(prop.valueStart,crlf),end:normalizedOffset(prop.valueEnd,crlf)});
 }

 type EdgeInfo={source:string;target:string;handle:string};
 const edges:EdgeInfo[]=[],edgeKeys=new Set<string>();
 for(const raw of rawEdges){
  if(!isObject(raw))return fail('edge-invalid');
  const source=raw.source,target=raw.target;
  if(typeof source!=='string'||typeof target!=='string')return fail('edge-invalid');
  if(!nodesById.has(source)||!nodesById.has(target))return fail('unknown-endpoint');
  const sourceHandle=resolveAlias(raw,'source_handle','sourceHandle','source');
  if(!sourceHandle.ok)return fail('edge-handle-ambiguity');
  const targetHandle=resolveAlias(raw,'target_handle','targetHandle','target');
  if(!targetHandle.ok||targetHandle.value!=='target')return fail('edge-handle-ambiguity');
  const edgeKey=JSON.stringify([source,sourceHandle.value,target]);
  if(edgeKeys.has(edgeKey))return fail('duplicate-edge');
  edgeKeys.add(edgeKey);
  edges.push({source,target,handle:sourceHandle.value});
 }

 const entries=order.filter(node=>ENTRY_TYPES.has(node.type));
 if(entries.length!==1)return fail('no-unique-entry');
 const terminals=order.filter(node=>TERMINAL_TYPES.has(node.type));
 if(terminals.length===0)return fail('no-terminal');

 const successors=new Map<string,string[]>(),predecessors=new Map<string,string[]>();
 const incoming=new Map<string,number>(),outgoing=new Map<string,number>();
 const incomingNeighbors=new Map<string,Set<string>>(),outgoingNeighbors=new Map<string,Set<string>>();
 for(const node of order){
  successors.set(node.id,[]);predecessors.set(node.id,[]);
  incoming.set(node.id,0);outgoing.set(node.id,0);
  incomingNeighbors.set(node.id,new Set());outgoingNeighbors.set(node.id,new Set());
 }
 for(const edge of edges){
  successors.get(edge.source)!.push(edge.target);
  predecessors.get(edge.target)!.push(edge.source);
  outgoing.set(edge.source,outgoing.get(edge.source)!+1);
  incoming.set(edge.target,incoming.get(edge.target)!+1);
  outgoingNeighbors.get(edge.source)!.add(edge.target);
  incomingNeighbors.get(edge.target)!.add(edge.source);
 }

 const reachable=collectFrom([entries[0].id],successors);
 const unreachable=new Set<string>();
 for(const node of order)if(!reachable.has(node.id))unreachable.add(node.id);
 const canReachTerminal=collectFrom(terminals.map(node=>node.id),predecessors);
 const dead=new Set<string>();
 for(const node of order)if(!canReachTerminal.has(node.id))dead.add(node.id);
 if(!sameSet(unreachable,reportedUnreachable)||!sameSet(dead,reportedDead))return fail('diagnostic-mismatch');
 if(unreachable.size>MAX_CONNECTIVITY_PROBLEM_NODES||dead.size>MAX_CONNECTIVITY_PROBLEM_NODES)return fail('problems-limit');

 const onCycle=new Set<string>();
 for(const node of order){
  const seen=new Set<string>(),stack=[...(successors.get(node.id)||[])];
  while(stack.length){
   const current=stack.pop()!;
   if(current===node.id){onCycle.add(node.id);break}
   if(seen.has(current))continue;
   seen.add(current);
   for(const next of successors.get(current)||[])if(!seen.has(next))stack.push(next);
  }
 }

 const buildNode=(node:NodeInfo,direction:ConnectivityDirection,both:boolean):ConnectivityProblemNode=>{
  const inCount=incoming.get(node.id)!,outCount=outgoing.get(node.id)!;
  let flag:ConnectivityFlag='none';
  if(direction==='unreachable'){
   if(inCount===0)flag='no_upstream';
   else if(onCycle.has(node.id))flag='cycle';
  }else{
   if(outCount===0)flag='no_downstream';
   else if(onCycle.has(node.id))flag='cycle';
  }
  return {
   id:node.id,type:node.type,incoming:inCount,outgoing:outCount,
   upstreamSample:[...incomingNeighbors.get(node.id)!].slice(0,MAX_CONNECTIVITY_NEIGHBOR_SAMPLE),
   downstreamSample:[...outgoingNeighbors.get(node.id)!].slice(0,MAX_CONNECTIVITY_NEIGHBOR_SAMPLE),
   both,flag,range:ranges.get(node.id)!,
  };
 };
 const priority=(node:ConnectivityProblemNode)=>node.flag==='no_upstream'||node.flag==='no_downstream'?0:node.flag==='cycle'?1:2;
 const unreachableList=order.filter(node=>unreachable.has(node.id)).map(node=>buildNode(node,'unreachable',dead.has(node.id))).sort((a,b)=>priority(a)-priority(b));
 const deadEnds=order.filter(node=>dead.has(node.id)).map(node=>buildNode(node,'dead_end',unreachable.has(node.id))).sort((a,b)=>priority(a)-priority(b));
 let overlapCount=0;
 for(const id of unreachable)if(dead.has(id))overlapCount++;
 return {ok:true,data:{
  entryId:entries[0].id,terminalIds:terminals.map(node=>node.id),
  unreachable:unreachableList,deadEnds,
  unreachableCount:unreachable.size,deadEndCount:dead.size,
  overlapCount,totalCount:unreachable.size+dead.size-overlapCount,
 }};
}
