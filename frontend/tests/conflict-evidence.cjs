const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {
 describeSourceEvidence,loadResponseUsable,postResultUsable,stateMatchesTask,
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

console.log(JSON.stringify({passed,failed:0}));
