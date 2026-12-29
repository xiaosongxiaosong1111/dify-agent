/** Pure validators and draft/version helpers for task budget GET and write receipts. */
export type BudgetEntry={
 id:string;revision:number;kind:string;model:string;status:'reserved'|'settled'|'unknown'|'reconciled';
 charged_usd:string|null;reserved_usd:string|null;cost_basis:string;usage:unknown;
 partial_reported_usage?:unknown;partial_usage_is_final?:boolean;elapsed_seconds?:number;
 reconciliation?:{note:string;source:string;previous_reserved_usd?:string|null;actual_cost_usd?:string;created_at?:string};
};
export type PolicyHistoryItem={before:string|null;after:string|null;note:string;created_at:string};
export type Budget={
 id:string;task_revision:number;policy_revision:number;limit_usd:string|null;created_at:string|null;
 excluded_history_present:boolean;known_estimated_usd:string;held_estimated_usd:string;
 remaining_estimated_usd:string|null;unknown_count:number;pending_count:number;blocker:string|null;
 entries:BudgetEntry[];policy_history:PolicyHistoryItem[];excluded_dify_run_records:number;scope_note:string;
};
export type ManualBillDraft={cost:string;note:string;ack:boolean};
export type BudgetForm={limit:string;enable:boolean;note:string;ack:boolean;historyAck:boolean;dirty:boolean};
export type BudgetWriteExpectation=
 |{kind:'policy';taskId:string;taskRevision:number;policyRevision:number;previousLimitUsd:string|null;nextLimitUsd:string|null;note:string;previousHistoryLength:number}
 |{kind:'reconcile';taskId:string;taskRevision:number;policyRevision:number;entryId:string;actualCostUsd:string;note:string;previousReservedUsd:string|null;previousHistoryLength:number};

const SERVER_MONEY=/^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?$/;
const INPUT_MONEY=/^\+?(?:([0-9]+)(?:\.([0-9]*))?|\.([0-9]+))(?:[eE]([+-]?[0-9]+))?$/;
const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v);
const integer=(v:unknown,min=0,max=1000000000)=>Number.isSafeInteger(v)&&Number(v)>=min&&Number(v)<=max;
const money=(v:unknown):v is string=>typeof v==='string'&&v.length<=100&&SERVER_MONEY.test(v);
const nullableMoney=(v:unknown)=>v===null||money(v);
const statuses=new Set(['reserved','settled','unknown','reconciled']);

export function canonicalMoney(value:unknown):string|null{
 if(typeof value!=='string'||value.length>100)return null;
 const match=INPUT_MONEY.exec(value);
 if(!match)return null;
 const exponentInput=Number(match[4]??0);
 if(!Number.isSafeInteger(exponentInput)||Math.abs(exponentInput)>10000)return null;
 const digits=(match[1]??'')+(match[2]??match[3]??''),fractionLength=(match[2]??match[3]??'').length;
 let trimmed=digits.replace(/^0+/,'');
 if(!trimmed)return '0';
 const exponent=exponentInput-fractionLength;
 const trailing=trimmed.match(/0+$/)?.[0].length??0;
 if(trailing)trimmed=trimmed.slice(0,-trailing);
 return `${trimmed}e${exponent+trailing}`;
}

export function sameMoney(a:unknown,b:unknown):boolean{
 if(a===null||b===null)return a===b;
 const ca=canonicalMoney(a),cb=canonicalMoney(b);
 return !!ca&&!!cb&&ca===cb;
}

