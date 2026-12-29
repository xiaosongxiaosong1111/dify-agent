/** Pure validator for the saved same-input case-proposal route comparison. */
export type SideTokens={known:number;missing:number};
export type SideMetric={
 calls:number;returned:number;failed_or_interrupted:number;pending:number;outcome_unknown:number;
 estimated_usd:string;declared_bill_usd:string;known_cost_count:number;unknown_cost_count:number;
 held_usd:string;held_unknown_count:number;
 tokens:Record<'input'|'output'|'total',SideTokens>;
 elapsed_seconds:string;elapsed_missing:number;
};
export type SideUpgrade={
 unrecorded_operations:number;triggered_operations:number;succeeded_after_upgrade:number;
 in_progress_after_upgrade:number;not_succeeded_after_upgrade:number;
 triggered_without_transfer_ledger:number;transfer_metrics:SideMetric;
 upgrade_extra_calls:number;ordinary_retry_calls:number;unattributed_extra_calls:number;
};
export type RouteSide={
 operations:number;succeeded:number;paused:number;interrupted:number;active:number;extra_calls:number;
 metrics:SideMetric;upgrade?:SideUpgrade;
};
export type CandidateComparisonReason='not_paired'|'in_flight'|'no_success'|'multiple_success'|'missing_record'|'duplicate_record'|'legacy_record'|'mismatch'|'corrupt_record'|'ambiguous_inputs'|'limit_exceeded';
export type CandidateComparison={
 status:'compared'|'not_compared';reason:CandidateComparisonReason|null;
 main_samples:number|null;light_samples:number|null;only_main:number|null;only_light:number|null;
 same_input_same_rule:number|null;same_input_rule_changed:number|null;
 main_open_issues:number|null;light_open_issues:number|null;
 main_route:'main'|null;light_route:'light'|'light_upgrade'|null;
};
export type RouteGroup={input_sha256:string;revision:number;paired:boolean;main:RouteSide;light:RouteSide;candidate_comparison?:CandidateComparison};
export type CaseRouteComparison={
 schema_version:1;task_id:string;task_revision:number;verification:'saved_case_proposal_routes_only';
 network_requested:false;ledger_changed:false;business_quality_verified:false;savings_verified:false;
 excluded_history_present:boolean;unmatched_legacy_runs:number;excluded_case_entries:number;groups:RouteGroup[];
};

const MAX_GROUPS=100;
const MAX_TOKEN_TOTAL=5e15;
const MAX_COUNT=5000;
const MAX_SAMPLES=12;
const CANDIDATE_REASONS=new Set<string>(['not_paired','in_flight','no_success','multiple_success','missing_record','duplicate_record','legacy_record','mismatch','corrupt_record','ambiguous_inputs','limit_exceeded']);
const CANDIDATE_KEYS=new Set<string>(['status','reason','main_samples','light_samples','only_main','only_light','same_input_same_rule','same_input_rule_changed','main_open_issues','light_open_issues','main_route','light_route']);
const CANDIDATE_NULL_FIELDS=['main_samples','light_samples','only_main','only_light','same_input_same_rule','same_input_rule_changed','main_open_issues','light_open_issues','main_route','light_route'] as const;
const CANDIDATE_RECORD_REASONS=new Set<string>(['missing_record','duplicate_record','legacy_record','mismatch','corrupt_record','ambiguous_inputs','limit_exceeded']);

const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v);
const integer=(v:unknown,max=MAX_COUNT)=>Number.isSafeInteger(v)&&Number(v)>=0&&Number(v)<=max;
const decimal=(v:unknown):v is string=>typeof v==='string'&&v.length<=100&&/^(0|[1-9][0-9]*)(\.[0-9]+)?$/.test(v);
const zeroDecimal=(v:unknown)=>decimal(v)&&/^0(?:\.0+)?$/.test(v);

function validMetric(v:unknown):v is SideMetric{
 if(!object(v))return false;
 if(!['calls','returned','failed_or_interrupted','pending','outcome_unknown','known_cost_count','unknown_cost_count','held_unknown_count','elapsed_missing'].every(k=>integer(v[k])))return false;
 if(!['estimated_usd','declared_bill_usd','held_usd','elapsed_seconds'].every(k=>decimal(v[k])))return false;
 const n=Number(v.calls);
 if(Number(v.returned)+Number(v.failed_or_interrupted)+Number(v.pending)+Number(v.outcome_unknown)!==n)return false;
 if(Number(v.known_cost_count)+Number(v.unknown_cost_count)!==n)return false;
 if(Number(v.held_unknown_count)>Number(v.unknown_cost_count))return false;
 if(Number(v.pending)>Number(v.unknown_cost_count))return false;
 if(Number(v.elapsed_missing)>n)return false;
 if(n===0&&!['estimated_usd','declared_bill_usd','held_usd','elapsed_seconds'].every(k=>zeroDecimal(v[k])))return false;
 if(Number(v.known_cost_count)===0&&(!zeroDecimal(v.estimated_usd)||!zeroDecimal(v.declared_bill_usd)))return false;
 if(Number(v.unknown_cost_count)===0&&!zeroDecimal(v.held_usd))return false;
 if(!object(v.tokens))return false;
 return ['input','output','total'].every(k=>{
  const token=(v.tokens as Record<string,unknown>)[k];
  if(!object(token)||!integer(token.known,MAX_TOKEN_TOTAL)||!integer(token.missing,n))return false;
  return Number(token.missing)!==n||Number(token.known)===0;
 });
}

