export type DatasetCatalogState='current'|'stale'|'changed'|'historical'|'missing';
export type DatasetEntryStatus='removed'|'added'|'retained';
export type DatasetDiffState='unchanged'|'same'|'cleared'|'changed';
export type DatasetCatalogRecord={
 state:'matched'|'missing'|'ambiguous';
 name:string|null;
 nameMissing:boolean;
 nameTruncated:boolean;
 description:string|null;
 descriptionMissing:boolean;
 descriptionTruncated:boolean;
 availableDocuments:number|null;
};
export type DatasetEntry={
 id:string;
 status:DatasetEntryStatus;
 duplicate:boolean;
 duplicateCount:number;
 catalog:DatasetCatalogRecord|null;
};
export type DatasetNotice={code:string;id?:string;text:string};
export type DatasetProposalInput={
 proposed:boolean;
 before:unknown;
 after?:unknown;
 snapshot?:unknown;
 catalogState?:DatasetCatalogState;
};
export type DatasetProposalDiff={
 proposed:boolean;
 changed:boolean;
 explicitEmpty:boolean;
 state:DatasetDiffState;
 before:DatasetEntry[];
 after:DatasetEntry[];
 beforeInvalid:boolean;
 afterInvalid:boolean;
 catalogState:DatasetCatalogState;
 catalogUsable:boolean;
 catalogNotice:string|null;
 notices:DatasetNotice[];
};

export const DATASET_NAME_LIMIT=160;
export const DATASET_DESCRIPTION_LIMIT=400;
export const DATASET_DIFF_NOTICES={
 scope:'仅比较任务默认知识库；流程中的独立检索节点保持各自选库。',
 verify:'目录记录仅来自配置依据快照的元数据，请核对选库语义与权限；不代表检索命中、内容正确或已授权。',
};

type CatalogRow={name:string|null;description:string|null;availableDocuments:number|null};
type CatalogIndex={byId:Map<string,CatalogRow[]>};
type Side={ids:string[];invalid:boolean};

function isRecord(value:unknown):value is Record<string,unknown>{
 return typeof value==='object'&&value!==null&&!Array.isArray(value);
}

function clip(value:string,limit:number):{text:string;truncated:boolean}{
 let text='',count=0;
 for(const char of value){
  if(count>=limit)return {text,truncated:true};
  text+=char;count++;
 }
 return {text:value,truncated:false};
}

function readSide(value:unknown):Side{
 if(!Array.isArray(value))return {ids:[],invalid:true};
 const ids:string[]=[];
 let invalid=false;
 for(const item of value){
  if(typeof item==='string')ids.push(item);
  else invalid=true;
 }
 return {ids,invalid};
}

function readCatalog(snapshot:unknown):CatalogIndex|null{
 const rows=Array.isArray(snapshot)?snapshot:isRecord(snapshot)&&Array.isArray(snapshot.datasets)?snapshot.datasets:null;
 if(!rows)return null;
 const byId=new Map<string,CatalogRow[]>();
 for(const raw of rows){
  if(!isRecord(raw))continue;
  const id=raw.id;
  if(typeof id!=='string'||!id.trim())continue;
  const name=typeof raw.name==='string'&&raw.name.trim()?raw.name:null;
  const description=typeof raw.description==='string'&&raw.description.trim()?raw.description:null;
  const count=raw.available_document_count;
  const availableDocuments=typeof count==='number'&&Number.isFinite(count)&&count>=0?count:null;
  const list=byId.get(id)??[];
  list.push({name,description,availableDocuments});
  byId.set(id,list);
 }
 return {byId};
}

function resolveCatalogState(state:DatasetCatalogState,index:CatalogIndex|null):{usable:boolean;notice:string|null}{
 if(state==='missing')return {usable:false,notice:'未提供可用目录快照，仅列出原字段 ID，无法展示名称、描述或可用文档数。'};
 if(state==='stale')return {usable:false,notice:'目录快照已过期，不把可能变化的当前目录当作原依据；仅列出原字段 ID。'};
 if(state==='changed')return {usable:false,notice:'目录快照已更换或任务依据已变化，不把新目录当作原依据；仅列出原字段 ID。'};
 if(state==='historical')return {usable:false,notice:'这是历史方案记录，不把当前目录当作原依据；仅列出原字段 ID。'};
 if(!index)return {usable:false,notice:'当前快照未包含可读的知识库目录记录，仅列出原字段 ID，无法展示名称、描述或可用文档数。'};
 return {usable:true,notice:null};
}

function catalogRecordFor(id:string,index:CatalogIndex):DatasetCatalogRecord{
 const rows=index.byId.get(id)??[];
 if(rows.length===0)return {state:'missing',name:null,nameMissing:false,nameTruncated:false,description:null,descriptionMissing:false,descriptionTruncated:false,availableDocuments:null};
 if(rows.length>1)return {state:'ambiguous',name:null,nameMissing:false,nameTruncated:false,description:null,descriptionMissing:false,descriptionTruncated:false,availableDocuments:null};
 const row=rows[0];
 const name=row.name===null?null:clip(row.name,DATASET_NAME_LIMIT);
 const description=row.description===null?null:clip(row.description,DATASET_DESCRIPTION_LIMIT);
 return {
  state:'matched',
  name:name?name.text:null,
  nameMissing:row.name===null,
  nameTruncated:name?name.truncated:false,
  description:description?description.text:null,
  descriptionMissing:row.description===null,
  descriptionTruncated:description?description.truncated:false,
  availableDocuments:row.availableDocuments,
 };
}

