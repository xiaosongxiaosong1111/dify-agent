const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {
 buildDatasetProposalDiff,
 datasetChangeLabel,
 datasetStatusLabel,
 DATASET_DIFF_NOTICES,
 DATASET_NAME_LIMIT,
 DATASET_DESCRIPTION_LIMIT,
}=require('../src/datasetProposalDiff.ts');

let passed=0;
function check(fn){fn();passed++}
function deepFreeze(value){
 if(value&&typeof value==='object'&&!Object.isFrozen(value)){
  Object.freeze(value);
  for(const key of Object.keys(value))deepFreeze(value[key]);
 }
 return value;
}
const CATALOG=[
 {id:'kb_product',name:'业务资料',description:'产品规格说明',document_count:2,available_document_count:2},
 {id:'kb_hr',name:'业务资料',description:'内部人事制度，不属于客户售后范围',document_count:3,available_document_count:3},
 {id:'kb_returns',name:'业务资料',description:'退货流程及期限',document_count:1,available_document_count:1},
];
const SNAPSHOT={datasets:CATALOG};
const build=(patch={})=>buildDatasetProposalDiff({proposed:true,before:[],after:[],snapshot:SNAPSHOT,catalogState:'current',...patch});
const codes=(result)=>result.notices.map(item=>item.code);
const byId=(entries)=>Object.fromEntries(entries.map(item=>[item.id,item]));

check(()=>{
 const result=build({before:['kb_hr'],after:['kb_product']});
 assert.equal(result.state,'changed');
 assert.equal(result.changed,true);
 assert.equal(result.explicitEmpty,false);
 assert.equal(result.catalogUsable,true);
 assert.deepEqual(result.notices,[]);
 assert.deepEqual(result.before.map(item=>({id:item.id,status:item.status,name:item.catalog.name,description:item.catalog.description,available:item.catalog.availableDocuments})),[
  {id:'kb_hr',status:'removed',name:'业务资料',description:'内部人事制度，不属于客户售后范围',available:3},
 ]);
 assert.deepEqual(result.after.map(item=>({id:item.id,status:item.status,name:item.catalog.name,description:item.catalog.description,available:item.catalog.availableDocuments})),[
  {id:'kb_product',status:'added',name:'业务资料',description:'产品规格说明',available:2},
 ]);
 assert.equal(datasetStatusLabel('removed'),'已移除');
 assert.equal(datasetStatusLabel('added'),'新增');
 assert.equal(datasetStatusLabel('retained'),'保留');
});

check(()=>{
 const snapshot={datasets:[...CATALOG,{id:'kb_new',name:'新增资料',description:'新增范围',available_document_count:1}]};
 const result=build({before:['kb_product','kb_hr','kb_returns'],after:['kb_returns','kb_new','kb_product'],snapshot});
 assert.deepEqual(result.before.map(item=>[item.id,item.status]),[
  ['kb_product','retained'],['kb_hr','removed'],['kb_returns','retained'],
 ]);
 assert.deepEqual(result.after.map(item=>[item.id,item.status]),[
  ['kb_returns','retained'],['kb_new','added'],['kb_product','retained'],
 ]);
 assert.equal(result.changed,true);
});

check(()=>{
 const result=build({before:['kb_product','kb_hr'],after:['kb_hr','kb_product']});
 assert.deepEqual(result.before.map(item=>[item.id,item.status]),[['kb_product','retained'],['kb_hr','retained']]);
 assert.deepEqual(result.after.map(item=>[item.id,item.status]),[['kb_hr','retained'],['kb_product','retained']]);
 assert.equal(result.changed,true);
 assert.equal(result.state,'changed');
});

check(()=>{
 const cleared=build({before:['kb_product'],after:[]});
 assert.equal(cleared.state,'cleared');
 assert.equal(cleared.explicitEmpty,true);
 assert.equal(cleared.changed,true);
 assert.equal(cleared.after.length,0);
 assert.equal(cleared.before[0].status,'removed');
 assert.equal(datasetChangeLabel(cleared.state),'明确清空：拟议值为空数组，不选任何知识库。');

 const omitted=buildDatasetProposalDiff({proposed:false,before:['kb_product'],after:['kb_hr'],snapshot:SNAPSHOT,catalogState:'current'});
 assert.equal(omitted.state,'unchanged');
 assert.equal(omitted.explicitEmpty,false);
 assert.equal(omitted.changed,false);
 assert.deepEqual(omitted.before.map(item=>[item.id,item.status]),[['kb_product','retained']]);
 assert.equal(omitted.after.length,0);
 assert.equal(datasetChangeLabel(omitted.state),'未提议修改：保留当前默认知识库。');
});