function terminal(side:RouteSide){return side.succeeded+side.paused+side.interrupted;}
function nonReserved(side:RouteSide){return side.metrics.calls-side.metrics.pending;}
function decimalLE(a:unknown,b:unknown){
 if(!decimal(a)||!decimal(b))return false;
 const [ai,af='']=a.split('.'),[bi,bf='']=b.split('.');
 if(ai.length!==bi.length)return ai.length<bi.length;
 if(ai!==bi)return ai<bi;
 const width=Math.max(af.length,bf.length);
 return af.padEnd(width,'0')<=bf.padEnd(width,'0');
}

const UPGRADE_COUNTS=['unrecorded_operations','triggered_operations','succeeded_after_upgrade',
 'in_progress_after_upgrade','not_succeeded_after_upgrade','triggered_without_transfer_ledger',
 'upgrade_extra_calls','ordinary_retry_calls','unattributed_extra_calls'] as const;

function validUpgrade(v:unknown,side:RouteSide):v is SideUpgrade{
 if(!object(v))return false;
 if(!UPGRADE_COUNTS.every(k=>integer(v[k])))return false;
 if(!validMetric(v.transfer_metrics))return false;
 const u=v as unknown as SideUpgrade,t=u.transfer_metrics,m=side.metrics;
 if(u.succeeded_after_upgrade+u.in_progress_after_upgrade+u.not_succeeded_after_upgrade!==u.triggered_operations)return false;
 if(u.succeeded_after_upgrade>side.succeeded||u.in_progress_after_upgrade>side.active||u.not_succeeded_after_upgrade>side.paused+side.interrupted)return false;
 if(u.triggered_operations+u.unrecorded_operations>side.operations)return false;
 if(u.triggered_without_transfer_ledger>u.triggered_operations)return false;
 if(u.upgrade_extra_calls+u.ordinary_retry_calls+u.unattributed_extra_calls!==side.extra_calls)return false;
 if(u.upgrade_extra_calls>u.transfer_metrics.calls||u.upgrade_extra_calls>u.triggered_operations)return false;
 if(u.succeeded_after_upgrade>u.transfer_metrics.calls)return false;
 if(u.triggered_operations===0&&t.calls!==0)return false;
 if(t.calls>m.calls||t.returned>m.returned||t.failed_or_interrupted>m.failed_or_interrupted||t.pending>m.pending||t.outcome_unknown>m.outcome_unknown)return false;
 if(t.known_cost_count>m.known_cost_count||t.unknown_cost_count>m.unknown_cost_count||t.held_unknown_count>m.held_unknown_count||t.elapsed_missing>m.elapsed_missing)return false;
 if(!decimalLE(t.estimated_usd,m.estimated_usd)||!decimalLE(t.declared_bill_usd,m.declared_bill_usd)||!decimalLE(t.held_usd,m.held_usd)||!decimalLE(t.elapsed_seconds,m.elapsed_seconds))return false;
 return (['input','output','total'] as const).every(k=>t.tokens[k].known<=m.tokens[k].known&&t.tokens[k].missing<=m.tokens[k].missing);
}

function validSide(v:unknown):v is RouteSide{
 if(!object(v))return false;
 if(!['operations','succeeded','paused','interrupted','active','extra_calls'].every(k=>integer(v[k])))return false;
 if(!validMetric(v.metrics))return false;
 if(v.upgrade!==undefined&&!validUpgrade(v.upgrade,v as unknown as RouteSide))return false;
 const operations=Number(v.operations),calls=Number(v.metrics.calls),extras=Number(v.extra_calls);
 if(Number(v.succeeded)+Number(v.paused)+Number(v.interrupted)+Number(v.active)!==operations)return false;
 if(operations===0&&(calls!==0||extras!==0))return false;
 if(calls===0&&extras!==0)return false;
 if(calls>0&&operations===0)return false;
 if(extras>Math.max(0,calls-1))return false;
 if(calls-extras>operations)return false;
 return true;
}

