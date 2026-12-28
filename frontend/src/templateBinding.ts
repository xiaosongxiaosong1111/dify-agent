import {MISSING_BRANCH_MAX_TEXT,jsonPathKey,panelIdentifier,panelTitle,scanJsonPaths,type JsonPathSegment,type JsonValueSpan} from './missingBranch';
export const MAX_TEMPLATE_ROOT_NODES=500;
export const MAX_TEMPLATE_BINDINGS=2000;
export const MAX_TEMPLATE_CANDIDATES=60;
export const MAX_TEMPLATE_SNIPPET_LENGTH=120;
const MAX_CONTAINER_DEPTH=16;
const TYPES=new Set(['string','number','boolean']);
const BINDING_KEYS=new Set(['variable','value_selector','value_type']);
type JsonObject=Record<string,unknown>;
const object=(value:unknown):value is JsonObject=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const snippet=(value:string)=>value.length>MAX_TEMPLATE_SNIPPET_LENGTH?value.slice(0,MAX_TEMPLATE_SNIPPET_LENGTH-1)+'…':value;
export type TemplateBindingType='string'|'number'|'boolean';
export type TemplateBindingCandidate={
 nodeId:string;nodeTitle:string;nodeIndex:number;bindingIndex:number;variable:string;
 templateSnippet:string;sourceName:string;currentType:TemplateBindingType;inserted:boolean;targetType:TemplateBindingType;
};
export type TemplateBindingAnalysis={ok:boolean;error:string;limited:boolean;candidates:TemplateBindingCandidate[]};
export type TemplateBindingDraft={taskId:string;revision:number;sourceText:string;text:string};
export type TemplateBindingChoice={
 appType?:string;nodeId:string;bindingIndex:number;variable?:string;sourceName?:string;
 currentType?:string;inserted?:boolean;targetType?:string;
};
export type TemplateBindingFix=
 |{ok:true;text:string;nodeId:string;bindingIndex:number;variable:string;fromType:TemplateBindingType;toType:TemplateBindingType;inserted:boolean}
 |{ok:false;error:string};

type CandidateWithPath=TemplateBindingCandidate&{path:JsonPathSegment[]};
type ContextResult=
 |{ok:true;candidates:CandidateWithPath[];locations:Map<string,JsonValueSpan>}
 |{ok:false;error:string;limited:boolean};

