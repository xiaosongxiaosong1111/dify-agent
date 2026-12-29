/** Pure validators and draft/merge helpers for assistant routing GET and save receipts. */
export type RoutingPricing={input_per_million_usd:number;output_per_million_usd:number;cached_input_per_million_usd?:number};
export type RoutingProvider={id:string;name:string;model:string;base_url?:string;protocol?:string;configuration_revision?:number;has_api_key:boolean;provider_token?:string|null;pricing?:RoutingPricing|null};
export type RoutingSnapshotValue={enabled:boolean;light_provider_id:string|null;provider_token:string|null;scope_version?:number;upgrade?:Record<string,unknown>|null};
export type RoutingHistoryItem={before:RoutingSnapshotValue;after:RoutingSnapshotValue;note:string;created_at:string;task_revision:number;source:string};
export type RoutingUpgrade={enabled:boolean;scope_version:number;ready:boolean;blocker:string|null;main_provider:RoutingProvider|null;max_model_http_requests:number;max_output_tokens_per_call:number;round_limits:{max_cost_usd:number;max_minutes:number;max_retries:number};scope_note:string};
export type RoutingState={
 id:string;task_revision:number;policy_revision:number;scope_version:number;enabled:boolean;
 light_provider_id:string|null;provider_token:string|null;history:RoutingHistoryItem[];
 upgrade:RoutingUpgrade;eligible:RoutingProvider[];selected_provider:RoutingProvider|null;
 blocker:string|null;scope_note:string;required_scope_version:number;
 supported_operations:string[];verification:string;
};
export type RoutingForm={enabled:boolean;selected:string;note:string;ack:boolean;upgradeEnabled:boolean;upgradeAck:boolean;dirty:boolean};
export type RoutingSaveExpectation={
 taskId:string;taskRevision:number;previousPolicyRevision:number;
 previousEnabled:boolean;previousLightProviderId:string|null;previousProviderToken:string|null;previousScopeVersion:number;
 scopeVersion:number;enabled:boolean;lightProviderId:string|null;providerToken:string|null;
 selectedProvider:RoutingProvider|null;
 upgradeEnabled:boolean;upgradeMainProviderId:string|null;upgradeMainProviderToken:string|null;upgradeScopeVersion:number|null;
 upgradeMainProvider:RoutingProvider|null;
 previousHistoryLength:number;note:string;
};

const RATE_KEYS=new Set(['input_per_million_usd','output_per_million_usd','cached_input_per_million_usd']);
const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v);
const integer=(v:unknown,min=0,max=Number.MAX_SAFE_INTEGER)=>Number.isSafeInteger(v)&&Number(v)>=min&&Number(v)<=max;
const text=(v:unknown,min=1,max:number):v is string=>typeof v==='string'&&v.trim().length>=min&&v.length<=max;

function validPricing(v:unknown):boolean{
 if(v===null)return true;
 if(!object(v)||!Object.keys(v).every(k=>RATE_KEYS.has(k)))return false;
 for(const key of ['input_per_million_usd','output_per_million_usd']){
  const rate=v[key];
  if(typeof rate!=='number'||!Number.isFinite(rate)||rate<0)return false;
 }
 if('cached_input_per_million_usd' in v){
  const rate=v.cached_input_per_million_usd;
  if(typeof rate!=='number'||!Number.isFinite(rate)||rate<0)return false;
 }
 return true;
}

function validProvider(v:unknown,requireToken:boolean):v is RoutingProvider{
 if(!object(v))return false;
 if(!text(v.id,1,200)||!text(v.name,1,500)||!text(v.model,1,500)||typeof v.has_api_key!=='boolean')return false;
 if(requireToken){if(!text(v.provider_token,1,300))return false;}
 else if(v.provider_token!==undefined&&v.provider_token!==null&&!text(v.provider_token,1,300))return false;
 if(v.base_url!==undefined&&(typeof v.base_url!=='string'||v.base_url.length>2000))return false;
 if(v.protocol!==undefined&&(typeof v.protocol!=='string'||v.protocol.length>200))return false;
 if(v.configuration_revision!==undefined&&!integer(v.configuration_revision,0))return false;
 if(v.pricing!==undefined&&!validPricing(v.pricing))return false;
 return true;
}

function samePricing(a:RoutingPricing|null|undefined,b:RoutingPricing|null|undefined):boolean{
 const left=a??null,right=b??null;
 if(left===null||right===null)return left===right;
 return left.input_per_million_usd===right.input_per_million_usd&&left.output_per_million_usd===right.output_per_million_usd&&(left.cached_input_per_million_usd??null)===(right.cached_input_per_million_usd??null);
}