function validCandidateComparison(v:unknown,main:RouteSide,light:RouteSide,paired:boolean):v is CandidateComparison{
 if(!object(v))return false;
 for(const key of Object.keys(v)){if(!CANDIDATE_KEYS.has(key))return false;}
 if(v.status!=='compared'&&v.status!=='not_compared')return false;
 const active=main.active>0||light.active>0||main.metrics.pending>0||light.metrics.pending>0;
 if(v.status==='compared'){
  if(v.reason!==null)return false;
  if(!integer(v.main_samples,MAX_SAMPLES)||Number(v.main_samples)<1)return false;
  if(!integer(v.light_samples,MAX_SAMPLES)||Number(v.light_samples)<1)return false;
  for(const k of ['only_main','only_light','same_input_same_rule','same_input_rule_changed','main_open_issues','light_open_issues']){
   if(!integer(v[k],MAX_SAMPLES))return false;
  }
  if(Number(v.only_main)+Number(v.same_input_same_rule)+Number(v.same_input_rule_changed)!==Number(v.main_samples))return false;
  if(Number(v.only_light)+Number(v.same_input_same_rule)+Number(v.same_input_rule_changed)!==Number(v.light_samples))return false;
  if(v.main_route!=='main'||(v.light_route!=='light'&&v.light_route!=='light_upgrade'))return false;
  const upgrade=light.upgrade;
  if(v.light_route==='light_upgrade'){
   if(!upgrade||upgrade.triggered_operations<1||upgrade.succeeded_after_upgrade<1)return false;
  }else if(upgrade&&upgrade.succeeded_after_upgrade!==0)return false;
  if(!paired||active)return false;
  if(main.succeeded!==1||light.succeeded!==1)return false;
  return true;
 }
 const reasonValue=v.reason;
 if(typeof reasonValue!=='string'||!CANDIDATE_REASONS.has(reasonValue))return false;
 for(const k of CANDIDATE_NULL_FIELDS){if(v[k]!==null)return false;}
 const reason=reasonValue;
 if(reason==='not_paired')return paired===false;
 if(!paired)return false;
 if(reason==='in_flight')return active;
 if(active)return false;
 if(reason==='no_success')return main.succeeded===0||light.succeeded===0;
 if(reason==='multiple_success')return main.succeeded>=1&&light.succeeded>=1&&(main.succeeded>1||light.succeeded>1);
 if(CANDIDATE_RECORD_REASONS.has(reason))return main.succeeded===1&&light.succeeded===1;
 return false;
}

function validGroup(v:unknown,taskRevision:number):v is RouteGroup{
 if(!object(v))return false;
 if(typeof v.input_sha256!=='string'||!/^[a-f0-9]{64}$/.test(v.input_sha256))return false;
 if(!Number.isSafeInteger(v.revision)||Number(v.revision)<1||Number(v.revision)>taskRevision)return false;
 if(typeof v.paired!=='boolean')return false;
 if(!validSide(v.main)||!validSide(v.light))return false;
 const main=v.main as RouteSide,light=v.light as RouteSide;
 if(main.operations===0&&light.operations===0)return false;
 if(v.paired&&(terminal(main)<1||terminal(light)<1||nonReserved(main)<1||nonReserved(light)<1))return false;
 if(v.candidate_comparison!==undefined&&!validCandidateComparison(v.candidate_comparison,main,light,v.paired))return false;
 return true;
}

export function validCaseRouteComparison(value:unknown,taskId:string,revision:number):value is CaseRouteComparison{
 if(!object(value))return false;
 if(typeof taskId!=='string'||!taskId||taskId.length>100)return false;
 if(!Number.isSafeInteger(revision)||revision<1)return false;
 if(value.schema_version!==1||value.task_id!==taskId||value.task_revision!==revision)return false;
 if(value.verification!=='saved_case_proposal_routes_only')return false;
 if(!['network_requested','ledger_changed','business_quality_verified','savings_verified'].every(k=>value[k]===false))return false;
 if(typeof value.excluded_history_present!=='boolean')return false;
 if(!integer(value.unmatched_legacy_runs,Number.MAX_SAFE_INTEGER)||!integer(value.excluded_case_entries,Number.MAX_SAFE_INTEGER))return false;
 if(!Array.isArray(value.groups)||value.groups.length>MAX_GROUPS)return false;
 const seen=new Set<string>();
 for(const group of value.groups){
  if(!validGroup(group,revision))return false;
  const key=`${group.revision}:${group.input_sha256}`;
  if(seen.has(key))return false;
  seen.add(key);
 }
 return true;
}
