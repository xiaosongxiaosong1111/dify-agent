const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {
 describeSourceEvidence,describeMaterialScope,describeSourceChanges,describeCheckSource,loadResponseUsable,postResultUsable,stateMatchesTask,
}=require('../src/conflictEvidence.ts');

let passed=0;
function check(fn){fn();passed++}
function deepFreeze(value){
 if(value&&typeof value==='object'&&!Object.isFrozen(value)){
  Object.freeze(value);
  for(const key of Object.keys(value))deepFreeze(value[key]);
 }
 return value;
}
const source=(patch={})=>({kind:'material',id:'m-old',quote:'退款期限为 7 天。',...patch});

check(()=>{
 const materials=deepFreeze([
  {id:'m-old',name:'退款政策.md',filename:'退款政策.md',sha256:'111111111111aaaa',reference_mode:'borrow',status:'parsed',text:'材料正文不得显示'},
  {id:'m-new',name:'退款政策.md',filename:'退款政策.md',sha256:'222222222222bbbb',reference_mode:'preserve',status:'parsed'},
 ]);
 const old=describeSourceEvidence(source(),{materials});
 assert.equal(old.title,'材料来源 · 退款政策.md');
 assert(old.meta.includes('名称：退款政策.md'));
 assert(old.meta.includes('同名材料 2 份，请按 ID／sha256 区分'));
 assert(old.meta.includes('ID：m-old'));
 assert(old.meta.includes('sha256（前12位）：111111111111'));
 assert(old.meta.includes('参考方式：借鉴'));
 assert.deepEqual(old.limitations,[]);
 assert(!JSON.stringify(old).includes('材料正文不得显示'));
 assert(!JSON.stringify(old).includes('m-new'));
 const fresh=describeSourceEvidence(source({id:'m-new',quote:'退款期限为 30 天。'}),{materials});
 assert(fresh.meta.includes('ID：m-new'));
 assert(fresh.meta.includes('sha256（前12位）：222222222222'));
 assert(fresh.meta.includes('参考方式：保留指定部分'));
 assert(!JSON.stringify(fresh).includes('m-old'));
});

check(()=>{
 const materials=deepFreeze([
  {id:'m-new',name:'退款政策.md',sha256:'222222222222bbbb',reference_mode:'preserve',status:'parsed'},
 ]);
 const gone=describeSourceEvidence(source(),{materials});
 assert.equal(gone.title,'材料来源（当前任务未找到）');
 assert(gone.meta.includes('ID：m-old'));
 assert(gone.limitations.some(line=>line.includes('不能用同名新材料替代旧证据')));
 const text=JSON.stringify(gone);
 assert(!text.includes('退款政策.md')&&!text.includes('m-new')&&!text.includes('222222222222'));
 const missing=describeSourceEvidence(source({id:''}),{materials});
 assert.equal(missing.title,'材料来源（ID缺失）');
 assert(missing.limitations.length>0);
 const noList=describeSourceEvidence(source(),{});
 assert.equal(noList.title,'材料来源（无法核对）');
 assert(noList.limitations.some(line=>line.includes('未提供材料列表')));
});

check(()=>{
 const duplicate=deepFreeze([
  {id:'m-dup',name:'甲.md',sha256:'aaaaaaaaaaaa1111',reference_mode:'borrow',status:'parsed'},
  {id:'m-dup',name:'乙.md',sha256:'bbbbbbbbbbbb2222',reference_mode:'replicate',status:'parsed'},
 ]);
 const sameId=describeSourceEvidence(source({id:'m-dup'}),{materials:duplicate});
 assert.equal(sameId.title,'材料来源（ID重复）');
 assert(sameId.meta.includes('ID：m-dup'));
 assert(sameId.limitations.some(line=>line.includes('2 份材料使用同一ID')));
 const text=JSON.stringify(sameId);
 assert(!text.includes('甲.md')&&!text.includes('乙.md')&&!text.includes('aaaaaaaa')&&!text.includes('bbbbbbbb'));
 const unparsed=describeSourceEvidence(source({id:'m-bad'}),{materials:[{id:'m-bad',name:'未读.pdf',status:'needs_input'}]});
 assert(unparsed.limitations.some(line=>line.includes('needs_input')));
 const unknownStatus=describeSourceEvidence(source({id:'m-unknown'}),{materials:[{id:'m-unknown',name:'未知.md'}]});
 assert(unknownStatus.limitations.some(line=>line.includes('状态未记录')));
 const minimal=describeSourceEvidence(source({id:'m-min'}),{materials:[{id:'m-min',status:'parsed'}]});
 assert(minimal.meta.includes('名称：未记录'));
 assert(minimal.meta.includes('sha256（前12位）：未记录'));
 assert(minimal.meta.includes('参考方式：未设置'));
 assert(!minimal.meta.some(line=>line.includes('同名材料')));
});

