const fs=require('node:fs'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {acceptRoutingSnapshot,emptyRoutingForm,freshRoutingForm,mergeRoutingForm,validRoutingState,validRoutingWriteReceipt}=require('../src/assistantRoutingReceipt.ts');
let passed=0;
function check(fn){fn();passed++}
const clone=value=>JSON.parse(JSON.stringify(value));
const light={id:'light-1',name:'Lite',model:'lite-model',base_url:'https://lite.example/v1',protocol:'openai',configuration_revision:2,has_api_key:true,provider_token:'token-light-1',pricing:{input_per_million_usd:0.1,output_per_million_usd:0.2}};
const lightPublic=()=>{const copy=clone(light);delete copy.provider_token;return copy};
const main={id:'main-1',name:'Main',model:'main-model',base_url:'https://main.example/v1',protocol:'openai',configuration_revision:3,has_api_key:true,provider_token:'token-main-1',pricing:{input_per_million_usd:1,output_per_million_usd:2}};
const snapshotValue=(patch={})=>({enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',scope_version:18,...patch});
const historyEntry=(patch={})=>({before:{enabled:false,light_provider_id:null,provider_token:null,scope_version:18},after:snapshotValue(),note:'启用轻量路由',created_at:'2026-12-29T00:00:00Z',task_revision:3,source:'user_confirmed',...patch});
const upgrade=(patch={})=>({enabled:false,scope_version:1,ready:true,blocker:null,main_provider:clone(main),max_model_http_requests:2,max_output_tokens_per_call:6000,round_limits:{max_cost_usd:1,max_minutes:10,max_retries:3},scope_note:'升级范围说明',...patch});
const state=(patch={})=>({id:'task-1',task_revision:3,policy_revision:2,scope_version:18,enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',history:[historyEntry()],upgrade:upgrade(),eligible:[clone(light)],selected_provider:lightPublic(),blocker:null,scope_note:'路由范围说明',required_scope_version:18,supported_operations:['cases'],verification:'user_selected_route_not_quality_verified',...patch});

check(()=>{
 const value=state(),copy=clone(value);
 assert.equal(validRoutingState(value,'task-1',3),true);
 assert.deepEqual(value,copy);
 assert.equal(validRoutingState(state({policy_revision:0,enabled:false,light_provider_id:null,provider_token:null,selected_provider:null,history:[]}),'task-1',3),true);
 assert.equal(validRoutingState(state({enabled:true,blocker:'旧服务失效原因',eligible:[],selected_provider:null}),'task-1',3),true);
 assert.equal(validRoutingState(state({scope_version:17,blocker:'验收建议的数据范围已升级，请重新核对并确认范围。'}),'task-1',3),true);
 assert.equal(validRoutingState(state({provider_token:'old-token',blocker:'所选服务的型号、地址、凭据、用途、单价或能力记录已变化，请重新核对并确认路由。'}),'task-1',3),true);
 assert.equal(validRoutingState(state({upgrade:upgrade({enabled:true,main_provider:{...clone(main),pricing:{input_per_million_usd:0,output_per_million_usd:0.5,cached_input_per_million_usd:0.1}}}),light_provider_id:'light-1'}),'task-1',3),true);
 assert.equal(validRoutingState(value,'task-2',3),false);
 assert.equal(validRoutingState(value,'',3),false);
 assert.equal(validRoutingState(value,'task-1',4),false);
 assert.equal(validRoutingState(null,'task-1',3),false);
 for(const patch of [
  {id:'task-2'},{id:''},{task_revision:4},{task_revision:0},{policy_revision:-1},{policy_revision:'2'},
  {scope_version:0},{required_scope_version:'18'},{enabled:'yes'},{light_provider_id:''},{provider_token:7},
  {history:'none'},{history:[historyEntry({note:''})]},{history:[historyEntry({source:'other'})]},{history:[historyEntry({task_revision:0})]},
  {history:[historyEntry({before:{enabled:'no',light_provider_id:null,provider_token:null}})]},
  {upgrade:upgrade({ready:'yes'})},{upgrade:upgrade({scope_version:0})},{upgrade:upgrade({blocker:42})},
  {upgrade:upgrade({main_provider:{...clone(main),provider_token:''}})},{upgrade:upgrade({max_model_http_requests:0})},
  {upgrade:upgrade({max_output_tokens_per_call:'6000'})},{upgrade:upgrade({round_limits:{max_cost_usd:-1,max_minutes:10,max_retries:3}})},
  {upgrade:upgrade({round_limits:{max_cost_usd:1,max_minutes:10,max_retries:-1}})},{upgrade:upgrade({scope_note:''})},
  {eligible:[{...clone(light),provider_token:undefined}]},{eligible:[clone(light),clone(light)]},
  {eligible:[{...clone(light),pricing:{input_per_million_usd:-1,output_per_million_usd:1}}]},
  {eligible:[{...clone(light),pricing:{input_per_million_usd:1,output_per_million_usd:1,other:1}}]},
  {selected_provider:{id:'other',name:'Other',model:'x'}},{selected_provider:{id:'light-1',name:'Lite',model:'lite-model',has_api_key:'yes'}},
  {enabled:false,light_provider_id:null,provider_token:null,selected_provider:lightPublic()},
  {light_provider_id:null,selected_provider:null},
  {blocker:42},{scope_note:'   '},{supported_operations:[]},{supported_operations:['other']},{supported_operations:['cases',7]},
  {verification:'other'},
 ])assert.equal(validRoutingState(state(patch),'task-1',3),false,JSON.stringify(patch));
 for(const field of ['id','task_revision','policy_revision','scope_version','enabled','light_provider_id','provider_token','history','upgrade','eligible','selected_provider','blocker','scope_note','required_scope_version','supported_operations','verification']){
  const missing=state();delete missing[field];
  assert.equal(validRoutingState(missing,'task-1',3),false,field);
 }
});

check(()=>{
 const older=state({policy_revision:1}),current=state({policy_revision:2}),newer=state({policy_revision:3});
 assert.equal(acceptRoutingSnapshot(newer,'task-1',3,2),true);
 assert.equal(acceptRoutingSnapshot(current,'task-1',3,2),true);
 assert.equal(acceptRoutingSnapshot(older,'task-1',3,2),false);
 assert.equal(acceptRoutingSnapshot(older,'task-1',3,null),true);
 assert.equal(acceptRoutingSnapshot(newer,'task-1',3,3),true);
 assert.equal(acceptRoutingSnapshot(state({id:'task-2',policy_revision:3}),'task-1',3,2),false);
 assert.equal(acceptRoutingSnapshot(state({task_revision:4,policy_revision:3}),'task-1',3,2),false);
 assert.equal(acceptRoutingSnapshot(state({verification:'other',policy_revision:3}),'task-1',3,2),false);
});

const enableExpectation={taskId:'task-1',taskRevision:3,previousPolicyRevision:1,previousEnabled:false,previousLightProviderId:null,previousProviderToken:null,previousScopeVersion:18,scopeVersion:18,enabled:true,lightProviderId:'light-1',providerToken:'token-light-1',selectedProvider:clone(light),upgradeEnabled:false,upgradeMainProviderId:null,upgradeMainProviderToken:null,upgradeScopeVersion:null,upgradeMainProvider:null,previousHistoryLength:0,note:' 启用轻量路由 '};
const enableReceipt=(patch={})=>state({
 policy_revision:2,enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',selected_provider:lightPublic(),
 history:[{before:{enabled:false,light_provider_id:null,provider_token:null,scope_version:18},after:snapshotValue(),note:'启用轻量路由',created_at:'2026-12-29T00:00:01Z',task_revision:3,source:'user_confirmed'}],
 ...patch
});

check(()=>{
 assert.equal(validRoutingWriteReceipt(enableReceipt(),enableExpectation),true);
 for(const patch of [
  {id:'task-2'},{task_revision:4},{policy_revision:1},{policy_revision:3},{scope_version:17},{required_scope_version:17},
  {enabled:false,light_provider_id:null,provider_token:null,selected_provider:null},
  {light_provider_id:'light-2'},{provider_token:'token-other'},{selected_provider:null},
  {selected_provider:{...lightPublic(),id:'other'}},
  {selected_provider:{...lightPublic(),model:'changed-model'}},
  {selected_provider:{...lightPublic(),name:'Changed Lite'}},
  {selected_provider:{...lightPublic(),protocol:'anthropic'}},
  {selected_provider:{...lightPublic(),base_url:'https://changed.example/v1'}},
  {selected_provider:{...lightPublic(),configuration_revision:9}},
  {selected_provider:{...lightPublic(),has_api_key:false}},
  {selected_provider:{...lightPublic(),pricing:{input_per_million_usd:0.5,output_per_million_usd:0.2}}},
  {selected_provider:{...lightPublic(),provider_token:'token-other'}},
  {eligible:[{...clone(light),provider_token:'token-other'}]},
  {eligible:[{...clone(light),model:'changed-model'}]},
  {eligible:[{...clone(light),name:'Changed Lite'}]},
  {eligible:[{...clone(light),protocol:'anthropic'}]},
  {eligible:[{...clone(light),base_url:'https://changed.example/v1'}]},
  {eligible:[{...clone(light),configuration_revision:9}]},
  {eligible:[{...clone(light),has_api_key:false}]},
  {eligible:[{...clone(light),pricing:{input_per_million_usd:0.5,output_per_million_usd:0.2}}]},
  {eligible:[{...clone(light),id:'light-2'}]},
  {blocker:'所选轻量服务缺失、角色改变或无密钥；不会换到主模型，请明确修改路由。'},
  {upgrade:upgrade({enabled:true})},
  {history:[]},
  {history:[historyEntry({note:'不同原因'})]},
  {history:[historyEntry({note:'启用轻量路由 ',created_at:'2026-12-29T00:00:01Z',task_revision:3})]},
  {history:[{...historyEntry(),task_revision:4}]},
  {history:[{...historyEntry(),source:'other'}]},
  {history:[{...historyEntry(),created_at:''}]},
  {history:[{before:{enabled:true,light_provider_id:null,provider_token:null,scope_version:18},after:snapshotValue(),note:'启用轻量路由',created_at:'x',task_revision:3,source:'user_confirmed'}]},
  {history:[{before:{enabled:false,light_provider_id:null,provider_token:null,scope_version:18},after:snapshotValue({provider_token:'other'}),note:'启用轻量路由',created_at:'x',task_revision:3,source:'user_confirmed'}]},
 ])assert.equal(validRoutingWriteReceipt(enableReceipt(patch),enableExpectation),false,JSON.stringify(patch));
 assert.equal(validRoutingWriteReceipt(enableReceipt(),{...enableExpectation,note:'   '}),false);
 assert.equal(validRoutingWriteReceipt(enableReceipt(),{...enableExpectation,previousHistoryLength:-1}),false);
 assert.equal(validRoutingWriteReceipt(enableReceipt(),{...enableExpectation,lightProviderId:null}),false);
 assert.equal(validRoutingWriteReceipt(enableReceipt(),{...enableExpectation,taskId:'task-2'}),false);
 assert.equal(validRoutingWriteReceipt(enableReceipt(),{...enableExpectation,selectedProvider:{...clone(light),model:'changed-model'}}),false);
 assert.equal(validRoutingWriteReceipt(enableReceipt({selected_provider:{...lightPublic(),provider_token:'token-light-1'}}),enableExpectation),true);
 assert.equal(validRoutingWriteReceipt(enableReceipt({upgrade:upgrade({enabled:false,ready:false,blocker:'主模型缺失，升级不可用',main_provider:null})}),enableExpectation),true);
});

const closeExpectation={taskId:'task-1',taskRevision:3,previousPolicyRevision:2,previousEnabled:true,previousLightProviderId:'light-1',previousProviderToken:'token-light-1',previousScopeVersion:18,scopeVersion:18,enabled:false,lightProviderId:null,providerToken:null,selectedProvider:null,upgradeEnabled:false,upgradeMainProviderId:null,upgradeMainProviderToken:null,upgradeScopeVersion:null,upgradeMainProvider:null,previousHistoryLength:1,note:'关闭路由'};
const closeReceipt=(patch={})=>state({
 policy_revision:3,enabled:false,light_provider_id:null,provider_token:null,selected_provider:null,upgrade:upgrade({enabled:false}),
 history:[historyEntry(),{before:{enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',scope_version:18},after:{enabled:false,light_provider_id:null,provider_token:null,scope_version:18,upgrade:{enabled:false,main_provider_id:null,main_provider_token:null}},note:'关闭路由',created_at:'2026-12-29T00:00:02Z',task_revision:3,source:'user_confirmed'}],
 ...patch
});

check(()=>{
 assert.equal(validRoutingWriteReceipt(closeReceipt(),closeExpectation),true);
 const withUpgrade=(afterUpgrade)=>({history:[historyEntry(),{before:{enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',scope_version:18},after:{enabled:false,light_provider_id:null,provider_token:null,scope_version:18,upgrade:afterUpgrade},note:'关闭路由',created_at:'x',task_revision:3,source:'user_confirmed'}]});
 assert.equal(validRoutingWriteReceipt(closeReceipt({history:closeReceipt().history.slice(0,1)}),closeExpectation),false);
 assert.equal(validRoutingWriteReceipt(closeReceipt({enabled:true}),closeExpectation),false);
 assert.equal(validRoutingWriteReceipt(closeReceipt({light_provider_id:'light-1',provider_token:'token-light-1'}),closeExpectation),false);
 assert.equal(validRoutingWriteReceipt(closeReceipt({selected_provider:lightPublic()}),closeExpectation),false);
 assert.equal(validRoutingWriteReceipt(closeReceipt({history:withUpgrade({enabled:true,main_provider_id:'main-1',main_provider_token:'token-main-1'})}),closeExpectation),false);
 assert.equal(validRoutingWriteReceipt(closeReceipt({history:withUpgrade({enabled:false,main_provider_id:'main-1',main_provider_token:null})}),closeExpectation),false);
 assert.equal(validRoutingWriteReceipt(closeReceipt({history:[historyEntry(),{...closeReceipt().history[1],note:'不同'}]}),closeExpectation),false);
 const staleExpectation={...closeExpectation,previousProviderToken:'old-token'};
 const staleReceipt=closeReceipt({blocker:null,history:[historyEntry(),{before:{enabled:true,light_provider_id:'light-1',provider_token:'old-token',scope_version:18},after:{enabled:false,light_provider_id:null,provider_token:null,scope_version:18,upgrade:{enabled:false,main_provider_id:null,main_provider_token:null}},note:'关闭路由',created_at:'2026-12-29T00:00:02Z',task_revision:3,source:'user_confirmed'}]});
 assert.equal(validRoutingWriteReceipt(staleReceipt,staleExpectation),true);
});

const upgradeExpectation={taskId:'task-1',taskRevision:3,previousPolicyRevision:2,previousEnabled:true,previousLightProviderId:'light-1',previousProviderToken:'token-light-1',previousScopeVersion:18,scopeVersion:18,enabled:true,lightProviderId:'light-1',providerToken:'token-light-1',selectedProvider:clone(light),upgradeEnabled:true,upgradeMainProviderId:'main-1',upgradeMainProviderToken:'token-main-1',upgradeScopeVersion:1,upgradeMainProvider:clone(main),previousHistoryLength:1,note:'启用单次升级'};
const upgradeReceipt=(patch={})=>state({
 policy_revision:3,enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',selected_provider:lightPublic(),upgrade:upgrade({enabled:true}),
 history:[historyEntry(),{before:{enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',scope_version:18},after:{enabled:true,light_provider_id:'light-1',provider_token:'token-light-1',scope_version:18,upgrade:{enabled:true,scope_version:1,main_provider_id:'main-1',main_provider_token:'token-main-1'}},note:'启用单次升级',created_at:'2026-12-29T00:00:03Z',task_revision:3,source:'user_confirmed'}],
 ...patch
});

check(()=>{
 assert.equal(validRoutingWriteReceipt(upgradeReceipt(),upgradeExpectation),true);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:false})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,scope_version:2})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),id:'main-2'}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),provider_token:'token-other'}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),model:'changed-main'}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),name:'Changed Main'}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),protocol:'anthropic'}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),base_url:'https://changed.example/v1'}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),configuration_revision:9}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),has_api_key:false}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,main_provider:{...clone(main),pricing:{input_per_million_usd:3,output_per_million_usd:2}}})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,ready:false})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({upgrade:upgrade({enabled:true,blocker:'升级主模型不可用'})}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt(),{...upgradeExpectation,upgradeMainProvider:{...clone(main),model:'changed-main'}}),false);
 const last=upgradeReceipt().history[1];
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({history:[historyEntry(),{...last,after:{...last.after,upgrade:undefined}}]}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt({history:[historyEntry(),{...last,after:{...last.after,upgrade:{enabled:true,scope_version:1,main_provider_id:'other',main_provider_token:'token-main-1'}}}]}),upgradeExpectation),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt(),{...upgradeExpectation,enabled:false}),false);
 assert.equal(validRoutingWriteReceipt(upgradeReceipt(),{...upgradeExpectation,upgradeMainProviderId:null}),false);
});