function validEntry(v:unknown):v is BudgetEntry{
 if(!object(v))return false;
 if(typeof v.id!=='string'||!v.id||v.id.length>200||!integer(v.revision,1)||typeof v.kind!=='string'||!v.kind||v.kind.length>100||typeof v.model!=='string'||v.model.length>500||typeof v.status!=='string'||!statuses.has(v.status))return false;
 if(!nullableMoney(v.charged_usd)||!nullableMoney(v.reserved_usd)||typeof v.cost_basis!=='string'||!v.cost_basis)return false;
 if(v.status==='reserved'||v.status==='unknown'){if(v.charged_usd!==null)return false;}
 else if(!money(v.charged_usd))return false;
 if(!('usage' in v)||(v.usage!==null&&!object(v.usage)))return false;
 if(v.partial_reported_usage!==undefined&&v.partial_reported_usage!==null&&!object(v.partial_reported_usage))return false;
 if(v.partial_usage_is_final!==undefined&&typeof v.partial_usage_is_final!=='boolean')return false;
 if(v.elapsed_seconds!==undefined&&(typeof v.elapsed_seconds!=='number'||!Number.isFinite(v.elapsed_seconds)||v.elapsed_seconds<0))return false;
 const reconciliation=v.reconciliation;
 if(reconciliation!==undefined&&reconciliation!==null){
  if(!object(reconciliation)||typeof reconciliation.note!=='string'||!reconciliation.note||reconciliation.note.length>2000||typeof reconciliation.source!=='string'||!reconciliation.source)return false;
  if('actual_cost_usd' in reconciliation&&!money(reconciliation.actual_cost_usd))return false;
  if('previous_reserved_usd' in reconciliation&&!nullableMoney(reconciliation.previous_reserved_usd))return false;
  if('created_at' in reconciliation&&(typeof reconciliation.created_at!=='string'||!reconciliation.created_at))return false;
 }
 if(v.status==='reconciled'){
  if(!object(reconciliation)||reconciliation.source!=='user_declared_bill'||!money(reconciliation.actual_cost_usd)||!nullableMoney(reconciliation.previous_reserved_usd)||typeof reconciliation.created_at!=='string'||!reconciliation.created_at)return false;
 }
 return true;
}

function validPolicyHistoryItem(v:unknown):v is PolicyHistoryItem{
 return object(v)&&nullableMoney(v.before)&&nullableMoney(v.after)&&typeof v.note==='string'&&v.note.length>0&&v.note.length<=2000&&typeof v.created_at==='string'&&!!v.created_at&&v.created_at.length<=100;
}

function validBudgetBase(v:unknown):v is Budget{
 if(!object(v))return false;
 if(typeof v.id!=='string'||!v.id||v.id.length>200||!integer(v.task_revision,1)||!integer(v.policy_revision,0,Number.MAX_SAFE_INTEGER))return false;
 if(!nullableMoney(v.limit_usd)||(v.created_at!==null&&(typeof v.created_at!=='string'||!v.created_at)))return false;
 if(typeof v.excluded_history_present!=='boolean'||!money(v.known_estimated_usd)||!money(v.held_estimated_usd)||!nullableMoney(v.remaining_estimated_usd))return false;
 if(v.limit_usd===null&&v.remaining_estimated_usd!==null)return false;
 if(v.limit_usd!==null&&v.remaining_estimated_usd===null)return false;
 if(!integer(v.unknown_count,0,10000)||!integer(v.pending_count,0,10000)||(v.blocker!==null&&(typeof v.blocker!=='string'||v.blocker.length>2000)))return false;
 const entries=v.entries,history=v.policy_history;
 if(!Array.isArray(entries)||entries.length>10000||!entries.every(validEntry))return false;
 const ids=new Set<string>();
 for(const entry of entries as BudgetEntry[]){if(ids.has(entry.id))return false;ids.add(entry.id);}
 if(!Array.isArray(history)||history.length>10000||!history.every(validPolicyHistoryItem))return false;
 if(v.unknown_count!==(entries as BudgetEntry[]).filter(e=>e.status==='unknown').length||v.pending_count!==(entries as BudgetEntry[]).filter(e=>e.status==='reserved').length)return false;
 return true;
}

 /** Validate a full GET snapshot, not a pure write receipt (which lacks GET-only fields). */
export function validBudgetSnapshot(v:unknown,taskId:string,revision:number):v is Budget{
 if(!validBudgetBase(v))return false;
 return !!taskId&&v.id===taskId&&v.task_revision===revision&&typeof v.scope_note==='string'&&!!v.scope_note.trim()&&v.scope_note.length<=4000&&integer(v.excluded_dify_run_records,0);
}

/** Accept only a full current-identity snapshot that does not roll policy revision backwards. */
export function acceptBudgetSnapshot(v:unknown,taskId:string,revision:number,previousPolicyRevision:number|null):v is Budget{
 if(!validBudgetSnapshot(v,taskId,revision))return false;
 return previousPolicyRevision===null||v.policy_revision>=previousPolicyRevision;
}

