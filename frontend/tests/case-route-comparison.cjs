const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {validCaseRouteComparison}=require('../src/caseRouteComparison.ts');
let passed=0;
function check(fn){fn();passed++}
const D1='a'.repeat(64),D2='b'.repeat(64);
const metric=(patch={})=>({calls:1,returned:1,failed_or_interrupted:0,pending:0,outcome_unknown:0,estimated_usd:'0.000000000000000001',declared_bill_usd:'0',known_cost_count:1,unknown_cost_count:0,held_usd:'0',held_unknown_count:0,tokens:{input:{known:10,missing:0},output:{known:5,missing:0},total:{known:15,missing:0}},elapsed_seconds:'0.1',elapsed_missing:0,...patch});
const emptyMetric=()=>metric({calls:0,returned:0,known_cost_count:0,estimated_usd:'0',tokens:{input:{known:0,missing:0},output:{known:0,missing:0},total:{known:0,missing:0}},elapsed_seconds:'0'});
const zeroSide=()=>({operations:0,succeeded:0,paused:0,interrupted:0,active:0,extra_calls:0,metrics:emptyMetric()});
const side=(patch={},metricPatch={})=>({operations:1,succeeded:1,paused:0,interrupted:0,active:0,extra_calls:0,metrics:metric(metricPatch),...patch});
const group=(patch={})=>({input_sha256:D1,revision:2,paired:true,main:side(),light:side(),...patch});
const upgrade=(patch={})=>({unrecorded_operations:0,triggered_operations:0,succeeded_after_upgrade:0,in_progress_after_upgrade:0,not_succeeded_after_upgrade:0,triggered_without_transfer_ledger:0,transfer_metrics:emptyMetric(),upgrade_extra_calls:0,ordinary_retry_calls:0,unattributed_extra_calls:0,...patch});
const comparison=(patch={})=>({schema_version:1,task_id:'task-1',task_revision:2,verification:'saved_case_proposal_routes_only',network_requested:false,ledger_changed:false,business_quality_verified:false,savings_verified:false,excluded_history_present:false,unmatched_legacy_runs:0,excluded_case_entries:0,groups:[group()],...patch});
const ok=(value,id='task-1',rev=2)=>validCaseRouteComparison(value,id,rev);

check(()=>{
 const value=comparison(),copy=JSON.parse(JSON.stringify(value));
 assert.equal(ok(value),true);
 assert.deepEqual(value,copy);
 assert.equal(ok(value,'task-2',2),false);
 assert.equal(ok(value,'',2),false);
 assert.equal(ok(value,'task-1',1),false);
 assert.equal(ok(null),false);
});

check(()=>{
 const historical=comparison({groups:[group({revision:2}),group({revision:1}),group({revision:2,input_sha256:D2})]});
 assert.equal(ok(historical),true);
 assert.equal(ok(comparison({groups:[group({revision:2}),group({revision:2})]})),false);
 assert.equal(ok(comparison({groups:[group({revision:3})]})),false);
 assert.equal(ok(comparison({groups:[group({revision:0})]})),false);
 assert.equal(ok(comparison({groups:[group({revision:1}),group({revision:2,input_sha256:D2})]})),true);
});

check(()=>{
 const unknownAndTiny=comparison({groups:[group({
  paired:false,
  main:side({operations:1,extra_calls:1},{calls:2,returned:1,failed_or_interrupted:0,pending:0,outcome_unknown:1,estimated_usd:'0.000000000000000001',declared_bill_usd:'0.000000000000000002',known_cost_count:1,unknown_cost_count:1,held_usd:'0.000000000000000003',held_unknown_count:1,tokens:{input:{known:10,missing:1},output:{known:5,missing:1},total:{known:15,missing:1}},elapsed_seconds:'0.000000000000000001',elapsed_missing:1}),
  light:zeroSide(),
 })]});
 assert.equal(ok(unknownAndTiny),true);
 assert.equal(ok(comparison({groups:[group({main:side({}, {estimated_usd:'-0.1'})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {estimated_usd:'NaN'})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {estimated_usd:'1e-18'})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {returned:2})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {unknown_cost_count:1})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {elapsed_missing:2})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {tokens:{input:{known:1,missing:2},output:{known:0,missing:0},total:{known:0,missing:0}}})})]})),false);
});

