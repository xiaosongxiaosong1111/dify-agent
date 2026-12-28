export type ProposalApproval={binding:string;ack:boolean;unverified:boolean;mocks:boolean};
export type ApprovalSnapshot={id?:string;observed_at?:string;environment_id?:string|null;environment_stamp?:string|null};
export type ApprovalRecord={id:string;status:string;proposal_token:string;resource_warnings?:string[];candidate?:{notes?:string;open_issues?:unknown[]}|null};
export type ApprovalStateLike={snapshot_current:boolean;snapshot:ApprovalSnapshot|null;record:ApprovalRecord|null;stale:boolean;can_adopt:boolean;diffs:unknown[]};

export const SNAPSHOT_TTL_MS=15*60*1000;

function stable(value:unknown):unknown{
 if(Array.isArray(value))return value.map(stable);
 if(value&&typeof value==='object'){
  const out:Record<string,unknown>={};
  for(const key of Object.keys(value as Record<string,unknown>).sort()){
   const item=(value as Record<string,unknown>)[key];
   if(item!==undefined)out[key]=stable(item);
  }
  return out;
 }
 return value;
}

export function snapshotExpiresAt(snapshot:unknown):number|null{
 if(!snapshot||typeof snapshot!=='object'||Array.isArray(snapshot))return null;
 const raw=(snapshot as {observed_at?:unknown}).observed_at;
 if(typeof raw!=='string')return null;
 const observed=Date.parse(raw);
 return Number.isFinite(observed)?observed+SNAPSHOT_TTL_MS:null;
}

export function snapshotExpired(snapshot:unknown,nowMs:number):boolean{
 const expiresAt=snapshotExpiresAt(snapshot);
 return expiresAt===null||!Number.isFinite(nowMs)||nowMs>=expiresAt;
}

export function proposalApprovalBinding(input:{taskId:string;revision:number;state:ApprovalStateLike|null;snapshotUsable:boolean;nowMs:number}):string|null{
 const {taskId,revision,state,snapshotUsable,nowMs}=input;
 if(!state||!state.record)return null;
 const record=state.record;
 const binding={
  task_id:taskId,
  task_revision:revision,
  snapshot:state.snapshot??null,
  snapshot_current:state.snapshot_current,
  snapshot_usable:snapshotUsable,
  snapshot_expired:snapshotExpired(state.snapshot,nowMs),
  stale:state.stale,
  can_adopt:state.can_adopt,
  record_id:record.id,
  record_status:record.status,
  proposal_token:record.proposal_token,
  resource_warnings:record.resource_warnings??[],
  notes:record.candidate?.notes??null,
  open_issues:record.candidate?.open_issues??[],
  diffs:state.diffs??[],
 };
 return JSON.stringify(stable(binding));
}

export function approvalForBinding(approval:ProposalApproval|null,binding:string|null):ProposalApproval|null{
 return approval&&binding&&approval.binding===binding?approval:null;
}
