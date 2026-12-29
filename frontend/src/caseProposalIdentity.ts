export type ProposalStateExpected = {task_id:string; revision:number};

export type ProposalStateCheck =
 | {ok:false; reason:'invalid_response'|'task_mismatch'|'revision_mismatch'|'record_invalid'|'record_task_mismatch'|'source_revision_invalid'}
 | {ok:true; identity:string|null; historical:boolean; adoptable:boolean; readOnly:boolean};

const nonEmptyString=(value:unknown):value is string=>typeof value==='string'&&value.length>0;
const revisionNumber=(value:unknown):value is number=>typeof value==='number'&&Number.isInteger(value)&&value>=0;

/** Binds the current selection and confirmation to one task, revision and candidate version. */
export function proposalIdentityKey(taskId:string, revision:number, record:unknown):string|null{
 if(!nonEmptyString(taskId)||!revisionNumber(revision)||!record||typeof record!=='object')return null;
 const r=record as {id?:unknown;task_id?:unknown;proposal_token?:unknown};
 if(!nonEmptyString(r.id)||!nonEmptyString(r.proposal_token)||r.task_id!==taskId)return null;
 return [taskId,revision,r.id,r.proposal_token].join('\u0000');
}

/** Validates a GET state response against the task and revision it was requested for. Historical records stay read-only. */
export function checkProposalState(value:unknown, expected:ProposalStateExpected):ProposalStateCheck{
 if(!value||typeof value!=='object'||Array.isArray(value))return {ok:false,reason:'invalid_response'};
 const state=value as {task_id?:unknown;revision?:unknown;record?:unknown;stale?:unknown;can_adopt?:unknown};
 if(!nonEmptyString(state.task_id))return {ok:false,reason:'invalid_response'};
 if(state.task_id!==expected.task_id)return {ok:false,reason:'task_mismatch'};
 if(!revisionNumber(state.revision)||state.revision!==expected.revision)return {ok:false,reason:'revision_mismatch'};
 if(state.record===null||state.record===undefined)return {ok:true,identity:null,historical:false,adoptable:false,readOnly:true};
 const record=state.record;
 if(typeof record!=='object'||Array.isArray(record))return {ok:false,reason:'record_invalid'};
 const r=record as {id?:unknown;task_id?:unknown;proposal_token?:unknown;origin_revision?:unknown;status?:unknown};
 if(r.task_id!==state.task_id)return {ok:false,reason:'record_task_mismatch'};
 if(!nonEmptyString(r.id)||!nonEmptyString(r.proposal_token))return {ok:false,reason:'record_invalid'};
 if(!revisionNumber(r.origin_revision))return {ok:false,reason:'source_revision_invalid'};
 const identity=proposalIdentityKey(expected.task_id,expected.revision,record);
 if(!identity)return {ok:false,reason:'record_invalid'};
 const historical=r.origin_revision!==state.revision;
 const adoptable=!historical&&r.status==='proposed'&&state.stale!==true&&state.can_adopt===true;
 return {ok:true,identity,historical,adoptable,readOnly:!adoptable};
}

/** Confirmation is tied to the candidate identity and the exact selected item set. */
export function confirmationToken(identity:string|null, selected:string[]):string{
 if(!identity||!Array.isArray(selected))return '';
 const ids=[...new Set(selected.filter(id=>nonEmptyString(id)))].sort();
 if(!ids.length)return '';
 return identity+'\u0001'+ids.join('\u0001');
}

export function canSubmitAdopt(input:{identity:string|null;selected:string[];acknowledged:boolean;confirmed:string;adoptable:boolean}):boolean{
 const token=confirmationToken(input.identity,input.selected);
 return input.adoptable&&input.acknowledged&&!!token&&input.confirmed===token;
}

/** POST receipts must describe the same task; generation keeps the revision, adoption advances it by one. */
export function proposalReceiptMatches(kind:'generate'|'adopt', receipt:unknown, expected:ProposalStateExpected):boolean{
 if(!receipt||typeof receipt!=='object'||Array.isArray(receipt))return false;
 const r=receipt as {id?:unknown;revision?:unknown};
 if(r.id!==expected.task_id||!revisionNumber(r.revision))return false;
 return r.revision===(kind==='adopt'?expected.revision+1:expected.revision);
}