check(()=>{
 assert.equal(ok(comparison({groups:[group({paired:false,light:zeroSide()})]})),true);
 assert.equal(ok(comparison({groups:[group({paired:true,light:zeroSide()})]})),false);
 const onlyInFlight=side({},{calls:1,returned:0,pending:1,known_cost_count:0,unknown_cost_count:1,estimated_usd:'0',held_usd:'0.1'});
 assert.equal(ok(comparison({groups:[group({paired:true,main:side(),light:onlyInFlight})]})),false);
 assert.equal(ok(comparison({groups:[group({paired:false,main:side(),light:onlyInFlight})]})),true);
});

check(()=>{
 const inFlight=side({operations:1,succeeded:0,active:1},{calls:1,returned:0,pending:1,known_cost_count:0,unknown_cost_count:1,estimated_usd:'0',declared_bill_usd:'0',held_usd:'0.1',held_unknown_count:0,tokens:{input:{known:0,missing:1},output:{known:0,missing:1},total:{known:0,missing:1}},elapsed_seconds:'0',elapsed_missing:1});
 assert.equal(ok(comparison({groups:[group({paired:false,main:inFlight,light:zeroSide()})]})),true);
 assert.equal(ok(comparison({groups:[group({paired:true,main:inFlight,light:side()})]})),false);
 assert.equal(ok(comparison({groups:[group({paired:false,main:inFlight,light:side()})]})),true);
});

check(()=>{
 const empty=comparison({groups:[],unmatched_legacy_runs:4,excluded_case_entries:2,excluded_history_present:true});
 assert.equal(ok(empty),true);
 assert.equal(ok(comparison({groups:[],unmatched_legacy_runs:-1})),false);
 assert.equal(ok(comparison({groups:[],excluded_case_entries:'2'})),false);
 assert.equal(ok(comparison({groups:[],excluded_history_present:'no'})),false);
});

check(()=>{
 for(const patch of [{schema_version:2},{task_id:'other'},{task_revision:1},{verification:'other'},{network_requested:true},{ledger_changed:true},{business_quality_verified:true},{savings_verified:true},{excluded_history_present:null}]){
  assert.equal(ok(comparison(patch)),false);
 }
 for(const digest of ['A'.repeat(64),'a'.repeat(63),'g'.repeat(64)]){
  assert.equal(ok(comparison({groups:[group({input_sha256:digest})]})),false);
 }
 assert.equal(ok(comparison({groups:Array.from({length:101},(_,i)=>group({input_sha256:i.toString(16).padStart(64,'0')}))})),false);
 for(const bad of [
  group({main:side({operations:2})}),
  group({main:side({succeeded:0,active:1})}),
  group({main:side({extra_calls:1})}),
  group({main:side({extra_calls:-1})}),
  group({main:side({operations:0,succeeded:0,active:0,extra_calls:0})}),
  group({main:side({}, {failed_or_interrupted:-1})}),
  group({main:side({extra_calls:2},{calls:2,returned:2,known_cost_count:2,estimated_usd:'0'})}),
  group({main:side({}, {held_unknown_count:1})}),
  group({light:side({}, {returned:0,failed_or_interrupted:1,pending:1})}),
 ]){
  assert.equal(ok(comparison({groups:[bad]})),false);
 }
});
check(()=>{
 assert.equal(ok(comparison({groups:[group({main:side({extra_calls:0},{calls:2,returned:2,known_cost_count:2,estimated_usd:'0'})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({operations:2,succeeded:2},{calls:2,returned:2,known_cost_count:2,estimated_usd:'0'})})]})),true);
 assert.equal(ok(comparison({groups:[group({main:side({operations:2,succeeded:2,extra_calls:1},{calls:3,returned:3,known_cost_count:3,estimated_usd:'0'})})]})),true);
});