function countIds(ids:string[]):Map<string,number>{
 const counts=new Map<string,number>();
 for(const id of ids)counts.set(id,(counts.get(id)??0)+1);
 return counts;
}

function sameRawList(left:unknown,right:unknown):boolean{
 if(!Array.isArray(left)||!Array.isArray(right)||left.length!==right.length)return false;
 for(let index=0;index<left.length;index++){
  if(left[index]!==right[index])return false;
 }
 return true;
}

export function datasetStatusLabel(status:DatasetEntryStatus):string{
 return status==='removed'?'已移除':status==='added'?'新增':'保留';
}

export function datasetChangeLabel(state:DatasetDiffState):string{
 if(state==='unchanged')return '未提议修改：保留当前默认知识库。';
 if(state==='same')return '提议值与当前一致：保留当前设置。';
 if(state==='cleared')return '明确清空：拟议值为空数组，不选任何知识库。';
 return '拟议修改：目录记录按各自原顺序列出。';
}

export function buildDatasetProposalDiff(input:DatasetProposalInput):DatasetProposalDiff{
 const proposed=input.proposed===true;
 const beforeSide=readSide(input.before);
 const afterSide=proposed?readSide(input.after):{ids:[],invalid:false};
 const beforeCounts=countIds(beforeSide.ids);
 const afterCounts=countIds(afterSide.ids);
 const beforeSet=new Set(beforeSide.ids);
 const afterSet=new Set(afterSide.ids);
 const catalogState:DatasetCatalogState=input.catalogState??'missing';
 const catalogIndex=catalogState==='current'?readCatalog(input.snapshot):null;
 const resolved=resolveCatalogState(catalogState,catalogIndex);
 const catalogUsable=resolved.usable;
 const makeEntries=(ids:string[],counts:Map<string,number>,statusFor:(id:string)=>DatasetEntryStatus):DatasetEntry[]=>
  ids.map(id=>{
   const duplicateCount=counts.get(id)??0;
   return {
    id,
    status:statusFor(id),
    duplicate:duplicateCount>1,
    duplicateCount,
    catalog:catalogUsable&&catalogIndex?catalogRecordFor(id,catalogIndex):null,
   };
  });
 const before=makeEntries(beforeSide.ids,beforeCounts,id=>proposed&&!afterSet.has(id)?'removed':'retained');
 const after=proposed?makeEntries(afterSide.ids,afterCounts,id=>beforeSet.has(id)?'retained':'added'):[];
 const changed=proposed&&!sameRawList(input.before,input.after);
 const explicitEmpty=proposed&&Array.isArray(input.after)&&input.after.length===0;
 const state:DatasetDiffState=!proposed?'unchanged':explicitEmpty?'cleared':changed?'changed':'same';
 const notices:DatasetNotice[]=[];
 const seen=new Set<string>();
 const push=(code:string,id:string|undefined,text:string)=>{
  const key=code+'|'+(id??'');
  if(seen.has(key))return;
  seen.add(key);
  notices.push({code,...(id===undefined?{}:{id}),text});
 };
 if(beforeSide.invalid)push('invalid-value','current','当前知识库字段含非文本项或不是列表；仅列出实际文本 ID，其他值不作解释。');
 if(proposed&&afterSide.invalid)push('invalid-value','proposed','拟议知识库字段含非文本项或不是列表；仅列出实际文本 ID，其他值不作解释。');
 const duplicateOrder=[...beforeSide.ids,...afterSide.ids];
 for(const id of duplicateOrder){
  const inBefore=beforeCounts.get(id)??0,inAfter=afterCounts.get(id)??0;
  if(inBefore<=1&&inAfter<=1)continue;
  if(inBefore>1&&inAfter>1)push('duplicate-id',id,`当前与拟议值均含重复 ID：${id}（当前 ${inBefore} 次，拟议 ${inAfter} 次）；按原值逐条保留，未合并。`);
  else if(inBefore>1)push('duplicate-id',id,`当前值含重复 ID：${id}（${inBefore} 次）；按原值逐条保留，未合并。`);
  else push('duplicate-id',id,`拟议值含重复 ID：${id}（${inAfter} 次）；按原值逐条保留，未合并。`);
 }
 if(catalogUsable){
  for(const item of [...before,...after]){
   const record=item.catalog;
   if(!record)continue;
   if(!item.id.trim()){push('id-blank',item.id,`含空白知识库 ID：${JSON.stringify(item.id)}（原样列出，未匹配目录）。`);continue;}
   if(record.state==='missing'){push('catalog-missing',item.id,`目录未找到该 ID：${item.id}`);continue;}
   if(record.state==='ambiguous'){push('catalog-ambiguous',item.id,`目录中该 ID 出现多次，不取第一条：${item.id}`);continue;}
   if(record.nameMissing)push('name-missing',item.id,`目录记录未提供名称：${item.id}`);
   if(record.descriptionMissing)push('description-missing',item.id,`目录记录未提供描述：${item.id}`);
   if(record.availableDocuments===null)push('documents-unknown',item.id,`可用文档数未知：${item.id}`);
   else if(record.availableDocuments===0)push('documents-zero',item.id,`目录显示无可用文档：${item.id}`);
  }
 }
 return {
  proposed,changed,explicitEmpty,state,before,after,
  beforeInvalid:beforeSide.invalid,afterInvalid:proposed&&afterSide.invalid,
  catalogState,catalogUsable,catalogNotice:resolved.notice,notices,
 };
}