check(()=>{
 const base=state({upgrade:upgrade({enabled:true})});
 const fresh=freshRoutingForm(base),copy=clone(base);
 assert.deepEqual(fresh,{enabled:true,selected:'light-1',note:'',ack:false,upgradeEnabled:true,upgradeAck:false,dirty:false});
 assert.deepEqual(base,copy);
 assert.deepEqual(emptyRoutingForm,{enabled:false,selected:'',note:'',ack:false,upgradeEnabled:false,upgradeAck:false,dirty:false});
 const draft={enabled:true,selected:'light-1',note:'稍后输入原因',ack:true,upgradeEnabled:true,upgradeAck:true,dirty:true};
 const draftCopy=clone(draft),next=state({policy_revision:3});
 const clean={enabled:false,selected:'',note:'',ack:false,upgradeEnabled:false,upgradeAck:false,dirty:false};
 const resetClean=mergeRoutingForm(clean,2,next,false);
 assert.deepEqual(resetClean,{form:{enabled:true,selected:'light-1',note:'',ack:false,upgradeEnabled:false,upgradeAck:false,dirty:false},policyChanged:true,needsRecheck:false});
 const initial=mergeRoutingForm(clean,null,next,true);
 assert.deepEqual(initial.form,freshRoutingForm(next));
 assert.equal(initial.needsRecheck,false);
 const revoked=mergeRoutingForm(draft,2,state({policy_revision:2}),true);
 assert.deepEqual(draft,draftCopy);
 assert.deepEqual(revoked.form,{...draft,ack:false,upgradeAck:false});
 assert.equal(revoked.policyChanged,false);
 assert.equal(revoked.needsRecheck,true);
 const kept=mergeRoutingForm(draft,2,state({policy_revision:2}),false);
 assert.deepEqual(kept.form,draft);
 assert.equal(kept.needsRecheck,false);
 const policyChanged=mergeRoutingForm(draft,2,next,false);
 assert.deepEqual(policyChanged.form,{...draft,ack:false,upgradeAck:false});
 assert.equal(policyChanged.policyChanged,true);
 assert.equal(policyChanged.needsRecheck,true);
 assert.deepEqual(next,clone(next));
});
console.log(JSON.stringify({passed,failed:0}));
