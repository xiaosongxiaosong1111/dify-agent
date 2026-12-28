export type MergeContext={taskId:string;revision:number;referenceId:string|null};
export type MergeReadGuard={context:MergeContext;version:number;draftDirty:boolean};

export function sameMergeContext(a:MergeContext,b:MergeContext):boolean{
 return a.taskId===b.taskId&&a.revision===b.revision&&a.referenceId===b.referenceId;
}

export function previewBelongsToContext(preview:unknown,requested:MergeContext,current:MergeContext):boolean{
 if(!sameMergeContext(requested,current))return false;
 if(!preview||typeof preview!=='object')return false;
 const value=preview as {revision?:unknown;reference_id?:unknown;document_token?:unknown;merge_token?:unknown;conflicts?:unknown};
 return value.revision===current.revision
  &&value.reference_id===current.referenceId
  &&typeof value.document_token==='string'&&value.document_token.length>0
  &&typeof value.merge_token==='string'&&value.merge_token.length>0
  &&Array.isArray(value.conflicts);
}

export function previewMatchesChoices(preview:unknown,choices:Record<string,string>):boolean{
 if(!preview||typeof preview!=='object')return false;
 const conflicts=(preview as {conflicts?:unknown}).conflicts;
 if(!Array.isArray(conflicts))return false;
 const selected=new Map<string,string>();
 for(const item of conflicts){
  if(!item||typeof item!=='object')continue;
  const row=item as {path?:unknown;choice?:unknown};
  if(typeof row.path==='string'&&typeof row.choice==='string')selected.set(row.path,row.choice);
 }
 const entries=Object.entries(choices);
 if(selected.size!==entries.length)return false;
 return entries.every(([path,pick])=>selected.get(path)===pick);
}

export function savedDraftMatchesContext(state:unknown,context:MergeContext):boolean{
 if(!state||typeof state!=='object')return false;
 const record=(state as {record?:unknown}).record;
 if(!record||typeof record!=='object')return false;
 const value=record as {revision?:unknown;reference_id?:unknown;document_token?:unknown};
 return value.revision===context.revision
  &&value.reference_id===context.referenceId
  &&typeof value.document_token==='string'&&value.document_token.length>0;
}

export function fileReadStillCurrent(start:MergeReadGuard,current:MergeReadGuard):boolean{
 return sameMergeContext(start.context,current.context)
  &&start.version===current.version
  &&start.draftDirty===current.draftDirty;
}
