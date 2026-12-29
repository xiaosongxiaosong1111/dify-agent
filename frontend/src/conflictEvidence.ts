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
export type MaterialScopeRowView={id:string;title:string;meta:string[]};
export type MaterialScopeView={title:string;summary:string;notes:string[];rows:MaterialScopeRowView[]};
export type QuoteChangeView={kind:string;id:string;previousQuotes:string[];currentQuotes:string[]};
export type SourceChangeRowView={conflictId:string;removed:ConflictSource[];added:ConflictSource[];quoteChanges:QuoteChangeView[];noCommonSource:boolean};
export type SourceChangesView={visible:boolean;title:string;summary:string;notes:string[];rows:SourceChangeRowView[]};

export function describeCheckSource(source:unknown):string{
 if(source==='model')return '模型建议';
 if(source==='manual')return '人工检查';
 if(source==='user_decision')return '用户裁定';
 if(source==='explicit_source_dismissal')return '明确撤销失效来源';
 return '来源无法识别';
}

const isSourceRef=(value:unknown):value is ConflictSource=>{
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const row=value as Record<string,unknown>;
 return typeof row.kind==='string'&&typeof row.id==='string'&&typeof row.quote==='string';
};
const sourceRefList=(value:unknown):ConflictSource[]|null=>{
 if(!Array.isArray(value))return null;
 const rows:ConflictSource[]=[];
 for(const item of value){
  if(!isSourceRef(item))return null;
  rows.push({kind:item.kind,id:item.id,quote:item.quote});
 }
 return rows;
};
const quoteChangeList=(value:unknown):QuoteChangeView[]|null=>{
 if(!Array.isArray(value))return null;
 const rows:QuoteChangeView[]=[];
 for(const item of value){
  if(!item||typeof item!=='object'||Array.isArray(item))return null;
  const row=item as Record<string,unknown>;
  if(typeof row.kind!=='string'||typeof row.id!=='string'||!Array.isArray(row.previous_quotes)||!Array.isArray(row.current_quotes))return null;
  if(!row.previous_quotes.every(line=>typeof line==='string')||!row.current_quotes.every(line=>typeof line==='string'))return null;
  rows.push({kind:row.kind,id:row.id,previousQuotes:[...row.previous_quotes] as string[],currentQuotes:[...row.current_quotes] as string[]});
 }
 return rows;
};
const checkPoint=(value:unknown):{revision:number;source:string}|null=>{
 if(!value||typeof value!=='object'||Array.isArray(value))return null;
 const row=value as Record<string,unknown>;
 if(typeof row.revision!=='number'||!Number.isInteger(row.revision)||row.revision<1)return null;
 if(typeof row.source!=='string'||!row.source)return null;
 return {revision:row.revision,source:row.source};
};

