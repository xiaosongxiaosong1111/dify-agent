const fs=require('node:fs'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {acceptBudgetSnapshot,budgetSnapshotChanged,canonicalMoney,mergeBudgetForm,mergeManualDrafts,sameMoney,validBudgetSnapshot,validBudgetWriteReceipt}=require('../src/taskBudgetReceipt.ts');
let passed=0;
function check(fn){fn();passed++}
const clone=value=>JSON.parse(JSON.stringify(value));
const unknownEntry=(patch={})=>({id:'e1',revision:3,kind:'interview',model:'test',status:'unknown',charged_usd:null,reserved_usd:'1',cost_basis:'price_or_usage_unknown',usage:{},...patch});
const settledEntry=(patch={})=>({id:'e2',revision:3,kind:'plan',model:'test',status:'settled',charged_usd:'0.1',reserved_usd:'0.2',cost_basis:'reported_usage',usage:{prompt_tokens:10},...patch});
const reconciledEntry=(patch={})=>unknownEntry({status:'reconciled',charged_usd:'0.002',cost_basis:'user_declared_bill',reconciliation:{previous_reserved_usd:'1',actual_cost_usd:'0.002',note:'核对账单',created_at:'2026-12-29T00:00:04Z',source:'user_declared_bill'},...patch});
const snapshot=(patch={})=>({id:'task-1',task_revision:3,policy_revision:2,limit_usd:'15',created_at:'2026-12-29T00:00:00Z',excluded_history_present:false,known_estimated_usd:'0.1',held_estimated_usd:'1',remaining_estimated_usd:'13.9',unknown_count:1,pending_count:0,blocker:'有用量不明的调用',entries:[unknownEntry(),settledEntry()],policy_history:[{before:null,after:'77',note:'初始上限',created_at:'2026-12-29T00:00:01Z'},{before:'77',after:'15',note:'收紧上限',created_at:'2026-12-29T00:00:02Z'}],excluded_dify_run_records:0,scope_note:'账本范围说明',...patch});
const pureReceipt=patch=>{const value=snapshot(patch);delete value.scope_note;delete value.excluded_dify_run_records;return value};
const okSnapshot=(value,id='task-1',rev=3)=>validBudgetSnapshot(value,id,rev);

check(()=>{
 const value=snapshot(),copy=clone(value);
 assert.equal(okSnapshot(value),true);
 assert.deepEqual(value,copy);
 assert.equal(okSnapshot(snapshot({policy_revision:0,limit_usd:null,remaining_estimated_usd:null})),true);
 assert.equal(okSnapshot(snapshot({limit_usd:null,remaining_estimated_usd:null,blocker:null})),true);
 assert.equal(okSnapshot(snapshot({held_estimated_usd:'1E-18'})),true);
 assert.equal(okSnapshot(value,'task-2'),false);
 assert.equal(okSnapshot(value,'',3),false);
 assert.equal(okSnapshot(value,'task-1',4),false);
 assert.equal(okSnapshot(null),false);
 for(const patch of [
  {id:'task-2'},{id:''},{task_revision:4},{task_revision:0},{policy_revision:-1},{policy_revision:'2'},
  {limit_usd:'NaN'},{limit_usd:'-1'},{limit_usd:'abc'},{remaining_estimated_usd:null},
  {limit_usd:null},
  {scope_note:''},{scope_note:'   '},{scope_note:42},{excluded_dify_run_records:-1},{excluded_dify_run_records:'0'},
  {unknown_count:0},{pending_count:1},{blocker:42},{created_at:''},{excluded_history_present:'no'},
  {known_estimated_usd:'-0.1'},
 ]){
  assert.equal(okSnapshot(snapshot(patch)),false,JSON.stringify(patch));
 }
 const missingScope=snapshot();delete missingScope.scope_note;
 const missingRuns=snapshot();delete missingRuns.excluded_dify_run_records;
 assert.equal(okSnapshot(missingScope),false);
 assert.equal(okSnapshot(missingRuns),false);
 for(const bad of [
  snapshot({entries:[unknownEntry({status:'bad'})]}),
  snapshot({entries:[unknownEntry({charged_usd:'0.1'})]}),
  snapshot({entries:[settledEntry({charged_usd:null})]}),
  snapshot({entries:[unknownEntry({usage:'raw'})]}),
  snapshot({entries:[unknownEntry({reserved_usd:'NaN'})]}),
  snapshot({entries:[unknownEntry({revision:0})]}),
  snapshot({entries:[unknownEntry(),unknownEntry()],unknown_count:2}),
  snapshot({entries:[reconciledEntry({reconciliation:{note:'x',source:'other',actual_cost_usd:'0.002',previous_reserved_usd:'1',created_at:'x'}})],unknown_count:0,pending_count:0}),
  snapshot({policy_history:[{before:null,after:'1',note:'',created_at:'x'}]}),
  snapshot({policy_history:[{before:null,after:'1',note:'x',created_at:''}]}),
  snapshot({policy_history:[{before:null,after:-1,note:'x',created_at:'2026-01-01'}]}),
 ])assert.equal(okSnapshot(bad),false);
});

check(()=>{
 const older=snapshot({policy_revision:1,limit_usd:'77',policy_history:[{before:null,after:'77',note:'旧',created_at:'2026-12-29T00:00:01Z'}]});
 const newer=snapshot({policy_revision:2,limit_usd:'15'});
 assert.equal(acceptBudgetSnapshot(newer,'task-1',3,null),true);
 assert.equal(acceptBudgetSnapshot(older,'task-1',3,null),true);
 assert.equal(acceptBudgetSnapshot(older,'task-1',3,2),false);
 assert.equal(acceptBudgetSnapshot(newer,'task-1',3,2),true);
 assert.equal(acceptBudgetSnapshot(snapshot({policy_revision:3,limit_usd:'30'}),'task-1',3,2),true);
 assert.equal(acceptBudgetSnapshot(newer,'task-1',3,3),false);
 assert.equal(acceptBudgetSnapshot(older,'task-1',3,1),true);
 assert.equal(acceptBudgetSnapshot(snapshot({id:'task-2'}),'task-1',3,2),false);
});

check(()=>{
 assert.equal(canonicalMoney('5'),canonicalMoney('5.00'));
 assert.equal(canonicalMoney('0.5'),canonicalMoney('.500'));
 assert.equal(canonicalMoney('1E-18'),canonicalMoney('0.000000000000000001'));
 assert.equal(canonicalMoney('0'),canonicalMoney('0.000'));
 assert.equal(canonicalMoney('-1'),null);
 assert.equal(canonicalMoney('1e99999'),null);
 assert.equal(sameMoney(null,null),true);
 assert.equal(sameMoney(null,'0'),false);
 assert.equal(sameMoney('77.00','77'),true);
 assert.equal(sameMoney('15','77'),false);
 assert.equal(sameMoney(undefined,'1'),false);
});

const policyExpectation={kind:'policy',taskId:'task-1',taskRevision:3,policyRevision:2,previousLimitUsd:'15',nextLimitUsd:'77.00',note:' 调高预算 ',previousHistoryLength:2};
const policyReceipt=patch=>pureReceipt({policy_revision:3,limit_usd:'77',remaining_estimated_usd:'75.9',policy_history:[...snapshot().policy_history,{before:'15',after:'77',note:'调高预算',created_at:'2026-12-29T00:00:03Z'}],...patch});

check(()=>{
 assert.equal(validBudgetWriteReceipt(policyReceipt(),policyExpectation),true);
 assert.equal(okSnapshot(policyReceipt()),false);
 assert.equal(okSnapshot(policyReceipt({scope_note:'仅补范围说明仍缺排除记录数'})),false);
 assert.equal(okSnapshot(policyReceipt({excluded_dify_run_records:0})),false);
 assert.equal(okSnapshot({...policyReceipt(),scope_note:'账本范围说明',excluded_dify_run_records:0}),true);
 assert.equal(validBudgetWriteReceipt(policyReceipt({scope_note:'额外字段不影响回执核对'}),policyExpectation),true);
 const clearing={...policyExpectation,nextLimitUsd:null,note:'关闭上限'};
 assert.equal(validBudgetWriteReceipt(policyReceipt({limit_usd:null,remaining_estimated_usd:null,policy_history:[...snapshot().policy_history,{before:'15',after:null,note:'关闭上限',created_at:'2026-12-29T00:00:03Z'}]}),clearing),true);
 for(const patch of [
  {id:'task-2'},{task_revision:4},{policy_revision:2},{policy_revision:4},
  {limit_usd:'15'},{limit_usd:null,remaining_estimated_usd:null},
  {policy_history:snapshot().policy_history},
  {policy_history:[...snapshot().policy_history,{before:'16',after:'77',note:'调高预算',created_at:'2026-12-29T00:00:03Z'}]},
  {policy_history:[...snapshot().policy_history,{before:'15',after:'76',note:'调高预算',created_at:'2026-12-29T00:00:03Z'}]},
  {policy_history:[...snapshot().policy_history,{before:'15',after:'77',note:'不同原因',created_at:'2026-12-29T00:00:03Z'}]},
  {policy_history:[...snapshot().policy_history,{before:'15',after:'77',note:'调高预算',created_at:''}]},
 ])assert.equal(validBudgetWriteReceipt(policyReceipt(patch),policyExpectation),false,JSON.stringify(patch));
 assert.equal(validBudgetWriteReceipt(snapshot({policy_revision:3,limit_usd:'77'}),policyExpectation),false);
});

const reconcileExpectation={kind:'reconcile',taskId:'task-1',taskRevision:3,policyRevision:2,entryId:'e1',actualCostUsd:'.002',note:' 核对账单 ',previousReservedUsd:'1',previousHistoryLength:2};
const reconcileReceipt=patch=>pureReceipt({policy_revision:3,unknown_count:0,entries:[reconciledEntry(),settledEntry()],...patch});

check(()=>{
 assert.equal(validBudgetWriteReceipt(reconcileReceipt(),reconcileExpectation),true);
 assert.equal(okSnapshot(reconcileReceipt()),false);
 for(const patch of [
  {id:'task-2'},{task_revision:4},{policy_revision:2},{policy_revision:4},
  {policy_history:[...snapshot().policy_history,{before:null,after:'1',note:'x',created_at:'2026-12-29T00:00:05Z'}]},
  {entries:[unknownEntry(),settledEntry()],unknown_count:1},
  {entries:[reconciledEntry({charged_usd:'0.003'}),settledEntry()]},
  {entries:[reconciledEntry({cost_basis:'reserved_estimate'}),settledEntry()]},
  {entries:[reconciledEntry({reserved_usd:'2'}),settledEntry()]},
  {entries:[reconciledEntry({id:'other'}),settledEntry()]},
  {entries:[unknownEntry(),settledEntry({status:'reconciled',charged_usd:'0.002',cost_basis:'user_declared_bill',reconciliation:{note:'核对账单',source:'user_declared_bill',actual_cost_usd:'0.002',previous_reserved_usd:'0.2',created_at:'x'}})]},
  {entries:[reconciledEntry({reconciliation:{...reconciledEntry().reconciliation,source:'other'}}),settledEntry()]},
  {entries:[reconciledEntry({reconciliation:{...reconciledEntry().reconciliation,note:'别的说明'}}),settledEntry()]},
  {entries:[reconciledEntry({reconciliation:{...reconciledEntry().reconciliation,actual_cost_usd:'0.003'}}),settledEntry()]},
  {entries:[reconciledEntry({reconciliation:{...reconciledEntry().reconciliation,previous_reserved_usd:'2'}}),settledEntry()]},
  {entries:[settledEntry()],unknown_count:0},
 ])assert.equal(validBudgetWriteReceipt(reconcileReceipt(patch),reconcileExpectation),false,JSON.stringify(patch));
 assert.equal(validBudgetWriteReceipt(reconcileReceipt({scope_note:'x',excluded_dify_run_records:2}),reconcileExpectation),true);
});

const dirtyForm={limit:'99',enable:true,note:'调整预算',ack:true,historyAck:true,dirty:true};
const cleanForm={limit:'15',enable:true,note:'',ack:false,historyAck:false,dirty:false};
const nextPolicy=snapshot({policy_revision:3,limit_usd:'30',remaining_estimated_usd:'28.9'});

check(()=>{
 const cleanCopy=clone(cleanForm),nextCopy=clone(nextPolicy);
 const synced=mergeBudgetForm(cleanForm,2,nextPolicy,false);
 assert.deepEqual(cleanForm,cleanCopy);assert.deepEqual(nextPolicy,nextCopy);
 assert.deepEqual(synced.form,{limit:'30',enable:true,note:'',ack:false,historyAck:false,dirty:false});
 assert.equal(synced.policyChanged,true);assert.equal(synced.needsRecheck,false);
 const disabled=mergeBudgetForm(cleanForm,2,snapshot({policy_revision:3,limit_usd:null,remaining_estimated_usd:null}),false);
 assert.equal(disabled.form.enable,false);assert.equal(disabled.form.limit,'5');
 const stale=mergeBudgetForm({...dirtyForm},2,nextPolicy,false);
 assert.deepEqual(stale.form,{...dirtyForm,ack:false,historyAck:false});
 assert.equal(stale.policyChanged,true);assert.equal(stale.needsRecheck,true);
 const samePolicy=mergeBudgetForm({...dirtyForm},2,snapshot({policy_revision:2,known_estimated_usd:'0.2'}),false);
 assert.deepEqual(samePolicy.form,dirtyForm);
 assert.equal(samePolicy.policyChanged,false);assert.equal(samePolicy.needsRecheck,false);
 const manualOnly=mergeBudgetForm({...cleanForm,ack:true},2,nextPolicy,true);
 assert.equal(manualOnly.form.limit,'30');assert.equal(manualOnly.form.ack,false);
 assert.equal(manualOnly.policyChanged,true);assert.equal(manualOnly.needsRecheck,true);
 const manualSame=mergeBudgetForm({...cleanForm,ack:true},2,snapshot({policy_revision:2}),true);
 assert.equal(manualSame.form.ack,true);assert.equal(manualSame.policyChanged,false);assert.equal(manualSame.needsRecheck,false);
});

check(()=>{
 const manual={e1:{cost:'0.5',note:'第一项',ack:true},e3:{cost:'0.75',note:'第三项',ack:true},gone:{cost:'1',note:'已消失',ack:true}};
 const copy=clone(manual);
 const next=snapshot({policy_revision:3,unknown_count:1,entries:[reconciledEntry(),settledEntry(),unknownEntry({id:'e3',reserved_usd:'0.75'})]});
 const reset=mergeManualDrafts(manual,next,true);
 assert.deepEqual(manual,copy);
 assert.deepEqual(Object.keys(reset).sort(),['e3']);
 assert.deepEqual(reset.e3,{cost:'0.75',note:'第三项',ack:false});
 const kept=mergeManualDrafts(manual,next,false);
 assert.deepEqual(kept.e3,{cost:'0.75',note:'第三项',ack:true});
 const stillTwo=snapshot({policy_revision:3,unknown_count:2,entries:[unknownEntry(),unknownEntry({id:'e3',reserved_usd:'0.75'})]});
 const savedOne={...manual};delete savedOne.e1;
 const others=mergeManualDrafts(savedOne,stillTwo,true);
 assert.deepEqual(Object.keys(others),['e3']);
 assert.equal(others.e3.cost,'0.75');assert.equal(others.e3.note,'第三项');assert.equal(others.e3.ack,false);
 const allKept=mergeManualDrafts({e1:manual.e1,e3:manual.e3},stillTwo,true);
 assert.deepEqual(Object.keys(allKept).sort(),['e1','e3']);
 assert.equal(allKept.e1.cost,'0.5');assert.equal(allKept.e1.ack,false);
 assert.deepEqual(mergeManualDrafts(manual,snapshot({entries:[settledEntry()],unknown_count:0}),false),{});
});
check(()=>{
 assert.equal(budgetSnapshotChanged(null,snapshot()),true);
 const base=snapshot();
 assert.equal(budgetSnapshotChanged(base,clone(base)),false);
 assert.equal(budgetSnapshotChanged(base,snapshot({known_estimated_usd:'0.100',remaining_estimated_usd:'13.90',held_estimated_usd:'1.00'})),false);
 for(const patch of [
  {policy_revision:3},
  {limit_usd:'20'},
  {remaining_estimated_usd:'14'},
  {known_estimated_usd:'0.2'},
  {held_estimated_usd:'2'},
  {unknown_count:0,entries:[settledEntry()]},
  {pending_count:1,unknown_count:1,entries:[unknownEntry(),settledEntry(),unknownEntry({id:'e3',status:'reserved',reserved_usd:'1'})]},
  {excluded_history_present:true},
  {excluded_dify_run_records:2},
  {policy_history:[...snapshot().policy_history,{before:'15',after:'21',note:'调整',created_at:'2026-12-29T00:00:03Z'}]},
 ])assert.equal(budgetSnapshotChanged(base,snapshot(patch)),true,JSON.stringify(patch));
});

check(()=>{
 const edited={limit:'21',enable:true,note:'调高上限',ack:true,historyAck:true,dirty:true};
 const copy=clone(edited);
 const same=snapshot({known_estimated_usd:'0.2',remaining_estimated_usd:'14'});
 const revoked=mergeBudgetForm(edited,2,same,true,true);
 assert.deepEqual(edited,copy);
 assert.deepEqual(revoked.form,{limit:'21',enable:true,note:'调高上限',ack:false,historyAck:false,dirty:true});
 assert.equal(revoked.policyChanged,false);assert.equal(revoked.needsRecheck,true);
 const kept=mergeBudgetForm(edited,2,snapshot(),true,false);
 assert.deepEqual(kept.form,edited);assert.equal(kept.needsRecheck,false);
 const clean={limit:'15',enable:true,note:'',ack:false,historyAck:true,dirty:false};
 const cleanRevoked=mergeBudgetForm(clean,2,same,false,true);
 assert.equal(cleanRevoked.form.ack,false);assert.equal(cleanRevoked.form.historyAck,false);
 const manual={e1:{cost:'0.5',note:'第一项',ack:true},e3:{cost:'0.75',note:'第三项',ack:true}};
 const nextManual={e1:{cost:'0.5',note:'第一项',ack:false},e3:{cost:'0.75',note:'第三项',ack:false}};
 assert.deepEqual(mergeManualDrafts(manual,snapshot({unknown_count:2,entries:[unknownEntry(),settledEntry(),unknownEntry({id:'e3',reserved_usd:'0.75'})]}),true),nextManual);
 const ready=revoked.form;
 assert.equal(ready.dirty&&!ready.ack&&ready.note.trim()!=='',true);
 const reacked={...ready,ack:true};
 assert.equal(reacked.dirty&&reacked.ack&&reacked.note.trim()!=='',true);
});
console.log(JSON.stringify({passed,failed:0}));