/** True when policy, limit, balance, used, reserved, unknown/pending counts or excluded history changed. */
export function budgetSnapshotChanged(previous:Budget|null,next:Budget):boolean{
 if(!previous)return true;
 return previous.policy_revision!==next.policy_revision
  ||!sameMoney(previous.limit_usd,next.limit_usd)
  ||!sameMoney(previous.remaining_estimated_usd,next.remaining_estimated_usd)
  ||!sameMoney(previous.known_estimated_usd,next.known_estimated_usd)
  ||!sameMoney(previous.held_estimated_usd,next.held_estimated_usd)
  ||previous.unknown_count!==next.unknown_count||previous.pending_count!==next.pending_count
  ||previous.excluded_history_present!==next.excluded_history_present||previous.excluded_dify_run_records!==next.excluded_dify_run_records
  ||previous.policy_history.length!==next.policy_history.length;
}

export function validBudgetWriteReceipt(v:unknown,expected:BudgetWriteExpectation):boolean{
 if(!validBudgetBase(v))return false;
 if(v.id!==expected.taskId||v.task_revision!==expected.taskRevision||v.policy_revision!==expected.policyRevision+1)return false;
 if(expected.kind==='policy'){
  if(!sameMoney(v.limit_usd,expected.nextLimitUsd)||v.policy_history.length!==expected.previousHistoryLength+1)return false;
  const last=v.policy_history[v.policy_history.length-1];
  return sameMoney(last.before,expected.previousLimitUsd)&&sameMoney(last.after,expected.nextLimitUsd)&&last.note===expected.note.trim()&&last.created_at.length>0;
 }
 if(v.policy_history.length!==expected.previousHistoryLength)return false;
 const entry=v.entries.find(e=>e.id===expected.entryId);
 if(!entry||entry.status!=='reconciled'||entry.cost_basis!=='user_declared_bill'||!sameMoney(entry.charged_usd,expected.actualCostUsd)||!sameMoney(entry.reserved_usd,expected.previousReservedUsd))return false;
 const reconciliation=entry.reconciliation;
 return !!reconciliation&&reconciliation.source==='user_declared_bill'&&reconciliation.note===expected.note.trim()&&sameMoney(reconciliation.actual_cost_usd,expected.actualCostUsd)&&sameMoney(reconciliation.previous_reserved_usd,expected.previousReservedUsd);
}

export function mergeBudgetForm(current:BudgetForm,previousPolicyRevision:number|null,next:Budget,hasManualDrafts:boolean,revoke=false):{form:BudgetForm;policyChanged:boolean;needsRecheck:boolean}{
 const policyChanged=previousPolicyRevision!==null&&previousPolicyRevision!==next.policy_revision;
 const invalidate=policyChanged||revoke;
 if(current.dirty)return {form:{...current,ack:invalidate?false:current.ack,historyAck:invalidate?false:current.historyAck},policyChanged,needsRecheck:invalidate};
 if(previousPolicyRevision===null||policyChanged)return {form:{limit:next.limit_usd??'5',enable:next.limit_usd!==null,note:'',ack:false,historyAck:false,dirty:false},policyChanged,needsRecheck:invalidate&&hasManualDrafts};
 if(revoke)return {form:{...current,limit:next.limit_usd??'5',enable:next.limit_usd!==null,ack:false,historyAck:false},policyChanged,needsRecheck:hasManualDrafts};
 return {form:{...current,limit:next.limit_usd??'5',enable:next.limit_usd!==null},policyChanged:false,needsRecheck:false};
}

export function mergeManualDrafts(manual:Record<string,ManualBillDraft>,next:Budget,resetAcks:boolean):Record<string,ManualBillDraft>{
 const unknown=new Set(next.entries.filter(e=>e.status==='unknown').map(e=>e.id)),result:Record<string,ManualBillDraft>={};
 for(const [id,draft] of Object.entries(manual)){
  if(!unknown.has(id))continue;
  result[id]={cost:draft.cost,note:draft.note,ack:resetAcks?false:draft.ack};
 }
 return result;
}