function sameProviderIdentity(expected:RoutingProvider,actual:RoutingProvider):boolean{
 return expected.id===actual.id&&expected.name===actual.name&&expected.model===actual.model&&expected.has_api_key===actual.has_api_key
  &&(expected.base_url??null)===(actual.base_url??null)&&(expected.protocol??null)===(actual.protocol??null)
  &&(expected.configuration_revision??null)===(actual.configuration_revision??null)&&samePricing(expected.pricing,actual.pricing);
}

function validPolicySnapshot(v:unknown):v is RoutingSnapshotValue{
 if(!object(v)||typeof v.enabled!=='boolean')return false;
 if(!(v.light_provider_id===null||text(v.light_provider_id,1,200)))return false;
 if(!(v.provider_token===null||text(v.provider_token,1,300)))return false;
 if(v.scope_version!==undefined&&!integer(v.scope_version,1,1000000))return false;
 if(v.upgrade!==undefined&&v.upgrade!==null&&!object(v.upgrade))return false;
 return true;
}

function validHistoryItem(v:unknown):v is RoutingHistoryItem{
 if(!object(v)||!validPolicySnapshot(v.before)||!validPolicySnapshot(v.after))return false;
 if(!text(v.note,1,2000)||!text(v.created_at,1,100)||!integer(v.task_revision,1))return false;
 return v.source==='user_confirmed';
}

function validUpgrade(v:unknown):v is RoutingUpgrade{
 if(!object(v)||typeof v.enabled!=='boolean'||typeof v.ready!=='boolean')return false;
 if(!integer(v.scope_version,1,1000000)||!(v.blocker===null||text(v.blocker,1,2000)))return false;
 if(!(v.main_provider===null||validProvider(v.main_provider,true)))return false;
 if(!integer(v.max_model_http_requests,1,100)||!integer(v.max_output_tokens_per_call,1,100000000))return false;
 const limits=v.round_limits;
 if(!object(limits))return false;
 if(typeof limits.max_cost_usd!=='number'||!Number.isFinite(limits.max_cost_usd)||limits.max_cost_usd<0)return false;
 if(typeof limits.max_minutes!=='number'||!Number.isFinite(limits.max_minutes)||limits.max_minutes<0)return false;
 if(!integer(limits.max_retries,0,1000))return false;
 return text(v.scope_note,1,4000);
}

export function validRoutingState(v:unknown,taskId:string,revision:number):v is RoutingState{
 if(!object(v))return false;
 if(!text(taskId,1,200)||!integer(revision,1)||v.id!==taskId||v.task_revision!==revision)return false;
 if(!integer(v.policy_revision,0)||!integer(v.scope_version,1,1000000)||!integer(v.required_scope_version,1,1000000))return false;
 if(typeof v.enabled!=='boolean')return false;
 if(!(v.light_provider_id===null||text(v.light_provider_id,1,200)))return false;
 if(!(v.provider_token===null||text(v.provider_token,1,300)))return false;
 const history=v.history;
 if(!Array.isArray(history)||history.length>10000||!history.every(validHistoryItem))return false;
 if(!validUpgrade(v.upgrade))return false;
 const eligible=v.eligible;
 if(!Array.isArray(eligible)||eligible.length>1000||!eligible.every(p=>validProvider(p,true)))return false;
 const ids=new Set<string>();
 for(const provider of eligible as RoutingProvider[]){if(ids.has(provider.id))return false;ids.add(provider.id);}
 const selected=v.selected_provider;
 if(!(selected===null||validProvider(selected,false)))return false;
 if(v.enabled&&(v.light_provider_id===null||v.provider_token===null))return false;
 if(v.light_provider_id===null){if(selected!==null)return false;}
 else if(selected!==null&&(selected as RoutingProvider).id!==v.light_provider_id)return false;
 if(!(v.blocker===null||text(v.blocker,1,2000))||!text(v.scope_note,1,4000))return false;
 const operations=v.supported_operations;
 if(!Array.isArray(operations)||operations.length>20||!operations.every(op=>typeof op==='string'&&op.length>0&&op.length<=100)||!operations.includes('cases'))return false;
 return v.verification==='user_selected_route_not_quality_verified';
}

/** Accept only a full current-identity snapshot that does not roll policy revision backwards. */
export function acceptRoutingSnapshot(v:unknown,taskId:string,revision:number,previousPolicyRevision:number|null):v is RoutingState{
 if(!validRoutingState(v,taskId,revision))return false;
 return previousPolicyRevision===null||v.policy_revision>=previousPolicyRevision;
}

