const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {validCaseRouteComparison,caseRouteComparisonEvidence,caseRouteComparisonEvidenceFilename}=require('../src/caseRouteComparison.ts');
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

const compared=(patch={})=>({status:'compared',reason:null,main_samples:1,light_samples:1,only_main:0,only_light:0,same_input_same_rule:1,same_input_rule_changed:0,main_open_issues:0,light_open_issues:0,main_route:'main',light_route:'light',...patch});
const notCompared=(reason,patch={})=>({status:'not_compared',reason,main_samples:null,light_samples:null,only_main:null,only_light:null,same_input_same_rule:null,same_input_rule_changed:null,main_open_issues:null,light_open_issues:null,main_route:null,light_route:null,...patch});
const withCandidate=(value,patch={})=>comparison({groups:[group({candidate_comparison:value,...patch})]});

check(()=>{
 assert.equal(ok(comparison()),true); // old response without candidate_comparison remains valid
 const comparedValue=withCandidate(compared());
 assert.equal(ok(comparedValue),true);assert.equal(ok(JSON.parse(JSON.stringify(comparedValue))),true);
 assert.equal(ok(withCandidate(compared({main_samples:2,only_main:1}))),true);
 assert.equal(ok(withCandidate(compared({light_samples:3,only_light:2}))),true);
 assert.equal(ok(withCandidate(compared({main_samples:12,light_samples:12,same_input_same_rule:0,same_input_rule_changed:12}))),true);
 const upgradedLight=()=>side({extra_calls:1,upgrade:upgrade({triggered_operations:1,succeeded_after_upgrade:1,transfer_metrics:metric({calls:1,returned:1,known_cost_count:1,estimated_usd:'0.000000000000000001'}),upgrade_extra_calls:1})},{calls:2,returned:2,known_cost_count:2,estimated_usd:'0.000000000000000002'});
 assert.equal(ok(withCandidate(compared({main_open_issues:12,light_open_issues:0,light_route:'light_upgrade'}),{light:upgradedLight()})),true);
 assert.equal(ok(withCandidate(compared(),{light:side({upgrade:upgrade()})})),true);
 for(const patch of [
  {reason:'missing_record'},
  {main_samples:0},
  {light_samples:0},
  {main_samples:13},
  {light_samples:'1'},
  {only_main:1},
  {only_light:1},
  {same_input_same_rule:0},
  {same_input_rule_changed:1},
  {main_samples:1,only_main:1,same_input_same_rule:0},
  {only_main:-1},
  {main_open_issues:13},
  {main_open_issues:-1},
  {main_route:'light'},
  {light_route:'main'},
  {light_route:'upgraded'},
  {light_route:'light_upgrade'},
  {extra:'not-allowed'},
 ]){assert.equal(ok(withCandidate(compared(patch))),false,JSON.stringify(patch));}
 assert.equal(ok(withCandidate(compared({light_route:'light_upgrade'}),{light:side({upgrade:upgrade()})})),false);
 assert.equal(ok(withCandidate(compared({light_route:'light'}),{light:upgradedLight()})),false);
 assert.equal(ok(withCandidate({...compared(),extra:true})),false);
 assert.equal(ok(withCandidate({...notCompared('missing_record'),extra:true})),false);
 assert.equal(ok(withCandidate(compared(),{paired:false})),false);
 assert.equal(ok(withCandidate(compared(),{main:side({operations:2,succeeded:1,active:1},{calls:1,returned:1,known_cost_count:1,estimated_usd:'0.000000000000000001'})})),false);
 assert.equal(ok(withCandidate(compared(),{light:side({succeeded:0,paused:1})})),false);
 assert.equal(ok(withCandidate(compared(),{main:zeroSide()})),false);
 assert.equal(ok(withCandidate(compared(),{light:side({}, {calls:1,returned:0,pending:1,known_cost_count:0,unknown_cost_count:1,estimated_usd:'0',held_usd:'0.1'})})),false);
});

