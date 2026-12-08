// 421 single synthetic-delay observation: rapid sidebar switch A->B then the 运行 tab.
// All API responses are synthetic and served from this process; no route.fetch, no backend,
// no Dify, no model, no production store. argv2=absolute Playwright module,
// argv3=independent dist, argv4=new/empty output directory under the repo work/ directory.
const {chromium}=require(process.argv[2]),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto');
const project=path.resolve(__dirname,'..'),dist=path.resolve(process.argv[3]),output=path.resolve(process.argv[4]);
assert(dist===path.join(project,'frontend','dist')||dist.startsWith(path.join(project,'work')+path.sep),'dist must be frontend/dist or under work/');
assert(output.startsWith(path.join(project,'work')+path.sep),'output must be under work/');
if(fs.existsSync(output))assert.equal(fs.readdirSync(output).length,0,'output directory must be new or empty');

const A_ID='11111111-1111-4111-8111-111111111111',B_ID='22222222-2222-4222-8222-222222222222';
const A_NAME='合成任务A',B_NAME='合成任务B';
const HEX='a'.repeat(64),EMPTY='[]',EMPTY_SHA=crypto.createHash('sha256').update(EMPTY).digest('hex');
const REQ_KEYS=['goal','audience','input','output','rules','knowledge','exceptions','tests'];
const req=()=>Object.fromEntries(REQ_KEYS.map(k=>[k,'']));
const mkTask=(id,name,revision)=>({id,name,app_type:'workflow',revision,state_sequence:0,status:'draft_ready',
 requirements_confirmed:false,configuration_confirmed:false,environment_id:null,dify_app_id:null,artifact:null,
 workflow_plan:null,agent_plan:null,test_cases:[],plan_stale:false,plan_review_required:true,plan_source:null,
 plan_text:null,dsl_reference:null,dsl_overlay:null,requirements:req(),
 configuration:{assistant_provider_id:null,dify_model_provider:'',dify_model:'',temperature:0.7,max_tokens:1000,
  model_parameters:{},opening_statement:'',suggested_questions:[],conversation_memory:false,memory_turns:5,
  dataset_ids:[],retrieval_top_k:4,mock_dependencies:[],mock_dependency_bindings:[],resource_plan:''},
 messages:[],message_count:0,materials:[],versions:[],runs:[],created_at:'2026-12-08T00:00:00Z',
 message_window:{schema_version:1,task_id:id,revision,state_sequence:0,start:0,end:0,anchor_count:0,total_messages:0,
  source_token:HEX,page_limit:50,verification:'current_saved_message_window_only',task_modified:false,model_called:false,
  external_network_requested:false,note:'公开合成任务窗口，无真实消息。'}});
const A=mkTask(A_ID,A_NAME,4),B=mkTask(B_ID,B_NAME,2),TASKS=new Map([[A.id,A],[B.id,B]]);
const detail=t=>({...t,workspace_view:{schema_version:2,mode:'compact-v2',task_id:t.id,revision:t.revision,state_sequence:0,
  messages_view:'recent',versions_view:'index',materials_view:'stored_text_index',task_modified:false,model_called:false,
  external_network_requested:false,business_verified:false},
 version_summary:{schema_version:1,task_id:t.id,revision:t.revision,state_sequence:0,state:'ready',total_versions:0,
  returned_versions:0,body_omitted:true,unknown_revision_count:0,task_modified:false,model_called:false,
  external_network_requested:false,reason:null,note:'公开合成任务无历史版本。'}});
const summary=t=>({id:t.id,name:t.name,app_type:t.app_type,revision:t.revision,status:t.status,updated_at:'2026-12-08T00:00:00Z'});
const acceptance=t=>({revision:t.revision,cases:[],required:{total:0,passed:0,failed:0,needs_review:0,not_run:0,unknown:0,running:0},
 all_required_passed:false,verification:'synthetic_saved_records_only',blockers:[]});