function buildContext(text:string,appType?:string):ContextResult{
 const fail=(error:string,limited=false):ContextResult=>({ok:false,error,limited});
 if(appType!==undefined&&appType!=='advanced-chat')return fail('仅支持 Chatflow 根层草稿。');
 if(typeof text!=='string')return fail('流程原文无效。');
 if(text.length>MISSING_BRANCH_MAX_TEXT)return fail('流程原文超过面板扫描上限，请用高级 JSON 编辑并由后台检查。',true);
 let parsed:unknown;
 try{parsed=JSON.parse(text)}catch{return fail('流程计划不是有效 JSON，未提供修正。')}
 if(!object(parsed))return fail('流程计划顶层必须是 JSON 对象。');
 if(!Array.isArray(parsed.nodes))return fail('根层 nodes 必须是数组。');
 if(parsed.nodes.length>MAX_TEMPLATE_ROOT_NODES)return fail(`根层节点超过面板上限（${MAX_TEMPLATE_ROOT_NODES} 个），请用高级 JSON 编辑并由后台检查。`,true);

 const declared=new Map<string,TemplateBindingType>();
 const rawDeclarations=parsed.conversation_variables;
 if(rawDeclarations!==undefined){
  if(!Array.isArray(rawDeclarations))return fail('对话状态声明必须是数组。');
  const seenNames=new Set<string>();
  for(const row of rawDeclarations){
   if(!object(row))return fail('对话状态声明结构无效。');
   const name=row.name;
   if(typeof name!=='string'||!name)return fail('对话状态声明名称无效。');
   if(seenNames.has(name))return fail('对话状态声明名称重复。');
   seenNames.add(name);
   const kind=row.var_type;
   if(/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(name)&&typeof kind==='string'&&TYPES.has(kind))declared.set(name,kind as TemplateBindingType);
  }
 }

 const rootIds=new Set<string>(),nodes:JsonObject[]=[];
 for(let index=0;index<parsed.nodes.length;index++){
  const raw=parsed.nodes[index];
  if(!object(raw))return fail(`nodes[${index}] 必须是对象。`);
  const id=raw.id;
  if(typeof id!=='string'||!id.trim())return fail(`nodes[${index}].id 必须是非空字符串。`);
  if(id==='conversation')return fail('存在与保留命名空间 conversation 同名的节点。');
  if(rootIds.has(id))return fail(`节点 id 重复：${panelIdentifier(id)}。`);
  const type=raw.type;
  if(typeof type!=='string'||!type)return fail(`节点 ${panelIdentifier(id)} 的类型无效。`);
  rootIds.add(id);
  nodes.push(raw);
 }

 const nestedIds=new Set<string>();
 const pending:{node:unknown;depth:number}[]=[];
 for(const raw of nodes){
  if(raw.type!=='iteration'&&raw.type!=='loop')continue;
  const config=raw.config;
  if(!object(config)||!Object.prototype.hasOwnProperty.call(config,'nodes'))continue;
  if(!Array.isArray(config.nodes))return fail('容器内部节点结构无效。');
  for(const child of config.nodes)pending.push({node:child,depth:1});
 }
 while(pending.length){
  const {node,depth}=pending.pop()!;
  if(depth>MAX_CONTAINER_DEPTH)return fail('容器嵌套超过限制。',true);
  if(!object(node))return fail('容器内部节点结构无效。');
  const id=node.id;
  if(typeof id!=='string'||!id.trim())return fail('容器内部节点 id 无效。');
  if(id==='conversation')return fail('存在与保留命名空间 conversation 同名的节点。');
  if(rootIds.has(id)||nestedIds.has(id))return fail(`节点 id 重复：${panelIdentifier(id)}。`);
  nestedIds.add(id);
  const config=node.config;
  if(object(config)&&Array.isArray(config.nodes))for(const child of config.nodes)pending.push({node:child,depth:depth+1});
 }

 const candidates:CandidateWithPath[]=[];
 let totalBindings=0;
 for(let nodeIndex=0;nodeIndex<nodes.length;nodeIndex++){
  const raw=nodes[nodeIndex];
  if(raw.type!=='template-transform')continue;
  const id=raw.id as string,config=raw.config;
  if(!object(config))return fail(`模板 ${panelIdentifier(id)} 的 config 必须是对象。`);
  const variables=config.variables===undefined?[]:config.variables;
  if(!Array.isArray(variables))return fail(`模板 ${panelIdentifier(id)} 的 variables 必须是数组。`);
  totalBindings+=variables.length;
  if(totalBindings>MAX_TEMPLATE_BINDINGS)return fail(`模板变量超过面板上限（${MAX_TEMPLATE_BINDINGS} 个），请用高级 JSON 编辑并由后台检查。`,true);
  const templateText=typeof config.template==='string'?config.template:'';
  const nodeTitle=typeof raw.title==='string'&&raw.title.trim()?panelTitle(raw.title):panelTitle(id);
  const seenVariables=new Set<string>();
  for(let bindingIndex=0;bindingIndex<variables.length;bindingIndex++){
   const binding=variables[bindingIndex];
   if(!object(binding))return fail(`模板 ${panelIdentifier(id)} 的变量绑定结构无效。`);
   if(Object.keys(binding).some(key=>!BINDING_KEYS.has(key)))return fail(`模板 ${panelIdentifier(id)} 存在未知绑定结构。`);
   const variable=binding.variable;
   if(typeof variable!=='string'||!variable)return fail(`模板 ${panelIdentifier(id)} 的变量名无效。`);
   if(seenVariables.has(variable))return fail(`模板 ${panelIdentifier(id)} 的变量名重复：${panelIdentifier(variable)}。`);
   seenVariables.add(variable);
   const selector=binding.value_selector;
   if(!Array.isArray(selector)||selector.length!==2||typeof selector[0]!=='string'||typeof selector[1]!=='string')return fail(`模板 ${panelIdentifier(id)} 的变量绑定来源结构无效。`);
   const hasValueType=Object.prototype.hasOwnProperty.call(binding,'value_type');
   let currentType:TemplateBindingType='string';
   if(hasValueType){
    const valueType=binding.value_type;
    if(typeof valueType!=='string'||!TYPES.has(valueType))return fail(`模板 ${panelIdentifier(id)} 的变量 ${panelIdentifier(variable)} 的 value_type 未知。`);
    currentType=valueType as TemplateBindingType;
   }
   if(selector[0]!=='conversation')continue;
   const sourceName=selector[1],targetType=declared.get(sourceName);
   if(!targetType||currentType===targetType)continue;
   if(candidates.length+1>MAX_TEMPLATE_CANDIDATES)return fail(`待修正模板绑定超过面板上限（${MAX_TEMPLATE_CANDIDATES} 个），请用高级 JSON 编辑并由后台检查。`,true);
   candidates.push({
    nodeId:id,nodeTitle,nodeIndex,bindingIndex,variable,templateSnippet:snippet(templateText),
    sourceName,currentType,inserted:!hasValueType,targetType,
    path:['nodes',nodeIndex,'config','variables',bindingIndex],
   });
  }
 }

 const scanned=scanJsonPaths(text,candidates.map(candidate=>candidate.path));
 if(!scanned.ok)return fail(scanned.error,scanned.limited===true);
 for(const candidate of candidates){
  const span=scanned.locations.get(jsonPathKey(candidate.path));
  if(!span||span.kind!=='object')return fail('无法定位模板绑定的原文位置，未提供修正。');
  if(span.props.has('value_type')!==!candidate.inserted)return fail('模板绑定原文与解析结果不一致，未提供修正。');
 }
 return {ok:true,candidates,locations:scanned.locations};
}