check(()=>{
 for(const reason of ['not_paired','in_flight','no_success','multiple_success','missing_record','duplicate_record','legacy_record','mismatch','corrupt_record','ambiguous_inputs','limit_exceeded']){
  let patch={};
  if(reason==='not_paired')patch={paired:false};
  else if(reason==='in_flight')patch={main:side({operations:2,succeeded:1,active:1},{calls:1,returned:1,known_cost_count:1,estimated_usd:'0.000000000000000001'})};
  else if(reason==='no_success')patch={main:side({succeeded:0,paused:1}),light:side({succeeded:0,paused:1})};
  else if(reason==='multiple_success')patch={main:side({operations:2,succeeded:2},{calls:2,returned:2,known_cost_count:2,estimated_usd:'0.000000000000000002',tokens:{input:{known:20,missing:0},output:{known:10,missing:0},total:{known:30,missing:0}}})};
  assert.equal(ok(withCandidate(notCompared(reason),patch)),true,reason);
 }
 assert.equal(ok(withCandidate(notCompared('unknown_reason'))),false);
 assert.equal(ok(withCandidate(notCompared(null))),false);
 assert.equal(ok(withCandidate(notCompared(42))),false);
 assert.equal(ok(withCandidate(notCompared('missing_record',{main_samples:0}))),false);
 assert.equal(ok(withCandidate(notCompared('missing_record',{reason:'not_paired'}))),false);
 assert.equal(ok(withCandidate(notCompared('missing_record',{main_route:'main'}))),false);
 assert.equal(ok(withCandidate(notCompared('missing_record',{light_route:'light'}))),false);
 assert.equal(ok(withCandidate({...notCompared('missing_record'),main_samples:undefined})),false);
 assert.equal(ok(withCandidate(notCompared('missing_record',{paired:false}))),false);
 assert.equal(ok(withCandidate(notCompared('not_paired'))),false); // paired is true by default
 assert.equal(ok(withCandidate(notCompared('in_flight'))),false);
 assert.equal(ok(withCandidate(notCompared('no_success'))),false);
 assert.equal(ok(withCandidate(notCompared('multiple_success'))),false);
 assert.equal(ok(withCandidate(notCompared('no_success'),{main:side({succeeded:0,paused:1}),light:side({succeeded:0,paused:1})})),true);
 assert.equal(ok(withCandidate(notCompared('multiple_success'),{main:side({operations:2,succeeded:2},{calls:2,returned:2,known_cost_count:2,estimated_usd:'0.000000000000000002',tokens:{input:{known:20,missing:0},output:{known:10,missing:0},total:{known:30,missing:0}}})})),true);
 assert.equal(ok(withCandidate(notCompared('missing_record'),{main:side({succeeded:0,paused:1})})),false);
 assert.equal(ok(withCandidate(notCompared('missing_record'),{light:side({succeeded:0,paused:1})})),false);
 for(const status of ['other',null,1])assert.equal(ok(withCandidate({...notCompared('missing_record'),status})),false);
 assert.equal(ok(withCandidate(null)),false);
 assert.equal(ok(comparison({groups:[group({candidate_comparison:undefined})]})),true);
});

const READ_AT='2026-12-29T01:02:03.456Z';
const evidenceOf=(value,id='task-1',rev=2,at=READ_AT)=>caseRouteComparisonEvidence(value,id,rev,at);
const deepClone=value=>JSON.parse(JSON.stringify(value));