check(()=>{
 assert.equal(ok(comparison({groups:[group({paired:false,main:zeroSide(),light:zeroSide()})]})),false);
 const zeroCallsSide=(patch={},metricPatch={})=>side({operations:1,succeeded:0,active:1,...patch},{calls:0,returned:0,failed_or_interrupted:0,pending:0,outcome_unknown:0,known_cost_count:0,unknown_cost_count:0,estimated_usd:'0',declared_bill_usd:'0',held_usd:'0',held_unknown_count:0,tokens:{input:{known:0,missing:0},output:{known:0,missing:0},total:{known:0,missing:0}},elapsed_seconds:'0',elapsed_missing:0,...metricPatch});
 assert.equal(ok(comparison({groups:[group({paired:false,main:zeroCallsSide(),light:zeroSide()})]})),true);
 assert.equal(ok(comparison({groups:[group({paired:false,main:zeroCallsSide({},{estimated_usd:'0.1'}),light:zeroSide()})]})),false);
 assert.equal(ok(comparison({groups:[group({paired:false,main:zeroCallsSide({},{elapsed_seconds:'0.1'}),light:zeroSide()})]})),false);
 assert.equal(ok(comparison({groups:[group({paired:false,main:zeroCallsSide({},{tokens:{input:{known:1,missing:0},output:{known:0,missing:0},total:{known:0,missing:0}}}),light:zeroSide()})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {calls:1,returned:0,pending:1,known_cost_count:1,unknown_cost_count:0})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {tokens:{input:{known:5,missing:1},output:{known:6,missing:1},total:{known:11,missing:1}}})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {known_cost_count:0,estimated_usd:'0.1',unknown_cost_count:1})})]})),false);
 assert.equal(ok(comparison({groups:[group({main:side({}, {unknown_cost_count:0,held_usd:'0.1'})})]})),false);
});