export function validRoutingWriteReceipt(v:unknown,expected:RoutingSaveExpectation):boolean{
 if(!integer(expected.previousPolicyRevision,0)||!integer(expected.previousHistoryLength,0)||!integer(expected.previousScopeVersion,1,1000000)||!integer(expected.scopeVersion,1,1000000)||!text(expected.note,1,2000)||!expected.note.trim())return false;
 if(!validRoutingState(v,expected.taskId,expected.taskRevision))return false;
 if(v.policy_revision!==expected.previousPolicyRevision+1)return false;
 if(v.scope_version!==expected.scopeVersion||v.required_scope_version!==expected.scopeVersion)return false;
 if(v.enabled!==expected.enabled||v.light_provider_id!==expected.lightProviderId||v.provider_token!==expected.providerToken)return false;
 if(expected.enabled&&v.blocker!==null)return false;
 if(expected.enabled){
  const selectedExpected=expected.selectedProvider;
  if(!expected.lightProviderId||!expected.providerToken||!selectedExpected)return false;
  if(!validProvider(selectedExpected,true)||selectedExpected.id!==expected.lightProviderId||selectedExpected.provider_token!==expected.providerToken)return false;
  const selectedReceipt=v.selected_provider;
  if(!selectedReceipt||!sameProviderIdentity(selectedExpected,selectedReceipt))return false;
  if(selectedReceipt.provider_token!==undefined&&selectedReceipt.provider_token!==null&&selectedReceipt.provider_token!==expected.providerToken)return false;
  const eligibleMatch=v.eligible.find(provider=>provider.id===expected.lightProviderId);
  if(!eligibleMatch||!sameProviderIdentity(selectedExpected,eligibleMatch)||eligibleMatch.provider_token!==expected.providerToken)return false;
 }else{
  if(expected.selectedProvider!==null||v.selected_provider!==null)return false;
 }
 if(expected.upgradeEnabled&&!expected.enabled)return false;
 if(v.upgrade.enabled!==expected.upgradeEnabled)return false;
 if(expected.upgradeEnabled){
  const expectedMain=expected.upgradeMainProvider;
  if(!expected.upgradeMainProviderId||!expected.upgradeMainProviderToken||expected.upgradeScopeVersion===null||!expectedMain)return false;
  if(!validProvider(expectedMain,true)||expectedMain.id!==expected.upgradeMainProviderId||expectedMain.provider_token!==expected.upgradeMainProviderToken)return false;
  const main=v.upgrade.main_provider;
  if(v.upgrade.scope_version!==expected.upgradeScopeVersion||!main||!sameProviderIdentity(expectedMain,main)||main.provider_token!==expected.upgradeMainProviderToken)return false;
  if(!v.upgrade.ready||v.upgrade.blocker!==null)return false;
 }else if(expected.upgradeMainProvider!==null)return false;
 if(v.history.length!==expected.previousHistoryLength+1)return false;
 const last=v.history[v.history.length-1];
 if(!last||last.note!==expected.note.trim()||last.task_revision!==expected.taskRevision||last.source!=='user_confirmed'||!last.created_at)return false;
 const before=last.before,after=last.after;
 if(before.enabled!==expected.previousEnabled||before.light_provider_id!==expected.previousLightProviderId||before.provider_token!==expected.previousProviderToken||before.scope_version!==expected.previousScopeVersion)return false;
 if(after.enabled!==expected.enabled||after.light_provider_id!==expected.lightProviderId||after.provider_token!==expected.providerToken||after.scope_version!==expected.scopeVersion)return false;
 if(expected.upgradeEnabled){
  const upgrade=after.upgrade;
  if(!object(upgrade)||upgrade.enabled!==true||upgrade.scope_version!==expected.upgradeScopeVersion||upgrade.main_provider_id!==expected.upgradeMainProviderId||upgrade.main_provider_token!==expected.upgradeMainProviderToken)return false;
 }else if(after.upgrade!==undefined&&after.upgrade!==null){
  const upgrade=after.upgrade;
  if(!object(upgrade)||upgrade.enabled!==false||upgrade.main_provider_id!==null||upgrade.main_provider_token!==null)return false;
 }
 return true;
}

export const emptyRoutingForm:RoutingForm={enabled:false,selected:'',note:'',ack:false,upgradeEnabled:false,upgradeAck:false,dirty:false};

export function freshRoutingForm(state:RoutingState):RoutingForm{
 return {enabled:state.enabled,selected:state.light_provider_id||'',note:'',ack:false,upgradeEnabled:state.upgrade.enabled,upgradeAck:false,dirty:false};
}

export function mergeRoutingForm(current:RoutingForm,previousPolicyRevision:number|null,next:RoutingState,revoke=false):{form:RoutingForm;policyChanged:boolean;needsRecheck:boolean}{
 const policyChanged=previousPolicyRevision!==null&&previousPolicyRevision!==next.policy_revision;
 const invalidate=policyChanged||revoke;
 if(current.dirty)return {form:{...current,ack:invalidate?false:current.ack,upgradeAck:invalidate?false:current.upgradeAck},policyChanged,needsRecheck:invalidate};
 return {form:freshRoutingForm(next),policyChanged,needsRecheck:false};
}