const publicCandidate=(candidate:CandidateWithPath):TemplateBindingCandidate=>({
 nodeId:candidate.nodeId,nodeTitle:candidate.nodeTitle,nodeIndex:candidate.nodeIndex,bindingIndex:candidate.bindingIndex,
 variable:candidate.variable,templateSnippet:candidate.templateSnippet,sourceName:candidate.sourceName,
 currentType:candidate.currentType,inserted:candidate.inserted,targetType:candidate.targetType,
});

export function analyzeTemplateBindings(text:string,appType?:string):TemplateBindingAnalysis{
 const built=buildContext(text,appType);
 if(!built.ok)return {ok:false,error:built.error,limited:built.limited,candidates:[]};
 return {ok:true,error:'',limited:false,candidates:built.candidates.map(publicCandidate)};
}

export function fixTemplateBinding(text:string,choice:TemplateBindingChoice):TemplateBindingFix{
 const fail=(error:string):TemplateBindingFix=>({ok:false,error});
 if(!object(choice)||typeof choice.nodeId!=='string'||!choice.nodeId||typeof choice.bindingIndex!=='number'||!Number.isInteger(choice.bindingIndex)||choice.bindingIndex<0)return fail('修正参数不完整或无效。');
 const built=buildContext(text,choice.appType);
 if(!built.ok)return fail(built.error);
 const candidate=built.candidates.find(item=>item.nodeId===choice.nodeId&&item.bindingIndex===choice.bindingIndex);
 if(!candidate)return fail('该模板绑定已匹配声明或草稿已变化，未写入。');
 if(choice.variable!==undefined&&choice.variable!==candidate.variable)return fail('变量与原选择不一致，未写入。');
 if(choice.sourceName!==undefined&&choice.sourceName!==candidate.sourceName)return fail('来源与原选择不一致，未写入。');
 if(choice.currentType!==undefined&&choice.currentType!==candidate.currentType)return fail('当前类型已变化，未写入。');
 if(choice.inserted!==undefined&&choice.inserted!==candidate.inserted)return fail('当前绑定结构已变化，未写入。');
 if(choice.targetType!==undefined&&choice.targetType!==candidate.targetType)return fail('目标类型与当前声明不一致，未写入。');
 const span=built.locations.get(jsonPathKey(candidate.path));
 if(!span||span.kind!=='object')return fail('无法定位该模板绑定的原文位置，未写入。');
 const typeToken=JSON.stringify(candidate.targetType);
 let nextText:string;
 if(!candidate.inserted){
  const property=span.props.get('value_type');
  if(!property)return fail('无法定位 value_type 原文位置，未写入。');
  nextText=text.slice(0,property.valueStart)+typeToken+text.slice(property.valueEnd);
 }else{
  const member=`"value_type":${typeToken}`;
  nextText=text.slice(0,span.insertAt)+(span.empty?member:','+member)+text.slice(span.insertAt);
 }
 if(nextText.length>MISSING_BRANCH_MAX_TEXT)return fail('修正后草稿超过大小上限，未写入。');
 try{
  const parsed:unknown=JSON.parse(nextText);
  if(!object(parsed)||!Array.isArray(parsed.nodes))return fail('修正后校验失败，未写入。');
  const rawNode=parsed.nodes[candidate.nodeIndex];
  if(!object(rawNode)||rawNode.id!==candidate.nodeId||!object(rawNode.config)||!Array.isArray(rawNode.config.variables))return fail('修正后校验失败，未写入。');
  const rawBinding=rawNode.config.variables[candidate.bindingIndex];
  if(!object(rawBinding)||rawBinding.variable!==candidate.variable||rawBinding.value_type!==candidate.targetType||!Array.isArray(rawBinding.value_selector)||rawBinding.value_selector.length!==2||rawBinding.value_selector[0]!=='conversation'||rawBinding.value_selector[1]!==candidate.sourceName)return fail('修正后校验失败，未写入。');
 }catch{return fail('修正后校验失败，未写入。')}
 return {ok:true,text:nextText,nodeId:candidate.nodeId,bindingIndex:candidate.bindingIndex,variable:candidate.variable,fromType:candidate.currentType,toType:candidate.targetType,inserted:candidate.inserted};
}
