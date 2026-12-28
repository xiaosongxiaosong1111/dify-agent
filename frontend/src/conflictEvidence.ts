export type ConflictSource={kind:string;id:string;quote:string};
export type EvidenceMaterial={id:string;name?:string;filename?:string;sha256?:string;reference_mode?:string|null;status?:string};
export type EvidenceVersion={id:string;revision?:number};
export type ConflictContext={taskId:string;revision:number};

const FIELD_LABELS:Record<string,string>={
 goal:'目标',audience:'服务对象',input:'输入',output:'输出',
 rules:'业务规则',knowledge:'知识与依赖',exceptions:'异常处理',tests:'验收要求',
};
const hasField=(field:string)=>Object.prototype.hasOwnProperty.call(FIELD_LABELS,field);
export const requirementFieldLabel=(field:string)=>hasField(field)?FIELD_LABELS[field]:field;

export type SourceEvidence={title:string;meta:string[];limitations:string[]};

export function stateMatchesTask(value:{task_id?:unknown;revision?:unknown}|null|undefined, expected:ConflictContext):boolean{
 if(!value||typeof value!=='object')return false;
 return value.task_id===expected.taskId&&typeof value.revision==='number'&&Number.isInteger(value.revision)&&value.revision===expected.revision;
}

export function loadResponseUsable(value:unknown,expected:ConflictContext,requestSeq:number,latestSeq:number,localDirty:boolean):boolean{
 if(localDirty||!Number.isInteger(requestSeq)||requestSeq!==latestSeq||!value||typeof value!=='object')return false;
 const row=value as {task_id?:unknown;revision?:unknown};
 return stateMatchesTask(row,expected);
}

export function postResultUsable(current:ConflictContext,value:unknown):value is {id:string;revision:number}{
 if(!value||typeof value!=='object')return false;
 const row=value as {id?:unknown;revision?:unknown};
 return row.id===current.taskId&&typeof row.revision==='number'&&Number.isInteger(row.revision)&&row.revision>=current.revision;
}

const textValue=(value:unknown)=>typeof value==='string'&&value.trim()?value.trim():null;
const materialName=(material:EvidenceMaterial)=>textValue(material.filename)??textValue(material.name);

function referenceModeLabel(mode:unknown):string{
 if(mode===null||mode===undefined||mode==='')return '未设置';
 if(mode==='borrow')return '借鉴';
 if(mode==='preserve')return '保留指定部分';
 if(mode==='replicate')return '严格复现';
 return typeof mode==='string'?`未识别的引用方式（${mode}）`:'未设置';
}

function shaPrefix(sha:unknown):string{
 const value=textValue(sha);
 return value?value.slice(0,12):'未记录';
}

function describeVersion(id:string,versions:EvidenceVersion[]|undefined):SourceEvidence{
 const meta=[`ID：${id}`];
 const at=id.lastIndexOf(':');
 if(at<=0||at===id.length-1){
  return {title:'历史版本来源（格式无效）',meta,limitations:['版本来源须为 versionId:field，当前ID无法识别；不借用其他版本、需求或材料替代。']};
 }
 const versionId=id.slice(0,at),field=id.slice(at+1);
 const known=hasField(field),fieldName=known?FIELD_LABELS[field]:field;
 const details=[`版本ID：${versionId}`,`字段：${fieldName}${known?`（${field}）`:`（未识别的字段名 ${field}）`}`];
 const limitations:string[]=[];
 if(!known)limitations.push('字段不在八类需求字段中，无法确认其含义。');
 if(!Array.isArray(versions)){
  limitations.push('当前任务未提供版本记录，无法核对历史修订。');
  return {title:'历史版本来源（无法核对）',meta:details,limitations};
 }
 const matches=versions.filter(version=>version&&typeof version==='object'&&version.id===versionId);
 if(matches.length===0){
  limitations.push('当前任务版本记录中未找到该版本ID，无法确认修订；不借用当前需求或材料替代。');
  return {title:'历史版本来源（未找到记录）',meta:details,limitations};
 }
 if(matches.length>1){
  limitations.push('版本记录存在重复ID，无法唯一确认修订。');
  return {title:'历史版本来源（ID重复）',meta:details,limitations};
 }
 const revision=matches[0].revision;
 const revisionKnown=typeof revision==='number'&&Number.isInteger(revision);
 if(!revisionKnown)limitations.push('该版本记录缺少修订号，无法确认来源版本。');
 return {title:`历史版本 ${revisionKnown?`v${revision}`:'修订未记录'} · ${fieldName}`,meta:details,limitations};
}

