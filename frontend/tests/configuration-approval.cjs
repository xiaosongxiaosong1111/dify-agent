const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {
 SNAPSHOT_TTL_MS,
 approvalForBinding,
 proposalApprovalBinding,
 snapshotExpired,
 snapshotExpiresAt,
}=require('../src/configurationApproval.ts');

let passed=0;
function check(fn){fn();passed++}
function deepFreeze(value){
 if(value&&typeof value==='object'&&!Object.isFrozen(value)){
  Object.freeze(value);
  for(const key of Object.keys(value))deepFreeze(value[key]);
 }
 return value;
}
const OBSERVED='2026-12-28T00:00:00.000Z';
const OBSERVED_MS=Date.parse(OBSERVED);
const state=(patch={})=>({
 snapshot_current:true,
 snapshot:{
  id:'snap-1',observed_at:OBSERVED,environment_id:'env-1',environment_stamp:'stamp-1',
  errors:[],models_truncated:false,datasets_truncated:false,models:[],datasets:[{id:'kb_a',name:'资料'}],
 },
 record:{
  id:'proposal-A',status:'proposed',proposal_token:'token-A',resource_warnings:['未验证提示'],
  candidate:{notes:'说明A',open_issues:[]},
 },
 stale:false,
 can_adopt:true,
 diffs:[{field:'dataset_ids',reason:'理由A',experience:'体验',cost:'费用',manual_work:'人工',before:['kb_old'],after:['kb_a'],changed:true}],
 ...patch,
});
const input=(patch={})=>({taskId:'task-1',revision:7,state:state(),snapshotUsable:true,nowMs:OBSERVED_MS+1000,...patch});
const binding=(patch={})=>proposalApprovalBinding(input(patch));

check(()=>{
 assert.equal(SNAPSHOT_TTL_MS,15*60*1000);
 assert.equal(snapshotExpiresAt({observed_at:OBSERVED}),OBSERVED_MS+SNAPSHOT_TTL_MS);
 assert.equal(snapshotExpiresAt({observed_at:'invalid'}),null);
 assert.equal(snapshotExpiresAt({}),null);
 assert.equal(snapshotExpiresAt(null),null);
 assert.equal(snapshotExpired({observed_at:OBSERVED},OBSERVED_MS+SNAPSHOT_TTL_MS-1),false);
 assert.equal(snapshotExpired({observed_at:OBSERVED},OBSERVED_MS+SNAPSHOT_TTL_MS),true);
 assert.equal(snapshotExpired({observed_at:OBSERVED},NaN),true);
 assert.equal(snapshotExpired(null,OBSERVED_MS),true);
});

check(()=>{
 assert.equal(proposalApprovalBinding(input({state:null})),null);
 assert.equal(proposalApprovalBinding(input({state:state({record:null})})),null);
 const base=binding();
 assert.equal(typeof base,'string');
 const copy=JSON.parse(JSON.stringify(input()));
 deepFreeze(copy);
 assert.equal(proposalApprovalBinding(copy),base);
});

check(()=>{
 const base=binding();
 const variants=[
  input({taskId:'task-2'}),
  input({revision:8}),
  input({snapshotUsable:false}),
  input({nowMs:OBSERVED_MS+SNAPSHOT_TTL_MS}),
  input({state:state({snapshot_current:false})}),
  input({state:state({stale:true})}),
  input({state:state({can_adopt:false})}),
  input({state:state({snapshot:{...state().snapshot,id:'snap-2'}})}),
  input({state:state({snapshot:{...state().snapshot,observed_at:'2026-12-28T00:00:01.000Z'}})}),
  input({state:state({snapshot:{...state().snapshot,datasets:[{id:'kb_b',name:'资料'}]}})}),
  input({state:state({record:{...state().record,id:'proposal-B'}})}),
  input({state:state({record:{...state().record,proposal_token:'token-B'}})}),
  input({state:state({record:{...state().record,status:'adopted'}})}),
  input({state:state({record:{...state().record,resource_warnings:[]}})}),
  input({state:state({record:{...state().record,resource_warnings:['新警告']}})}),
  input({state:state({diffs:[{...state().diffs[0],after:['kb_b']}]})}),
  input({state:state({diffs:[{...state().diffs[0],before:['kb_other']}]})}),
  input({state:state({diffs:[{...state().diffs[0],changed:false}]})}),
  input({state:state({diffs:[{...state().diffs[0],reason:'理由B'}]})}),
  input({state:state({record:{...state().record,candidate:{notes:'说明B',open_issues:[]}}})}),
  input({state:state({record:{...state().record,candidate:{notes:'说明A',open_issues:[{question:'待定'}]}}})}),
 ];
 for(const variant of variants)assert.notEqual(proposalApprovalBinding(variant),base);
});

check(()=>{
 const base=binding();
 const approval={binding:base,ack:true,unverified:false,mocks:false};
 assert.deepEqual(approvalForBinding(approval,base),approval);
 assert.equal(approvalForBinding(approval,binding({taskId:'task-2'})),null);
 assert.equal(approvalForBinding(approval,null),null);
 assert.equal(approvalForBinding(null,base),null);
 const replaced=binding({state:state({record:{...state().record,id:'proposal-B',proposal_token:'token-B'}})});
 assert.equal(approvalForBinding(approval,replaced),null);
});

console.log(JSON.stringify({passed,failed:0}));