check(()=>{
 const base=comparison({groups:[group({
  candidate_comparison:compared({same_input_same_rule:0,same_input_rule_changed:1,light_route:'light_upgrade'}),
  light:side({extra_calls:1,upgrade:upgrade({triggered_operations:1,succeeded_after_upgrade:1,transfer_metrics:metric({calls:1,returned:1,known_cost_count:1,estimated_usd:'0.000000000000000001'}),upgrade_extra_calls:1})},{calls:2,returned:2,known_cost_count:2,estimated_usd:'0.000000000000000002'})
 })]});
 const value=deepClone(base);
 value.secret_top='TOP_SECRET';
 value.groups[0].secret_group='GROUP_SECRET';
 value.groups[0].main.secret_side='SIDE_SECRET';
 value.groups[0].main.metrics.secret_metric='METRIC_SECRET';
 value.groups[0].main.metrics.tokens.secret_tokens='TOKENS_SECRET';
 value.groups[0].main.metrics.tokens.input.secret_token='TOKEN_SECRET';
 value.groups[0].light.upgrade.secret_upgrade='UPGRADE_SECRET';
 value.groups[0].light.upgrade.transfer_metrics.secret_transfer='TRANSFER_SECRET';
 assert.equal(ok(value),true);
 const copy=deepClone(value),out=evidenceOf(value);
 assert.deepEqual(value,copy);
 const text=JSON.stringify(out);
 for(const marker of ['TOP_SECRET','GROUP_SECRET','SIDE_SECRET','METRIC_SECRET','TOKENS_SECRET','TOKEN_SECRET','UPGRADE_SECRET','TRANSFER_SECRET'])assert.equal(text.includes(marker),false,marker);
 assert.deepEqual(Object.keys(out).sort(),['business_quality_verified','candidate_compared_groups','candidate_missing_groups','candidate_not_compared_groups','candidate_present_groups','claims_note','desensitization_scope','excluded_case_entries','excluded_history_present','export_kind','export_schema_version','groups','groups_note','ledger_changed','legacy_missing_note','network_requested','page_read_at_note','page_read_at_utc','paired_groups','savings_verified','source_schema_version','source_verification','task_id','task_revision','total_groups','transfer_subtotal_note','unmatched_legacy_runs','unpaired_groups']);
 assert.equal(out.total_groups,1);
 assert.equal(out.paired_groups,1);
 assert.equal(out.unpaired_groups,0);
 assert.equal(out.candidate_present_groups,1);
 assert.equal(out.candidate_compared_groups,1);
 assert.equal(out.candidate_not_compared_groups,0);
 assert.equal(out.candidate_missing_groups,0);
 assert.deepEqual(Object.keys(out.groups[0].main.metrics.tokens.input).sort(),['known','missing']);
 assert.equal(typeof out.groups[0].light.metrics.estimated_usd,'string');
 assert.equal(typeof out.groups[0].main.operations,'number');
 assert.equal(out.task_id,'task-1');
 assert.equal(out.task_revision,2);
 assert.equal(out.page_read_at_utc,READ_AT);
 assert.ok(out.page_read_at_note.includes('UTC')&&out.page_read_at_note.includes('非后台结算时间'));
 assert.ok(out.desensitization_scope.includes('任务ID')&&out.desensitization_scope.includes('摘要')&&out.desensitization_scope.includes('不含建议正文')&&out.desensitization_scope.includes('供应商'));
 assert.ok(out.claims_note.includes('不代表业务质量')&&out.claims_note.includes('节省费用')&&out.claims_note.includes('供应商账单'));
 assert.ok(out.transfer_subtotal_note.includes('不是额外费用'));
 const c=out.groups[0].candidate_comparison;
 assert.equal(c.same_input_rule_changed,1);
 assert.ok(c.status_note.includes('规则有变'));
 assert.equal(c.main_route,'main');
 assert.equal(c.light_route,'light_upgrade');
 assert.equal(out.groups[0].light.upgrade.transfer_metrics.calls,1);
 assert.ok(out.groups[0].light.upgrade_note.includes('不是额外费用'));
 const withCandidateExtra=deepClone(base);
 withCandidateExtra.groups[0].candidate_comparison.secret='CAND_SECRET';
 assert.equal(ok(withCandidateExtra),false);
 assert.throws(()=>evidenceOf(withCandidateExtra));
});