check(()=>{
 for(const [state,word] of [['stale','已过期'],['changed','已更换'],['historical','历史方案'],['missing','未提供可用目录快照']]){
  const result=build({before:['kb_product'],after:['kb_product'],catalogState:state});
  assert.equal(result.catalogUsable,false,state);
  assert.equal(result.catalogState,state);
  assert.ok(result.catalogNotice.includes(word),state);
  assert.equal(result.before[0].catalog,null);
  assert.equal(result.after[0].catalog,null);
  assert.deepEqual(result.notices,[]);
  for(const hidden of ['业务资料','产品规格说明'])assert.ok(!JSON.stringify(result).includes(hidden),state);
 }
 const unreadable=build({before:['kb_product'],after:['kb_product'],snapshot:{errors:['x']}});
 assert.equal(unreadable.catalogUsable,false);
 assert.ok(unreadable.catalogNotice.includes('未包含可读'));
 assert.equal(unreadable.before[0].catalog,null);

 const missing=build({before:['kb_product','unknown_kb'],after:['kb_product']});
 assert.equal(missing.catalogUsable,true);
 assert.equal(byId(missing.before).unknown_kb.catalog.state,'missing');
 assert.deepEqual(codes(missing),['catalog-missing']);
 assert.ok(missing.notices[0].text.includes('unknown_kb'));

 const duplicateCatalog=build({before:['dup'],after:['dup'],snapshot:{datasets:[
  {id:'dup',name:'第一条记录',description:'第一条描述',available_document_count:5},
  {id:'dup',name:'第二条记录',description:'第二条描述',available_document_count:1},
 ]}});
 assert.equal(duplicateCatalog.before[0].catalog.state,'ambiguous');
 assert.equal(duplicateCatalog.before[0].catalog.name,null);
 assert.deepEqual(codes(duplicateCatalog),['catalog-ambiguous']);
 for(const hidden of ['第一条记录','第一条描述','第二条记录','第二条描述'])assert.ok(!JSON.stringify(duplicateCatalog).includes(hidden));
});

check(()=>{
 const snapshot={datasets:[
  {id:'zero',name:'空库',description:'无可用文档',available_document_count:0},
  {id:'unknown',name:'未知库',description:'缺数量',document_count:4},
  {id:'positive',name:'有文库',description:'有可用文档',available_document_count:2},
 ]};
 const result=build({before:['zero','unknown','positive'],after:['zero','unknown','positive'],snapshot});
 const entries=byId(result.before);
 assert.equal(entries.zero.catalog.availableDocuments,0);
 assert.equal(entries.unknown.catalog.availableDocuments,null);
 assert.equal(entries.positive.catalog.availableDocuments,2);
 assert.deepEqual(codes(result),['documents-zero','documents-unknown']);
 assert.ok(result.notices.find(n=>n.code==='documents-zero').text.includes('无可用文档'));
 assert.ok(result.notices.find(n=>n.code==='documents-unknown').text.includes('未知'));
});

check(()=>{
 const snapshot={datasets:[
  {id:'no_name',description:'只有描述',available_document_count:1},
  {id:'no_desc',name:'只有名称',available_document_count:1},
  {id:'blank',name:'   ',description:'',available_document_count:1},
 ]};
 const result=build({before:['no_name','no_desc','blank'],after:['no_name','no_desc','blank'],snapshot});
 const entries=byId(result.before);
 assert.equal(entries.no_name.catalog.nameMissing,true);
 assert.equal(entries.no_name.catalog.descriptionMissing,false);
 assert.equal(entries.no_name.catalog.description,'只有描述');
 assert.equal(entries.no_desc.catalog.nameMissing,false);
 assert.equal(entries.no_desc.catalog.name,'只有名称');
 assert.equal(entries.no_desc.catalog.descriptionMissing,true);
 assert.equal(entries.blank.catalog.nameMissing,true);
 assert.equal(entries.blank.catalog.descriptionMissing,true);
 const names=result.notices.filter(n=>n.code==='name-missing').map(n=>n.id).sort();
 const descriptions=result.notices.filter(n=>n.code==='description-missing').map(n=>n.id).sort();
 assert.deepEqual(names,['blank','no_name']);
 assert.deepEqual(descriptions,['blank','no_desc']);
});