const preflight=(t,requested)=>{const projected=requested;return {task_id:t.id,revision:t.revision,requested_runs:requested,
 started_runs:0,remaining_start_slots:null,projected_started_runs:projected,minimum_finite_start_cap:projected,count_fits:true,
 limits_allow_requested_runs:true,blockers:[],limits:{can_start:false,blockers:['公开合成任务不可运行。'],
 policy:{max_started_runs:null,policy_revision:0}},review_token:HEX,network_requested:false,task_changed:false,
 limits_changed:false,start_slots_reserved:0,resource_permission_granted:false,note:'仅本机合成预检，未派发运行。'}};
// Returns {unknown:true} for any API not explicitly synthesized.
function answer(pathname,search){
 const url=new URL(pathname+search,'http://127.0.0.1');
 if(pathname==='/api/meta')return {dify_version:'1.17.1',app_types:[
  {value:'workflow',label:'Workflow',supported:true,note:'公开合成类型'},
  {value:'advanced-chat',label:'Chatflow',supported:true,note:'公开合成类型'},
  {value:'agent',label:'Agent',supported:true,note:'公开合成类型'}]};
 if(pathname==='/api/settings')return {max_retries:3,max_minutes:30,max_cost_usd:5};
 if(pathname==='/api/providers')return [];
 if(pathname==='/api/environments')return [];
 if(pathname==='/api/task-summaries')return {schema_version:1,view:'summary',items:[summary(A),summary(B)]};
 if(pathname==='/api/runtime')return {version:'0.421-synthetic',mode:'source_tree'};
 const match=pathname.match(/^\/api\/tasks\/([^/]+)(?:\/(.*))?$/);
 if(!match)return {unknown:true};
 const task=TASKS.get(decodeURIComponent(match[1]));if(!task)return {unknown:true};
 const rest=match[2]||'';
 if(!rest)return detail(task);
 if(rest==='acceptance')return acceptance(task);
 if(rest==='planning')return {runs:[]}; // App.tsx reads runs.at(-1)||null; empty means no saved planning record.
 if(rest==='interviews')return {task_id:task.id,revision:task.revision,active_operation_id:null,operations:[],
  note:'公开合成任务没有访谈记录。'}; // InterviewProgressPanel accepts empty operations with matching task/revision.
 if(rest==='next-step')return {schema_version:1,task_id:task.id,revision:task.revision,app_type:task.app_type,
  snapshot_token:HEX,state:'intake',target_page:null,title:'公开合成任务待补充',reason:'仅用于导航观察，无真实业务内容。',
  checklist:[],verification:'saved_local_navigation_advice_only',task_changed:false,network_requested:false,
  automatic_execution:false,business_verified:false,note:'仅合成占位，不执行任何操作。'};
 if(rest==='execution-limits')return {revision:task.revision,policy:{policy_revision:0,max_started_runs:null,
  max_total_minutes:null,max_reported_cost_usd:null,history:[]},started_runs:0,known_elapsed_seconds:'0',
  unknown_duration_runs:0,known_reported_usd:'0',unavailable_usd_executions:0,cost_summary_truncated:false,blockers:[],
  can_start:false,note:'公开合成占位。'};
 if(rest==='execution-limits/preflight')return preflight(task,Number(url.searchParams.get('requested_runs'))||1);
 if(rest==='assistant-routing')return {required_scope_version:0,policy_revision:0,enabled:false,light_provider_id:null,
  provider_token:null,eligible:[],selected_provider:null,blocker:'公开合成任务未配置模型。',scope_note:'公开合成占位。',
  history:[],upgrade:{enabled:false,scope_version:0,ready:false,blocker:'公开合成任务未配置模型。',main_provider:null,
  max_model_http_requests:0,max_output_tokens_per_call:0,round_limits:{max_cost_usd:0,max_minutes:0,max_retries:0},
  scope_note:'公开合成占位。'}};
 if(rest==='planning-tool-policy')return {enabled:false,policy_revision:0,required_scope_version:0,current_source_token:HEX,
  ready:false,blocker:null,scope_note:'公开合成占位。',history:[],catalogue_token:HEX,catalogue:{},provider:null,
  round_limits:{max_cost_usd:0,max_minutes:0}};
 if(rest==='budget')return {policy_revision:0,limit_usd:null,created_at:null,excluded_history_present:false,
  known_estimated_usd:'0',held_estimated_usd:'0',remaining_estimated_usd:null,unknown_count:0,pending_count:0,
  blocker:null,entries:[],policy_history:[],excluded_dify_run_records:0,scope_note:'公开合成占位。'};
 if(rest==='reference-dsl')return {record:null,revision:task.revision,stale:false};
 if(rest==='intake')return {revision:task.revision,standard:[{id:'goal',label:'业务目标',question:'公开合成任务暂无真实目标。'}],
  state:'intake',required:true,can_confirm:false,context_token:'',stale:false,reviewed:false,gaps:[],questions:[],blockers:[],
  note:'公开合成占位。'};
 if(rest==='configuration-proposal')return {snapshot_current:false,snapshot:null,record:null,stale:false,can_adopt:false,
  diffs:[],history:[],scope_note:'公开合成占位。'};
 if(rest==='case-proposal')return {contract:null,generation_route:{role:'main',provider:null,blocker:'公开合成任务未配置模型。',
  upgrade:{enabled:false,main_provider:null,max_model_http_requests:0}},record:null,can_adopt:false,stale:false,
  blocker:'公开合成任务未配置模型。',scope_note:'公开合成占位。',history:[]};
 if(rest==='conflicts')return {enabled:false,record:null,revision:task.revision,stale:false,confirmed:false,review_token:'',
  blockers:[],decisions:[],dismissal_candidates:[],dismissals:[]};
 if(rest==='coverage')return {enabled:false,revision:task.revision,confirmed:false,stale:false,review_token:'',review:null,
  blockers:[],available_evidence:{},case_ids:[],warning:''};
 if(rest==='dsl-merge/draft')return {draft_revision:0,stale:false,blocker:null,record:null};
 if(rest==='failure-watch')return {revision:task.revision,paused_groups:[],note:'公开合成占位。',options:[]};
 if(rest==='resource-progress')return {captured_at:'2026-12-08T00:00:00Z',task_id:task.id,revision:task.revision,records:[],
  groups:[],totals:{total:0,ongoing:0,uncertain:0,enabled_observed:0},history_truncated:false,
  unattributable_corrupt_record_present:false,platform_checked:false,business_verified:false,note:'公开合成占位。'};
 if(rest==='execution-costs')return {task_revision:task.revision,record_count:0,execution_count:0,duplicate_record_count:0,
  unknown_cost_count:0,cost_conflict_count:0,known_amounts_by_currency:{},known_total_tokens:0,unknown_token_count:0,
  truncated:false,note:'公开合成占位。',entries:[]};
 if(rest==='run-input-schema')return {app_mode:task.app_type,revision:task.revision,source_sha256:HEX,fields:[],
  verification:'saved_run_input_schema_only',note:'公开合成占位。'};
 if(rest==='test-cases/editor')return {schema_version:1,task_id:task.id,revision:task.revision,app_type:task.app_type,
  source_token:HEX,content_sha256:EMPTY_SHA,cases_text:EMPTY,total_utf8_bytes:2,structured_editing_safe:true,
  verification:'saved_case_json_editor_only',task_changed:false,network_requested:false,business_verified:false,
  note:'公开合成空样例数组。'};
 if(rest==='test-cases/draft')return {schema_version:1,task_id:task.id,revision:task.revision,app_type:task.app_type,
  draft_revision:0,record:null,stale:false,source_current:false,task_changed:false,model_called:false,
  network_requested:false,business_verified:false,note:'公开合成任务没有样例草稿。'};
 return {unknown:true};
}
const withTimeout=(promise,ms,label)=>Promise.race([promise,new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error(label+' timeout')),ms);promise.then(()=>clearTimeout(timer),()=>clearTimeout(timer))})]);
(async()=>{
 let server,browser,page;
 const proof={state:'pending',scenario:'single_synthetic_delay_A_to_B_then_run_tab',assertions:[],counts:{api_gets:0,
  task_detail_reads:{[A_NAME]:0,[B_NAME]:0},gated_b_reads:0,non_get_attempted:0,foreign_requests:0,unrecognized_api:0},
  response_modes:{synthetic_fulfilled:0,route_fetch_calls:0,backend_http_requests:0,dify_http_requests:0,model_http_requests:0},
  checks:{pageerrors:[],console_errors:[],unrecognized_apis:[],visible_error_alerts:0},
  synthetic_only:true,production_store_touched:false};
 const pageErrors=[],consoleErrors=[],unrecognized=[],assertions=[];
 let apiGets=0,aReads=0,bReads=0,gatedBReads=0,nonGet=0,foreign=0,syntheticFulfilled=0,routeFetchCalls=0,currentAssertion='setup';
 const check=(name,condition,actual)=>{currentAssertion=name;assert.ok(condition,name);assertions.push({name,passed:true,actual});};
 try{
  fs.mkdirSync(output,{recursive:true});
  server=http.createServer((req,res)=>{
   const url=new URL(req.url,'http://local');
   if(url.pathname==='/favicon.ico'){res.writeHead(204);return res.end();}
   const file=path.resolve(dist,'.'+(url.pathname==='/'?'/index.html':decodeURIComponent(url.pathname)));
   if(!file.startsWith(dist+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);return res.end();}
   const type=file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':file.endsWith('.html')?'text/html':file.endsWith('.svg')?'image/svg+xml':file.endsWith('.png')?'image/png':file.endsWith('.woff2')?'font/woff2':'application/octet-stream';
   res.setHeader('Content-Type',type);fs.createReadStream(file).pipe(res);
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const origin='http://127.0.0.1:'+server.address().port;
  let enterGate,releaseGate;const gateReached=new Promise(resolve=>{enterGate=resolve;}),gateOpen=new Promise(resolve=>{releaseGate=resolve;});
  let gateHeld=false;
  browser=await chromium.launch({channel:'msedge',headless:true});
  page=await browser.newPage({viewport:{width:1500,height:1100}});
  page.setDefaultTimeout(10000);
  page.setDefaultNavigationTimeout(10000);
  page.on('pageerror',e=>pageErrors.push(e.message));
  page.on('console',m=>{if(m.type()==='error')consoleErrors.push(m.text())});
  await page.route('**/*',async route=>{
   const request=route.request(),url=new URL(request.url());
   if(url.origin!==origin){foreign++;return route.abort();}
   if(!url.pathname.startsWith('/api/'))return route.continue();
   if(request.method()!=='GET'){nonGet++;return route.abort();}
   apiGets++;
   if(url.pathname===`/api/tasks/${B_ID}`){bReads++;if(!gateHeld){gateHeld=true;gatedBReads++;enterGate();await gateOpen;}}
   else if(url.pathname===`/api/tasks/${A_ID}`)aReads++;
   const value=answer(url.pathname,url.search);
   if(!value||value.unknown===true){unrecognized.push(url.pathname);return route.fulfill({status:404,contentType:'application/json',body:JSON.stringify({detail:'UNRECOGNIZED_SYNTHETIC_API'})});}
   syntheticFulfilled++;
   return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
  });
  await page.goto(origin,{waitUntil:'networkidle'});
  await page.locator('h1').filter({hasText:A_NAME}).waitFor();
  await page.waitForFunction(name=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.includes('修改任务名称'));return !!b&&!b.disabled},A_NAME);
  await page.locator('.busy').waitFor({state:'detached'}).catch(()=>{});
  await page.waitForLoadState('networkidle');
  const nameButton=page.getByRole('button',{name:'修改任务名称',exact:true});
  check('phase1_header_is_A',(await page.locator('h1').innerText()).includes(A_NAME),await page.locator('h1').innerText());
  check('phase1_sidebar_active_is_A',(await page.locator('.task-item.active').innerText()).includes(A_NAME),await page.locator('.task-item.active').innerText());
  check('phase1_revision_is_A_v4',(await page.locator('.top-actions').innerText()).includes('修订版 v4'),await page.locator('.top-actions').innerText());
  check('phase1_task_edit_button_available',!(await nameButton.isDisabled()),'修改任务名称 enabled');
  check('phase1_no_non_get',nonGet===0,nonGet);
  check('phase1_no_pageerror',pageErrors.length===0,pageErrors.slice());
  check('phase1_no_console_error',consoleErrors.length===0,consoleErrors.slice());
  check('phase1_no_unrecognized_api',unrecognized.length===0,unrecognized.slice());
  check('phase1_no_visible_error_alert',(await page.locator('.alert.error').count())===0,await page.locator('.alert.error').count());
  check('phase1_no_alert_role',(await page.locator('[role="alert"]').count())===0,await page.locator('[role="alert"]').count());
  const writesBeforeGate=nonGet;
  currentAssertion='phase2_b_detail_gate_entered';
  await page.locator('.task-item').filter({hasText:B_NAME}).click();
  await withTimeout(gateReached,10000,'B detail request did not enter gate');
  check('phase2_b_detail_gate_entered',gatedBReads===1,gatedBReads);
  await page.locator('.steps button').filter({hasText:'运行'}).click();
  const runButton=page.getByRole('button',{name:'运行 Workflow 样例',exact:true});
  await runButton.waitFor();
  check('phase2_run_tab_active',(await page.locator('.steps button.active').innerText()).includes('运行'),await page.locator('.steps button.active').innerText());
  check('phase2_header_still_A',(await page.locator('h1').innerText()).includes(A_NAME),await page.locator('h1').innerText());
  check('phase2_sidebar_active_still_A',(await page.locator('.task-item.active').innerText()).includes(A_NAME),await page.locator('.task-item.active').innerText());
  check('phase2_revision_still_A_v4',(await page.locator('.top-actions').innerText()).includes('修订版 v4'),await page.locator('.top-actions').innerText());
  check('phase2_switch_busy_label_visible',/正在切换任务/.test(await page.locator('.busy').innerText()),await page.locator('.busy').innerText());
  check('phase2_task_edit_button_disabled',await nameButton.isDisabled(),'修改任务名称 disabled');
  check('phase2_run_button_disabled',await runButton.isDisabled(),'运行 Workflow 样例 disabled');
  // Playwright isDisabled() checks native form controls only (not FIELDSET); inspect the
  // HTMLFieldSetElement's reflected property and attribute directly while keeping the assertion.
  const fieldsetState=await page.locator('fieldset.task-controls').evaluate(el=>({tagName:el.tagName,disabled:el.disabled,hasDisabledAttribute:el.hasAttribute('disabled')}));
  check('phase2_task_controls_fieldset_disabled',fieldsetState.tagName==='FIELDSET'&&fieldsetState.disabled===true&&fieldsetState.hasDisabledAttribute===true,fieldsetState);
  await runButton.evaluate(el=>el.click());
  await page.waitForTimeout(250);
  check('phase2_programmatic_run_click_no_write',nonGet===writesBeforeGate,nonGet);
  await page.screenshot({path:path.join(output,'during-gate.png')});
  currentAssertion='phase2_switch_completion';
  releaseGate();
  await page.locator('h1').filter({hasText:B_NAME}).waitFor({timeout:10000});
  await page.locator('.busy').waitFor({state:'detached',timeout:10000}).catch(()=>{});
  let lastGets=-1,quietSince=Date.now();const quietDeadline=Date.now()+10000;
  while(Date.now()-quietSince<700&&Date.now()<quietDeadline){if(apiGets!==lastGets){lastGets=apiGets;quietSince=Date.now();}await page.waitForTimeout(100);}
  check('phase2_api_quiescent_after_switch',Date.now()-quietSince>=700,{api_gets:apiGets,quiet_ms:Date.now()-quietSince});
  check('phase2_header_after_release_is_B',(await page.locator('h1').innerText()).includes(B_NAME),await page.locator('h1').innerText());
  check('phase2_sidebar_active_after_release_is_B',(await page.locator('.task-item.active').innerText()).includes(B_NAME),await page.locator('.task-item.active').innerText());
  check('phase2_sidebar_b_revision_v2',(await page.locator('.task-item.active').innerText()).includes('v2'),await page.locator('.task-item.active').innerText());
  check('phase2_header_b_revision_v2',(await page.locator('.top-actions').innerText()).includes('修订版 v2'),await page.locator('.top-actions').innerText());
  check('phase2_demand_page_reactivated',(await page.locator('.steps button.active').innerText()).includes('需求'),await page.locator('.steps button.active').innerText());
  check('phase2_task_edit_button_reenabled',!(await nameButton.isDisabled()),'修改任务名称 enabled');
  check('phase2_switch_busy_cleared',(await page.locator('.busy').count())===0,await page.locator('.busy').count());
  check('final_no_non_get',nonGet===0,nonGet);
  check('final_no_foreign_request',foreign===0,foreign);
  check('final_no_pageerror',pageErrors.length===0,pageErrors.slice());
  check('final_no_console_error',consoleErrors.length===0,consoleErrors.slice());
  check('final_no_unrecognized_api',unrecognized.length===0,unrecognized.slice());
  check('final_no_visible_error_alert',(await page.locator('.alert.error').count())===0,await page.locator('.alert.error').count());
  check('final_no_alert_role',(await page.locator('[role="alert"]').count())===0,await page.locator('[role="alert"]').count());
  check('final_task_detail_reads',aReads>=1&&bReads>=1,{A:aReads,B:bReads});
  check('final_no_route_fetch',routeFetchCalls===0,routeFetchCalls);
  await page.screenshot({path:path.join(output,'after-switch.png')});
  proof.state='passed';
  proof.assertions=assertions;
  proof.counts={api_gets:apiGets,task_detail_reads:{[A_NAME]:aReads,[B_NAME]:bReads},gated_b_reads:gatedBReads,
   non_get_attempted:nonGet,non_get_blocked_before_send:nonGet,foreign_requests:foreign,unrecognized_api:unrecognized.length};
  proof.response_modes={synthetic_fulfilled:syntheticFulfilled,route_fetch_calls:routeFetchCalls,backend_http_requests:0,
   dify_http_requests:0,model_http_requests:0};
  proof.checks={pageerrors:pageErrors.slice(),console_errors:consoleErrors.slice(),unrecognized_apis:unrecognized.slice(),
   visible_error_alerts:await page.locator('.alert.error').count(),
   alert_roles:await page.locator('[role="alert"]').count()};
  fs.writeFileSync(path.join(output,'proof.json'),JSON.stringify(proof,null,2));
  console.log(JSON.stringify({state:'passed',assertions:assertions.length,api_gets:apiGets,task_detail_reads:{A:aReads,B:bReads},non_get:nonGet,foreign,synthetic_fulfilled:syntheticFulfilled}));
 }catch(e){
  proof.state='failed';proof.failed_assertion=currentAssertion;proof.error=e.stack||String(e);proof.assertions=assertions;
  proof.counts={api_gets:apiGets,task_detail_reads:{[A_NAME]:aReads,[B_NAME]:bReads},gated_b_reads:gatedBReads,
   non_get_attempted:nonGet,non_get_blocked_before_send:nonGet,foreign_requests:foreign,unrecognized_api:unrecognized.length};
  proof.response_modes={synthetic_fulfilled:syntheticFulfilled,route_fetch_calls:routeFetchCalls,backend_http_requests:0,
   dify_http_requests:0,model_http_requests:0};
  proof.checks={pageerrors:pageErrors,console_errors:consoleErrors,unrecognized_apis:unrecognized,
   visible_error_alerts:page?await page.locator('.alert.error').count().catch(()=>null):null,
   alert_roles:page?await page.locator('[role="alert"]').count().catch(()=>null):null};
  try{fs.mkdirSync(output,{recursive:true});fs.writeFileSync(path.join(output,'proof.json'),JSON.stringify(proof,null,2));}catch{}
  console.error(e.stack);process.exitCode=1;
 }finally{
  if(page)await page.close().catch(()=>{});
  if(browser)await browser.close().catch(()=>{});
  if(server){server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
 }
})().catch(e=>{console.error(e.stack);process.exitCode=1});