check(()=>{
 const versions=deepFreeze([{id:'ver-1',revision:4}]);
 const matched=describeSourceEvidence({kind:'version',id:'ver-1:rules',quote:'旧规则'},{versions});
 assert.equal(matched.title,'历史版本 v4 · 业务规则');
 assert(matched.meta.includes('版本ID：ver-1'));
 assert(matched.meta.includes('字段：业务规则（rules）'));
 assert.deepEqual(matched.limitations,[]);
 const absent=describeSourceEvidence({kind:'version',id:'ver-x:rules',quote:'旧规则'},{versions});
 assert.equal(absent.title,'历史版本来源（未找到记录）');
 assert(absent.limitations.some(line=>line.includes('未找到该版本ID')));
 assert(!JSON.stringify(absent).includes('ver-1'));
 const malformed=describeSourceEvidence({kind:'version',id:'ver-1',quote:'旧规则'},{versions});
 assert.equal(malformed.title,'历史版本来源（格式无效）');
 const noVersions=describeSourceEvidence({kind:'version',id:'ver-1:knowledge',quote:'旧知识'},{});
 assert.equal(noVersions.title,'历史版本来源（无法核对）');
 assert(noVersions.meta.includes('字段：知识与依赖（knowledge）'));
 const badField=describeSourceEvidence({kind:'version',id:'ver-1:other',quote:'旧值'},{versions});
 assert(badField.limitations.some(line=>line.includes('字段不在八类需求字段中')));
});

check(()=>{
 const materials=deepFreeze([{id:'m-old',name:'退款政策.md',sha256:'111111111111aaaa',status:'parsed'}]);
 const historical=describeSourceEvidence(source(),{materials,versions:[],historical:true});
 assert.equal(historical.title,'历史裁定材料来源（仅历史记录）');
 assert(historical.meta.includes('ID：m-old'));
 assert(historical.limitations.some(line=>line.includes('不按当前材料重新标注')));
 const text=JSON.stringify(historical);
 assert(!text.includes('退款政策.md')&&!text.includes('111111111111'));
 const oldRequirement=describeSourceEvidence({kind:'requirement',id:'rules',quote:'旧规则'},{materials,historical:true});
 assert(oldRequirement.title.includes('业务规则'));
 assert(oldRequirement.limitations.some(line=>line.includes('不代表当前需求原文')));
 const currentRequirement=describeSourceEvidence({kind:'requirement',id:'knowledge',quote:'当前知识'},{});
 assert.equal(currentRequirement.title,'需求字段 · 知识与依赖（knowledge）');
 assert.deepEqual(currentRequirement.limitations,[]);
});