export function describeSourceChanges(raw:unknown,options:{stale?:boolean}={}):SourceChangesView{
 const hidden:SourceChangesView={visible:false,title:'来源变动记录',summary:'',notes:[],rows:[]};
 if(raw===undefined||raw===null)return hidden;
 const unavailable=(detail:string):SourceChangesView=>({
  visible:true,
  title:'来源变动记录（无法核对）',
  summary:detail,
  notes:['读取异常时不推断上次来源、旧引文或当前证据；请只读重载核对。'],
  rows:[],
 });
 if(typeof raw!=='object'||Array.isArray(raw))return unavailable('来源变动记录格式无法识别，未显示。');
 const record=raw as Record<string,unknown>;
 if(record.schema_version!==1||record.kind!=='conflict_source_changes')return unavailable('来源变动记录版本或类型无法识别，未显示。');
 if(record.available===false){
  const reason=typeof record.reason==='string'&&record.reason.trim()?record.reason.trim():'未能核对保存时绑定的历史版本或记录。';
  return {visible:true,title:'来源变动记录（无法核对）',summary:reason,notes:['不推断上次来源、旧引文或当前证据；请核对历史版本后重新检查。'],rows:[]};
 }
 if(record.available!==true)return unavailable('来源变动记录状态无法识别，未显示。');
 const carried=record.carried_by;
 if(carried!==null&&carried!=='user_decision'&&carried!=='explicit_source_dismissal')return unavailable('来源变动记录的沿用方式无法识别，未显示。');
 const previous=checkPoint(record.previous_check),current=checkPoint(record.current_check);
 if(!previous||!current)return unavailable('来源变动记录的上次或本次检查结果修订／来源无法识别，未显示。');
 if(!Array.isArray(record.rows))return unavailable('来源变动记录明细格式无法识别，未显示。');
 const rows:SourceChangeRowView[]=[];
 for(const item of record.rows){
  if(!item||typeof item!=='object'||Array.isArray(item))return unavailable('来源变动记录明细格式无法识别，未显示。');
  const row=item as Record<string,unknown>;
  if(typeof row.conflict_id!=='string'||typeof row.no_common_source!=='boolean')return unavailable('来源变动记录明细格式无法识别，未显示。');
  const removed=sourceRefList(row.removed),added=sourceRefList(row.added),quoteChanges=quoteChangeList(row.quote_changes);
  if(!removed||!added||!quoteChanges)return unavailable('来源变动记录明细格式无法识别，未显示。');
  if(removed.length===0&&added.length===0&&quoteChanges.length===0)continue;
  rows.push({conflictId:row.conflict_id,removed,added,quoteChanges,noCommonSource:row.no_common_source});
 }
 if(rows.length===0)return hidden;
 const title=carried==='user_decision'?'来源变动（上次检查对比，随用户裁定保留）':carried==='explicit_source_dismissal'?'来源变动（上次检查对比，随明确撤销沿用）':'来源变动（最近一次保存前后对比）';
 const summary=`上次检查结果 v${previous.revision}（${describeCheckSource(previous.source)}） → 本次检查结果 v${current.revision}（${describeCheckSource(current.source)}）。`;
 const notes=[
  '仅列出上一轮相同冲突ID的来源变化：旧来源移除／新来源增加或引文变动；未变来源与仅调序不产生新差异。',
  '旧引文只作历史对照，不是当前证据；不按当前文件名、摘要或内容补写旧证据。',
 ];
 if(carried==='user_decision')notes.push('此变动记录由用户裁定沿用上次检查对比，不是裁定后重新生成来源；剩余有变动的条目仍保留该历史对照。');
 if(carried==='explicit_source_dismissal')notes.push('此变动记录由明确撤销失效来源沿用上次检查对比，不是撤销后重新生成来源；剩余有变动的条目仍保留该历史对照。');
 if(options.stale)notes.push('当前检查已过期：以下来源变动和旧引文仅为历史记录，不代表当前需求或材料，也不作为当前证据。');
 return {visible:true,title,summary,notes,rows};
}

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

function historicalEvidence(source:ConflictSource,versions:EvidenceVersion[]|undefined,previousCheck=false):SourceEvidence{
 if(source.kind==='version')return describeVersion(source.id,versions);
 if(source.kind==='material'){
  return {
   title:previousCheck?'上次检查材料来源（仅历史记录）':'历史裁定材料来源（仅历史记录）',
   meta:[`ID：${source.id||'（缺失）'}`],
   limitations:[previousCheck?'上次检查记录仅保留当时来源类型、ID与引文；不按当前材料重新标注名称、摘要或参考方式，也不把现有同名材料当作当时原文。':'历史裁定未保存当时的材料名称、摘要和参考方式；不按当前材料重新标注，也不把现有同名材料当作历史原文。'],
  };
 }
 if(source.kind==='requirement'){
  const known=hasField(source.id),fieldName=known?FIELD_LABELS[source.id]:source.id;
  const limitations=[previousCheck?'上次检查记录仅保留当时来源，不代表当前需求原文，也未按当前需求重新核对。':'历史裁定仅保留当时记录，不代表当前需求原文，也未按当前需求重新核对。'];
  if(!known)limitations.push('字段不在八类需求字段中，无法确认其含义。');
  return {
   title:`${previousCheck?'上次检查需求来源':'历史需求来源'} · ${fieldName}${known?`（${source.id}）`:`（未识别字段名 ${source.id}）`}`,
   meta:[`字段：${source.id}`],
   limitations,
  };
 }
 return {
  title:`${previousCheck?'上次检查来源':'历史裁定来源'} · ${source.kind||'未知'}`,
  meta:[`ID：${source.id||'（缺失）'}`],
  limitations:[previousCheck?'上次检查记录仅保留类型、ID与引文，未按当前任务重新归属。':'历史记录仅保留类型、ID与引文，未按当前任务重新归属。'],
 };
}