check(()=>{
 const sideMetric={calls:2,returned:2,known_cost_count:2,estimated_usd:'0.000000000000000002',tokens:{input:{known:20,missing:0},output:{known:10,missing:0},total:{known:30,missing:0}}};
 const transferMetric=()=>({calls:1,returned:1,known_cost_count:1,estimated_usd:'0.000000000000000001',tokens:{input:{known:10,missing:0},output:{known:5,missing:0},total:{known:15,missing:0}}});
 const succeededLight=side({extra_calls:1,upgrade:upgrade({triggered_operations:1,succeeded_after_upgrade:1,transfer_metrics:metric(transferMetric()),upgrade_extra_calls:1})},sideMetric);
 const success=comparison({groups:[group({light:succeededLight})]});
 assert.equal(ok(success),true);assert.equal(ok(JSON.parse(JSON.stringify(success))),true);
 const copy=JSON.parse(JSON.stringify(succeededLight));delete copy.upgrade;
 assert.equal(ok(comparison({groups:[group({light:copy})]})),true);

 const failedLight=side({succeeded:0,paused:1,extra_calls:1,upgrade:upgrade({triggered_operations:1,not_succeeded_after_upgrade:1,transfer_metrics:metric({calls:1,returned:0,failed_or_interrupted:1,known_cost_count:1,estimated_usd:'0.000000000000000001',tokens:{input:{known:10,missing:0},output:{known:5,missing:0},total:{known:15,missing:0}}}),upgrade_extra_calls:1})},{calls:2,returned:1,failed_or_interrupted:1,known_cost_count:2,estimated_usd:'0.000000000000000002',tokens:{input:{known:20,missing:0},output:{known:10,missing:0},total:{known:30,missing:0}}});
 assert.equal(ok(comparison({groups:[group({light:failedLight})]})),true);

 const activeSide=side({operations:1,succeeded:0,active:1,extra_calls:0,upgrade:upgrade({triggered_operations:1,in_progress_after_upgrade:1,triggered_without_transfer_ledger:1})},{calls:0,returned:0,failed_or_interrupted:0,pending:0,outcome_unknown:0,known_cost_count:0,unknown_cost_count:0,estimated_usd:'0',declared_bill_usd:'0',held_usd:'0',held_unknown_count:0,tokens:{input:{known:0,missing:0},output:{known:0,missing:0},total:{known:0,missing:0}},elapsed_seconds:'0',elapsed_missing:0});
 assert.equal(ok(comparison({groups:[group({paired:false,light:activeSide})]})),true);

 const inflightLight=side({operations:1,succeeded:0,active:1,extra_calls:0,upgrade:upgrade({triggered_operations:1,in_progress_after_upgrade:1,transfer_metrics:metric({calls:1,returned:0,pending:1,known_cost_count:0,unknown_cost_count:1,estimated_usd:'0',declared_bill_usd:'0',held_usd:'0.1',held_unknown_count:0,tokens:{input:{known:0,missing:1},output:{known:0,missing:1},total:{known:0,missing:1}},elapsed_seconds:'0',elapsed_missing:1})})},{calls:1,returned:0,failed_or_interrupted:0,pending:1,outcome_unknown:0,known_cost_count:0,unknown_cost_count:1,estimated_usd:'0',declared_bill_usd:'0',held_usd:'0.1',held_unknown_count:0,tokens:{input:{known:0,missing:1},output:{known:0,missing:1},total:{known:0,missing:1}},elapsed_seconds:'0',elapsed_missing:1});
 assert.equal(ok(comparison({groups:[group({paired:false,light:inflightLight})]})),true);

 const retryLight=side({extra_calls:1,upgrade:upgrade({ordinary_retry_calls:1})},sideMetric);
 assert.equal(ok(comparison({groups:[group({light:retryLight})]})),true);
 const mainRetry=side({extra_calls:1,upgrade:upgrade({ordinary_retry_calls:1})},sideMetric);
 assert.equal(ok(comparison({groups:[group({main:mainRetry})]})),true);
 const legacyLight=side({extra_calls:1,upgrade:upgrade({unrecorded_operations:1,unattributed_extra_calls:1})},sideMetric);
 assert.equal(ok(comparison({groups:[group({light:legacyLight})]})),true);

 const mutate=(patch,remove)=>{const object=JSON.parse(JSON.stringify(succeededLight));if(remove)delete object.upgrade[remove];object.upgrade={...object.upgrade,...patch};return ok(comparison({groups:[group({light:object})]}));};
 for(const patch of [
  {triggered_operations:'1'},
  {unrecorded_operations:1},
  {succeeded_after_upgrade:0,in_progress_after_upgrade:0},
  {upgrade_extra_calls:2},
  {ordinary_retry_calls:1},
  {unattributed_extra_calls:1},
  {triggered_without_transfer_ledger:2},
  {transfer_metrics:metric({calls:0,returned:0,known_cost_count:0,estimated_usd:'0',tokens:{input:{known:0,missing:0},output:{known:0,missing:0},total:{known:0,missing:0}},elapsed_seconds:'0'})},
  {transfer_metrics:metric({calls:3,returned:3,known_cost_count:3,estimated_usd:'0.000000000000000003',tokens:{input:{known:10,missing:0},output:{known:5,missing:0},total:{known:15,missing:0}}})},
  {transfer_metrics:metric({estimated_usd:'0.000000000000000003'})},
  {transfer_metrics:metric({tokens:{input:{known:10,missing:0},output:{known:5,missing:0},total:{known:40,missing:0}}})},
  {transfer_metrics:metric({pending:1,returned:0,known_cost_count:0,unknown_cost_count:1,estimated_usd:'0',held_usd:'0.1',held_unknown_count:0,outcome_unknown:0})},
 ]){assert.equal(mutate(patch),false);}
 assert.equal(mutate({},'ordinary_retry_calls'),false);
 const noUpgradeTrigger={...JSON.parse(JSON.stringify(succeededLight))};
 noUpgradeTrigger.upgrade=upgrade({ordinary_retry_calls:1,transfer_metrics:metric(transferMetric())});
 noUpgradeTrigger.upgrade.upgrade_extra_calls=0;
 assert.equal(ok(comparison({groups:[group({light:noUpgradeTrigger})]})),false);
 const malformed=JSON.parse(JSON.stringify(succeededLight));malformed.upgrade=null;
 assert.equal(ok(comparison({groups:[group({light:malformed})]})),false);
 const overlapping=JSON.parse(JSON.stringify(succeededLight));overlapping.upgrade={...overlapping.upgrade,unrecorded_operations:1};
 assert.equal(ok(comparison({groups:[group({light:overlapping})]})),false);
 const overSucceeded=JSON.parse(JSON.stringify(succeededLight));overSucceeded.succeeded=0;overSucceeded.active=1;
 assert.equal(ok(comparison({groups:[group({paired:false,light:overSucceeded})]})),false);
 const overActive=JSON.parse(JSON.stringify(succeededLight));overActive.upgrade={...overActive.upgrade,succeeded_after_upgrade:0,in_progress_after_upgrade:1};
 assert.equal(ok(comparison({groups:[group({paired:false,light:overActive})]})),false);
 const overNotSucceeded=JSON.parse(JSON.stringify(succeededLight));overNotSucceeded.upgrade={...overNotSucceeded.upgrade,succeeded_after_upgrade:0,not_succeeded_after_upgrade:1};
 assert.equal(ok(comparison({groups:[group({paired:false,light:overNotSucceeded})]})),false);
});
console.log(JSON.stringify({passed,failed:0}));