function describeMaterial(id:string,materials:EvidenceMaterial[]|undefined):SourceEvidence{
 if(!id.trim())return {title:'材料来源（ID缺失）',meta:['ID：（缺失）'],limitations:['来源缺少材料ID，无法定位；不能按同名或当前列表猜测。']};
 if(!Array.isArray(materials))return {title:'材料来源（无法核对）',meta:[`ID：${id}`],limitations:['当前任务未提供材料列表，无法核对材料名称、摘要与参考方式；不猜测缺失字段。']};
 const matches=materials.filter(material=>material&&typeof material==='object'&&material.id===id);
 if(matches.length===0){
  return {title:'材料来源（当前任务未找到）',meta:[`ID：${id}`],limitations:['该ID不在当前任务材料中，可能已删除或来自旧修订；不能用同名新材料替代旧证据。']};
 }
 if(matches.length>1){
  return {title:'材料来源（ID重复）',meta:[`ID：${id}`],limitations:[`当前任务有 ${matches.length} 份材料使用同一ID，无法唯一定位；不显示名称、摘要或参考方式，也不猜测归属。`]};
 }
 const material=matches[0],name=materialName(material),limitations:string[]=[];
 const statusRecorded=typeof material.status==='string'&&material.status.length>0;
 if(!statusRecorded)limitations.push('材料状态未记录，无法确认它仍是可解析来源。');
 else if(material.status!=='parsed')limitations.push(`材料当前状态为「${material.status}」，不是已解析的可核对来源。`);
 const meta=[`名称：${name??'未记录'}`,`ID：${id}`];
 if(name){
  const sameNameCount=materials.filter(item=>item&&typeof item==='object'&&materialName(item)===name).length;
  if(sameNameCount>1)meta.push(`同名材料 ${sameNameCount} 份，请按 ID／sha256 区分`);
 }
 meta.push(`sha256（前12位）：${shaPrefix(material.sha256)}`,`参考方式：${referenceModeLabel(material.reference_mode)}`);
 return {title:`材料来源${name?` · ${name}`:''}`,meta,limitations};
}

function describeRequirement(id:string):SourceEvidence{
 const known=hasField(id),fieldName=known?FIELD_LABELS[id]:id;
 return {
  title:`需求字段 · ${fieldName}${known?`（${id}）`:`（未识别字段名 ${id}）`}`,
  meta:[`字段：${id}`],
  limitations:known?[]:['字段不在八类需求字段中，无法确认其含义。'],
 };
}

function historicalEvidence(source:ConflictSource,versions:EvidenceVersion[]|undefined):SourceEvidence{
 if(source.kind==='version')return describeVersion(source.id,versions);
 if(source.kind==='material'){
  return {
   title:'历史裁定材料来源（仅历史记录）',
   meta:[`ID：${source.id||'（缺失）'}`],
   limitations:['历史裁定未保存当时的材料名称、摘要和参考方式；不按当前材料重新标注，也不把现有同名材料当作历史原文。'],
  };
 }
 if(source.kind==='requirement'){
  const known=hasField(source.id),fieldName=known?FIELD_LABELS[source.id]:source.id;
  const limitations=['历史裁定仅保留当时记录，不代表当前需求原文，也未按当前需求重新核对。'];
  if(!known)limitations.push('字段不在八类需求字段中，无法确认其含义。');
  return {
   title:`历史需求来源 · ${fieldName}${known?`（${source.id}）`:`（未识别字段名 ${source.id}）`}`,
   meta:[`字段：${source.id}`],
   limitations,
  };
 }
 return {
  title:`历史裁定来源 · ${source.kind||'未知'}`,
  meta:[`ID：${source.id||'（缺失）'}`],
  limitations:['历史记录仅保留类型、ID与引文，未按当前任务重新归属。'],
 };
}

export function describeSourceEvidence(source:ConflictSource,options:{materials?:EvidenceMaterial[];versions?:EvidenceVersion[];historical?:boolean;stale?:boolean}={}):SourceEvidence{
 if(options.historical)return historicalEvidence(source,options.versions);
 if(options.stale&&source.kind==='material'){
  return {
   title:'旧材料来源（检查已过期）',
   meta:[`ID：${source.id||'（缺失）'}`],
   limitations:['来源已变：当前检查基于旧修订，以下仅显示旧引文与ID，不按当前同ID材料标注名称、摘要或参考方式，也不能改用同名新材料冒充旧证据；请重新核对保存。'],
  };
 }
 if(source.kind==='material')return describeMaterial(source.id,options.materials);
 if(source.kind==='version')return describeVersion(source.id,options.versions);
 if(source.kind==='requirement')return describeRequirement(source.id);
 return {
  title:'来源类型无法识别',
  meta:[`ID：${source.id||'（缺失）'}`],
  limitations:['无法识别的来源类型，不能对应到当前需求、材料或已确认版本。'],
 };
}