export function describeMaterialScope(record:{source?:unknown;material_scope?:unknown}|null|undefined,options:{stale?:boolean}={}):MaterialScopeView{
 if(!record||typeof record!=='object')return {title:'材料检查范围',summary:'尚未读取到冲突检查记录，无法显示材料发送范围。',notes:[],rows:[]};
 const source=typeof record.source==='string'?record.source:'';
 if(source==='manual')return {title:'材料检查范围（人工记录不生成）',summary:'人工检查记录不包含模型实际发送的材料范围；不会为人工记录补造或冒用模型范围。',notes:['人工记录的核查依据以检查说明和来源引文为准，不代表存在逐份材料的模型发送记录。'],rows:[]};
 const raw=record.material_scope;
 if(raw===undefined||raw===null)return {title:'材料检查范围（旧记录未记录）',summary:'这条检查记录未保存当时实际发送给模型的材料范围，不能按当前材料补查、推断或替代。',notes:['未记录不代表全部材料已发送或已核对全文。'],rows:[]};
 if(typeof raw!=='object'||Array.isArray(raw))return {title:'材料检查范围（记录无法识别）',summary:'材料检查范围字段格式无法识别，未显示；不按当前材料补写或猜测。',notes:['未显示不代表已核对全文或业务质量合格。'],rows:[]};
 const scope=raw as Record<string,unknown>;
 if(scope.schema_version!==1||scope.kind!=='model_material_scope')return {title:'材料检查范围（记录无法识别）',summary:'材料检查范围版本或类型无法识别，未显示；不按当前材料补写或猜测。',notes:['未显示不代表已核对全文或业务质量合格。'],rows:[]};
 const count=(value:unknown):number=>typeof value==='number'&&Number.isFinite(value)&&value>=0?Math.floor(value):0;
 const shortText=(value:unknown,limit=160):string|null=>{if(typeof value!=='string')return null;const text=value.trim();if(!text)return null;return text.length>limit?text.slice(0,limit)+'…':text;};
 const statusLabels:Record<string,string>={complete:'完整送审',truncated:'已截断',not_included:'未纳入发送',unparsed:'未解析',empty:'空内容',duplicate_id:'ID重复无法确认'};
 const inputRevision=typeof scope.input_revision==='number'&&Number.isInteger(scope.input_revision)&&scope.input_revision>0?scope.input_revision:null;
 const checkRevision=typeof scope.check_revision==='number'&&Number.isInteger(scope.check_revision)&&scope.check_revision>0?scope.check_revision:null;
 const carried=typeof scope.carried_by==='string'&&scope.carried_by?scope.carried_by:null;
 const rawSummary=scope.summary&&typeof scope.summary==='object'&&!Array.isArray(scope.summary)?scope.summary as Record<string,unknown>:{};
 const total=count(rawSummary.materials_total),complete=count(rawSummary.complete),truncated=count(rawSummary.truncated),notIncluded=count(rawSummary.not_included),unparsed=count(rawSummary.unparsed),empty=count(rawSummary.empty),duplicate=count(rawSummary.duplicate_id);
 const truncatedChars=count(rawSummary.truncated_chars),notIncludedChars=count(rawSummary.not_included_chars),rowsStored=count(rawSummary.rows_stored),rowsOmitted=count(rawSummary.rows_omitted),namesTruncated=count(rawSummary.names_truncated),maxRows=count(scope.max_rows);
 let summary=`检查时共有材料 ${total} 份：完整送审 ${complete}，截断 ${truncated}，未纳入 ${notIncluded}，未解析 ${unparsed}，空内容 ${empty}`;
 if(duplicate)summary+=`，ID重复无法确认 ${duplicate}`;
 summary+='。';
 if(truncated||notIncluded)summary+=`截断共少送 ${truncatedChars} 字，未纳入共 ${notIncludedChars} 字未发送。`;
 if(rowsOmitted)summary+=`逐份明细仅保留前 ${rowsStored} 份，另有 ${rowsOmitted} 份因行数上限未记录${maxRows?`（上限 ${maxRows} 份）`:''}。`;
 if(namesTruncated)summary+=`有 ${namesTruncated} 份材料名称超长已截断。`;
 const notes=[
  '未纳入、未解析、空内容或 ID 重复的材料未发送给模型或无法确认归属；未读内容不代表没有分歧。',
  '此范围只说明本次模型检查实际发送的材料节选，不宣称已核对全文，也不代表业务质量合格。',
 ];
 if(carried){const by=carried==='user_decision'?'用户裁定':carried==='explicit_source_dismissal'?'明确撤销失效来源':'后续记录';notes.push(`此范围沿用原模型检查（模型输入 v${inputRevision??'未记录'}，结果保存 v${checkRevision??'未记录'}），由${by}携带记录；不是裁定或撤销后重新生成的模型范围。`);}
 if(options.stale)notes.push('检查已过期：以上为检查当时保存的范围快照，不按当前材料补写、替换或重新标注。');
 const rows:MaterialScopeRowView[]=[];
 const rawRows=Array.isArray(scope.materials)?scope.materials:[];
 for(const item of rawRows){
  if(!item||typeof item!=='object'||Array.isArray(item))continue;
  const row=item as Record<string,unknown>;
  const status=typeof row.status==='string'&&Object.prototype.hasOwnProperty.call(statusLabels,row.status)?row.status:'';
  const statusLabel=status?statusLabels[status]:'状态无法识别';
  const name=shortText(row.name);
  const id=shortText(row.id,120)??'（缺失）';
  const sha=shortText(row.sha256,80);
  const meta=[`ID：${id}`,`名称：${name??'未记录'}`,`sha256（前12位）：${sha?sha.slice(0,12):'未记录'}`,`参考方式：${referenceModeLabel(row.reference_mode)}`,`发送 ${count(row.sent_chars)} 字／原文本 ${count(row.total_chars)} 字`];
  if(row.name_truncated===true)meta.push('名称超过长度上限，已截断显示');
  if(row.id_truncated===true)meta.push('ID超过长度上限，已截断显示');
  const materialStatus=shortText(row.material_status,64);
  if(materialStatus)meta.push(`材料状态：${materialStatus}`);
  rows.push({id,title:`${statusLabel} · ${name??'名称未记录'}`,meta});
 }
 return {title:`材料检查范围（模型输入 v${inputRevision??'未记录'}，结果保存 v${checkRevision??'未记录'}）`,summary,notes,rows};
}

export function describeSourceEvidence(source:ConflictSource,options:{materials?:EvidenceMaterial[];versions?:EvidenceVersion[];historical?:boolean;previousCheck?:boolean;stale?:boolean}={}):SourceEvidence{
 if(options.historical||options.previousCheck)return historicalEvidence(source,options.versions,!!options.previousCheck);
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