check(()=>{
 const record=deepFreeze({source:'model',origin_revision:6,material_scope:{schema_version:1,kind:'model_material_scope',input_revision:5,check_revision:6,carried_by:null,max_rows:50,max_name_chars:120,materials:[
  {id:'m-1',name:'退款政策.md',sha256:'111111111111aaaa',reference_mode:'borrow',status:'complete',material_status:'parsed',total_chars:20,sent_chars:20},
  {id:'m-2',name:'退款政策.md',sha256:'111111111111aaaa',reference_mode:'preserve',status:'truncated',material_status:'parsed',total_chars:7000,sent_chars:6000},
  {id:'m-3',name:'未读.pdf',status:'unparsed',material_status:'needs_input',total_chars:0,sent_chars:0},
 ],summary:{materials_total:4,complete:1,truncated:1,not_included:1,unparsed:1,empty:0,duplicate_id:0,truncated_chars:1000,not_included_chars:5,names_truncated:1,rows_stored:3,rows_omitted:1}}});
 const view=describeMaterialScope(record,{stale:true});
 assert(view.title.includes('模型输入 v5，结果保存 v6'));
 assert(view.summary.includes('检查时共有材料 4 份')&&view.summary.includes('截断 1')&&view.summary.includes('未纳入 1')&&view.summary.includes('未解析 1'));
 assert(view.summary.includes('截断共少送 1000 字')&&view.summary.includes('未纳入共 5 字未发送'));
 assert(view.summary.includes('另有 1 份因行数上限未记录')&&view.summary.includes('名称超长已截断'));
 assert.equal(view.rows.length,3);
 assert(view.rows[0].title.includes('完整送审')&&view.rows[0].meta.includes('名称：退款政策.md')&&view.rows[0].meta.includes('ID：m-1'));
 assert(view.rows[0].meta.includes('sha256（前12位）：111111111111'));
 assert(view.rows[1].meta.includes('ID：m-2')&&view.rows[1].meta.includes('发送 6000 字／原文本 7000 字'));
 assert(view.rows[2].meta.includes('材料状态：needs_input'));
 assert(view.notes.some(line=>line.includes('不宣称已核对全文')));
 assert(view.notes.some(line=>line.includes('未读内容不代表没有分歧')));
 assert(view.notes.some(line=>line.includes('当时保存的范围快照')&&line.includes('不按当前材料补写')));
 const text=JSON.stringify(view);
 assert(!text.includes('材料正文不得显示'));
 const carried=describeMaterialScope({source:'user_decision',material_scope:{...record.material_scope,carried_by:'user_decision'}});
 assert(carried.title.includes('模型输入 v5，结果保存 v6'));
 assert(carried.notes.some(line=>line.includes('沿用原模型检查（模型输入 v5，结果保存 v6）')&&line.includes('不是裁定或撤销后重新生成的模型范围')));
 const missingInput=describeMaterialScope({source:'model',material_scope:{schema_version:1,kind:'model_material_scope',check_revision:9,materials:[],summary:{materials_total:0}}});
 assert(missingInput.title.includes('模型输入 v未记录，结果保存 v9'));
 assert(!missingInput.title.includes('模型输入 v8'));
});

check(()=>{
 const old=describeMaterialScope({source:'model',origin_revision:3});
 assert(old.title.includes('旧记录未记录')&&old.summary.includes('不能按当前材料补查'));
 const legacyDecision=describeMaterialScope({source:'user_decision',origin_revision:4});
 assert(legacyDecision.title.includes('旧记录未记录'));
 const manual=describeMaterialScope({source:'manual',origin_revision:3,material_scope:{schema_version:1,kind:'model_material_scope',materials:[],summary:{}}});
 assert(manual.title.includes('人工记录不生成')&&manual.summary.includes('不会为人工记录补造'));
 assert.equal(manual.rows.length,0);
 const broken=describeMaterialScope({source:'model',material_scope:{schema_version:2,kind:'other'}});
 assert(broken.title.includes('无法识别')&&broken.summary.includes('不按当前材料补写'));
 assert.doesNotThrow(()=>describeMaterialScope(null));
 assert.doesNotThrow(()=>describeMaterialScope({source:'model',material_scope:{schema_version:1,kind:'model_material_scope',materials:'bad',summary:null}}));
 const longName=describeMaterialScope({source:'model',material_scope:{schema_version:1,kind:'model_material_scope',check_revision:5,materials:[{id:'m-1',name:'名称'.repeat(100),status:'complete',total_chars:4,sent_chars:4,name_truncated:true}],summary:{materials_total:1,complete:1}}});
 assert(longName.rows[0].meta.some(line=>line.includes('名称超过长度上限')));
 assert(longName.rows[0].meta.some(line=>line.includes('发送 4 字／原文本 4 字')));
});

check(()=>{
 const expected=deepFreeze({taskId:'task-1',revision:3});
 const response=deepFreeze({task_id:'task-1',revision:3});
 assert.equal(stateMatchesTask(response,expected),true);
 for(const value of [
  {task_id:'task-2',revision:3},{task_id:'task-1',revision:2},{task_id:'task-1',revision:4},
  {task_id:'task-1',revision:'3'},{revision:3},{task_id:'task-1'},null,undefined,
 ])assert.equal(stateMatchesTask(value,expected),false);
 assert.equal(loadResponseUsable(response,expected,7,7,false),true);
 assert.equal(loadResponseUsable(response,expected,6,7,false),false);
 assert.equal(loadResponseUsable(response,expected,7,7,true),false);
 assert.equal(loadResponseUsable({...response,task_id:'task-2'},expected,7,7,false),false);
 assert.equal(loadResponseUsable({...response,revision:4},expected,7,7,false),false);
 assert.equal(loadResponseUsable(null,expected,7,7,false),false);
});