check(()=>{
 const before=build({before:['kb_product','kb_product'],after:['kb_product']});
 assert.equal(before.before.length,2);
 assert.deepEqual(before.before.map(item=>[item.id,item.status,item.duplicate,item.duplicateCount]),[
  ['kb_product','retained',true,2],['kb_product','retained',true,2],
 ]);
 assert.equal(before.after[0].duplicate,false);
 assert.deepEqual(codes(before),['duplicate-id']);
 assert.ok(before.notices[0].text.includes('当前值含重复 ID'));
 assert.ok(before.notices[0].text.includes('未合并'));

 const after=build({before:['kb_product'],after:['kb_product','kb_product']});
 assert.equal(after.after.length,2);
 assert.deepEqual(after.after.map(item=>[item.status,item.duplicate,item.duplicateCount]),[
  ['retained',true,2],['retained',true,2],
 ]);
 assert.ok(after.notices[0].text.includes('拟议值含重复 ID'));

 const both=build({before:['kb_product','kb_product'],after:['kb_product','kb_product']});
 assert.ok(both.notices[0].text.includes('当前与拟议值均含重复 ID'));
});

check(()=>{
 const specialId='id<&>"\'</code>';
 const specialName='<b>名称</b>&"\'';
 const specialDescription='<script>alert("x")</script>\n第二行 & "引号"';
 const snapshot={datasets:[{
  id:specialId,name:specialName,description:specialDescription,available_document_count:1,
  permission:'PRIVATE_PERMISSION',embedding_model:'SECRET_MODEL',unknown_field:{secret:'SECRET_EXTRA'},
 }],snapshot_secret:'SECRET_SNAPSHOT'};
 const input={proposed:true,before:[specialId],after:[specialId],snapshot,catalogState:'current'};
 const copy=JSON.parse(JSON.stringify(input));
 deepFreeze(input);
 const result=buildDatasetProposalDiff(input);
 assert.deepEqual(input,copy);
 assert.equal(result.before[0].id,specialId);
 assert.equal(result.before[0].catalog.name,specialName);
 assert.equal(result.before[0].catalog.description,specialDescription);
 const text=JSON.stringify(result);
 for(const hidden of ['PRIVATE_PERMISSION','SECRET_MODEL','SECRET_EXTRA','SECRET_SNAPSHOT'])assert.ok(!text.includes(hidden),hidden);

 const source=fs.readFileSync(path.join(__dirname,'..','src','ConfigurationProposalPanel.tsx'),'utf8');
 assert.ok(!source.includes('dangerouslySetInnerHTML'));
 assert.ok(source.includes('buildDatasetProposalDiff'));
 assert.ok(source.includes('目录记录'));
 assert.ok(source.includes('模型理由'));
 assert.ok(source.includes('DATASET_DIFF_NOTICES.scope'));
 assert.ok(source.includes('DATASET_DIFF_NOTICES.verify'));
 assert.ok(source.includes("state.record?.status!=='proposed'?'historical'"));
 assert.ok(source.includes("state.stale?'changed'"));
 assert.ok(source.includes("!snapshotUsable?'stale':'current'"));
 assert.ok(source.includes("const snapshotUsable=!!state?.snapshot&&state.snapshot_current&&!snapshotIsExpired"));
 assert.ok(source.includes("const snapshotIsExpired=snapshot?snapshotExpired(snapshot,nowMs):false"));
 assert.ok(source.includes('知识库选择 · 未提议修改'));
});

check(()=>{
 const longId='kb_'+'i'.repeat(200)+'<&>';
 const longName='名'.repeat(DATASET_NAME_LIMIT+50);
 const longDescription='述'.repeat(DATASET_DESCRIPTION_LIMIT+100);
 const snapshot={datasets:[{id:longId,name:longName,description:longDescription,available_document_count:2}]};
 const input={proposed:true,before:[],after:[longId],snapshot,catalogState:'current'};
 const copy=JSON.parse(JSON.stringify(input));
 deepFreeze(input);
 const result=buildDatasetProposalDiff(input);
 assert.deepEqual(input,copy);
 const entry=result.after[0];
 assert.equal(entry.id,longId);
 assert.equal(entry.catalog.name.length,DATASET_NAME_LIMIT);
 assert.equal(entry.catalog.nameTruncated,true);
 assert.equal(entry.catalog.description.length,DATASET_DESCRIPTION_LIMIT);
 assert.equal(entry.catalog.descriptionTruncated,true);
 assert.ok(!JSON.stringify(result).includes(longName));
 assert.ok(!JSON.stringify(result).includes(longDescription));
});

check(()=>{
 const result=build({before:'kb_product',after:['kb_product']});
 assert.equal(result.beforeInvalid,true);
 assert.equal(result.afterInvalid,false);
 assert.ok(codes(result).includes('invalid-value'));
 const resultAfter=build({before:['kb_product'],after:[1,'kb_product']});
 assert.equal(resultAfter.afterInvalid,true);
 assert.deepEqual(resultAfter.after.map(item=>item.id),['kb_product']);
 assert.ok(codes(resultAfter).includes('invalid-value'));
});

console.log(JSON.stringify({passed,failed:0}));
