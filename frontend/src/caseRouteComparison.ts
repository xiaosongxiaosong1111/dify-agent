/** Pure validator for the saved same-input case-proposal route comparison. */
export type SideTokens={known:number;missing:number};
export type SideMetric={
 calls:number;returned:number;failed_or_interrupted:number;pending:number;outcome_unknown:number;
 estimated_usd:string;declared_bill_usd:string;known_cost_count:number;unknown_cost_count:number;
 held_usd:string;held_unknown_count:number;
 tokens:Record<'input'|'output'|'total',SideTokens>;
 elapsed_seconds:string;elapsed_missing:number;
};
export type RouteSide={
 operations:number;succeeded:number;paused:number;interrupted:number;active:number;extra_calls:number;
 metrics:SideMetric;
};
export type RouteGroup={input_sha256:string;revision:number;paired:boolean;main:RouteSide;light:RouteSide};
export type CaseRouteComparison={
 schema_version:1;task_id:string;task_revision:number;verification:'saved_case_proposal_routes_only';
 network_requested:false;ledger_changed:false;business_quality_verified:false;savings_verified:false;
 excluded_history_present:boolean;unmatched_legacy_runs:number;excluded_case_entries:number;groups:RouteGroup[];
};

const MAX_GROUPS=100;
const MAX_TOKEN_TOTAL=5e15;
const MAX_COUNT=5000;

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

function validSide(v:unknown):v is RouteSide{
 if(!object(v))return false;
 if(!['operations','succeeded','paused','interrupted','active','extra_calls'].every(k=>integer(v[k])))return false;
 if(!validMetric(v.metrics))return false;
 const operations=Number(v.operations),calls=Number(v.metrics.calls),extras=Number(v.extra_calls);
 if(Number(v.succeeded)+Number(v.paused)+Number(v.interrupted)+Number(v.active)!==operations)return false;
 if(operations===0&&(calls!==0||extras!==0))return false;
 if(calls===0&&extras!==0)return false;
 if(calls>0&&operations===0)return false;
 if(extras>Math.max(0,calls-1))return false;
 if(calls-extras>operations)return false;
 return true;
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