check(()=>{
 const current=deepFreeze({taskId:'task-1',revision:3});
 assert.equal(postResultUsable(current,{id:'task-1',revision:3}),true);
 assert.equal(postResultUsable(current,{id:'task-1',revision:4}),true);
 assert.equal(postResultUsable(current,{id:'task-1',revision:2}),false);
 assert.equal(postResultUsable(current,{id:'task-2',revision:9}),false);
 assert.equal(postResultUsable(current,{id:'task-1',revision:'4'}),false);
 assert.equal(postResultUsable(current,{id:'task-1'}),false);
 assert.equal(postResultUsable(current,null),false);
});

check(()=>{
 const raw=deepFreeze({schema_version:1,kind:'conflict_source_changes',available:true,reason:null,carried_by:null,previous_check:{revision:6,source:'manual'},current_check:{revision:7,source:'model'},rows:[
  {conflict_id:'C1',removed:[{kind:'material',id:'m-old',quote:'退款期限为 7 天。'}],added:[{kind:'requirement',id:'rules',quote:'退款期限为 7 天；其他规则保留。'},{kind:'requirement',id:'knowledge',quote:'资料说退款期限为 30 天。'}],quote_changes:[],no_common_source:true},
 ]});
 const view=describeSourceChanges(raw,{stale:true});
 assert.equal(view.visible,true);
 assert(view.title.includes('最近一次保存前后对比'));
 assert(view.summary.includes('上次检查结果 v6（人工检查）')&&view.summary.includes('本次检查结果 v7（模型建议）'));
 assert(view.notes.some(line=>line.includes('仅列出上一轮相同冲突ID'))&&view.notes.some(line=>line.includes('旧引文只作历史对照')));
 assert(view.notes.some(line=>line.includes('当前检查已过期')));
 assert.equal(view.rows.length,1);
 assert.equal(view.rows[0].conflictId,'C1');
 assert.equal(view.rows[0].noCommonSource,true);
 assert.equal(view.rows[0].removed[0].id,'m-old');
 assert.equal(view.rows[0].added.length,2);
 const carried=describeSourceChanges({...raw,carried_by:'user_decision'});
 assert(carried.title.includes('随用户裁定保留'));
 assert(carried.notes.some(line=>line.includes('不是裁定后重新生成来源')));
 const dismissed=describeSourceChanges({...raw,carried_by:'explicit_source_dismissal'});
 assert(dismissed.title.includes('随明确撤销沿用'));
 assert(describeCheckSource('manual')==='人工检查'&&describeCheckSource('other')==='来源无法识别');
 assert.equal(describeSourceChanges(null).visible,false);
 assert.equal(describeSourceChanges({...raw,rows:[]}).visible,false);
 const orderedOnly=describeSourceChanges({...raw,rows:[{conflict_id:'C1',removed:[],added:[],quote_changes:[],no_common_source:false}]});
 assert.equal(orderedOnly.visible,false);
 for(const bad of [
  {...raw,available:false,reason:'历史版本记录缺失或ID重复'},
  {...raw,carried_by:'unknown'},
  {...raw,rows:[{conflict_id:'C1',removed:[{kind:'material'}],added:[],quote_changes:[],no_common_source:false}]},
  {...raw,rows:[{conflict_id:'C1',removed:[],added:[],quote_changes:[{kind:'material',id:'m',previous_quotes:[1],current_quotes:[]}],no_common_source:false}]},
  {...raw,previous_check:null},
 ]){
  const badView=describeSourceChanges(bad);
  assert.equal(badView.visible,true);
  assert.equal(badView.rows.length,0);
  assert(badView.summary.includes('无法')||badView.summary.includes('不符')||badView.summary.includes('缺失'));
  assert(badView.notes.some(line=>line.includes('不推断')));
 }
 const previous=describeSourceEvidence({kind:'material',id:'m-old',quote:'旧引文'},{materials:[{id:'m-old',name:'当前名称.md',sha256:'abcdef1234567890',status:'parsed'}],versions:[],previousCheck:true});
 assert.equal(previous.title,'上次检查材料来源（仅历史记录）');
 assert(previous.limitations.some(line=>line.includes('不按当前材料重新标注')));
 assert(!JSON.stringify(previous).includes('当前名称.md')&&!JSON.stringify(previous).includes('abcdef123456'));
});

console.log(JSON.stringify({passed,failed:0}));