check(()=>{
 const legacy=evidenceOf(comparison({groups:[group()]}));
 assert.equal(legacy.groups[0].candidate_comparison,null);
 assert.equal(legacy.groups[0].candidate_comparison_missing,true);
 assert.ok(legacy.groups[0].candidate_comparison_missing_note.includes('旧版'));
 assert.equal(legacy.groups[0].main.upgrade,null);
 assert.equal(legacy.groups[0].main.upgrade_missing,true);
 assert.ok(legacy.groups[0].main.upgrade_missing_note.length>0);
 assert.equal(legacy.groups[0].light.upgrade_missing,true);
 assert.equal(legacy.total_groups,1);
 assert.equal(legacy.paired_groups,1);
 assert.equal(legacy.unpaired_groups,0);
 assert.equal(legacy.candidate_present_groups,0);
 assert.equal(legacy.candidate_compared_groups,0);
 assert.equal(legacy.candidate_not_compared_groups,0);
 assert.equal(legacy.candidate_missing_groups,1);
 assert.equal(legacy.groups_note,null);
 assert.ok(legacy.groups[0].paired_note.includes('配对仅表示'));

 const notComparedOut=evidenceOf(withCandidate(notCompared('missing_record')));
 const nc=notComparedOut.groups[0].candidate_comparison;
 assert.equal(nc.status,'not_compared');
 assert.equal(nc.reason,'missing_record');
 assert.ok(nc.not_compared_reason_label.includes('缺少'));
 assert.ok(nc.status_note.includes('未对比'));
 assert.equal(nc.main_samples,null);
 assert.equal(notComparedOut.total_groups,1);
 assert.equal(notComparedOut.paired_groups,1);
 assert.equal(notComparedOut.candidate_present_groups,1);
 assert.equal(notComparedOut.candidate_compared_groups,0);
 assert.equal(notComparedOut.candidate_not_compared_groups,1);
 assert.equal(notComparedOut.candidate_missing_groups,0);

 const empty=evidenceOf(comparison({groups:[],unmatched_legacy_runs:4,excluded_case_entries:2,excluded_history_present:true}));
 assert.equal(empty.total_groups,0);
 assert.equal(empty.paired_groups,0);
 assert.equal(empty.unpaired_groups,0);
 assert.equal(empty.candidate_present_groups,0);
 assert.equal(empty.candidate_compared_groups,0);
 assert.equal(empty.candidate_not_compared_groups,0);
 assert.equal(empty.candidate_missing_groups,0);
 assert.ok(empty.groups_note.includes('未形成对比'));
 assert.equal(empty.groups.length,0);
 assert.equal(empty.unmatched_legacy_runs,4);
 assert.equal(empty.excluded_history_present,true);

 const unpaired=evidenceOf(comparison({groups:[group({paired:false,light:zeroSide()})]}));
 assert.ok(unpaired.groups[0].paired_note.includes('不作通过比较'));
 assert.equal(unpaired.total_groups,1);
 assert.equal(unpaired.paired_groups,0);
 assert.equal(unpaired.unpaired_groups,1);
 assert.equal(unpaired.candidate_present_groups,0);
 assert.equal(unpaired.candidate_compared_groups,0);
 assert.equal(unpaired.candidate_not_compared_groups,0);
 assert.equal(unpaired.candidate_missing_groups,1);

 const D3='c'.repeat(64);
 const partial=evidenceOf(comparison({groups:[
  group({candidate_comparison:compared()}),
  group({input_sha256:D2,paired:false,light:zeroSide(),candidate_comparison:notCompared('not_paired')}),
  group({input_sha256:D3}),
 ]}));
 assert.equal(partial.total_groups,3);
 assert.equal(partial.paired_groups,2);
 assert.equal(partial.unpaired_groups,1);
 assert.equal(partial.candidate_present_groups,2);
 assert.equal(partial.candidate_compared_groups,1);
 assert.equal(partial.candidate_not_compared_groups,1);
 assert.equal(partial.candidate_missing_groups,1);
 assert.equal(partial.groups[0].candidate_comparison.status,'compared');
 assert.equal(partial.groups[1].candidate_comparison.status,'not_compared');
 assert.equal(partial.groups[1].candidate_comparison.reason,'not_paired');
 assert.equal(partial.groups[1].candidate_comparison_missing,false);
 assert.equal(partial.groups[2].candidate_comparison,null);
 assert.equal(partial.groups[2].candidate_comparison_missing,true);
 assert.ok(partial.groups[2].candidate_comparison_missing_note.includes('旧版'));
});

check(()=>{
 const value=comparison();
 assert.throws(()=>evidenceOf(value,'task-2',2));
 assert.throws(()=>evidenceOf(value,'task-1',1));
 assert.throws(()=>evidenceOf(value,'task-1',2,'2026-12-29 01:02:03'));
 assert.throws(()=>evidenceOf(value,'task-1',2,'2026-12-29T01:02:03Z'));
 assert.throws(()=>caseRouteComparisonEvidenceFilename(0,READ_AT));
 assert.throws(()=>caseRouteComparisonEvidenceFilename(2,'bad'));
 const name=caseRouteComparisonEvidenceFilename(2,READ_AT);
 assert.equal(name,'sierra-case-route-comparison-r2-20261229t010203z.json');
 assert.equal(/^[a-z0-9.-]+$/.test(name),true);
 const badCount=comparison({groups:[group({main:side({}, {returned:2})})]});
 assert.equal(ok(badCount),false);
 assert.throws(()=>evidenceOf(badCount));
 const badSample=comparison({groups:[group({candidate_comparison:compared({only_main:1})})]});
 assert.equal(ok(badSample),false);
 assert.throws(()=>evidenceOf(badSample));
 const badIdentity=comparison();badIdentity.task_id='other';
 assert.throws(()=>evidenceOf(badIdentity));
});
console.log(JSON.stringify({passed,failed:0}));
