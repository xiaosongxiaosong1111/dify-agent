// Task 422: isolated browser delivery for the existing r15 task.
// Local read-only mirror only: static dist on a random 127.0.0.1 port; every API
// request is GET, same-origin, exact-whitelisted, and proxied once to 127.0.0.1:8765.
// The report and delivery-bundle endpoints are one-shot and armed immediately before
// the corresponding normal button click. No CUA API, no user browser, no retries.
const {chromium}=require(process.argv[2]);
const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const crypto=require('node:crypto');

const dist=path.resolve(process.argv[3]||'');
const output=path.resolve(process.argv[4]||'');
const PROJECT_ROOT=path.resolve(__dirname,'..');
const WORK_ROOT=path.join(PROJECT_ROOT,'work');
const FRONTEND_DIST=path.join(PROJECT_ROOT,'frontend','dist');
const UPSTREAM='http://127.0.0.1:8765';
const BUILD_ID='0.418.0-4b130437bb962231a6fe';
const TASK_ID='1154f0c0-5e01-4492-b5c7-97bfbbbc2a61';
const REV=15;
const NAME='Sierra售后自主验收337';
const APP_ID='e44031f6-99bb-46c8-8cf7-32f52fb4187f';
const APP_TYPE='advanced-chat';
const GLOBAL_PATHS=new Set(['/api/meta','/api/settings','/api/providers','/api/environments','/api/task-summaries','/api/runtime']);
const TARGET_SUFFIXES=new Set(['acceptance','planning','interviews','execution-limits','assistant-routing','planning-tool-policy','budget','reference-dsl','intake','configuration-proposal','case-proposal','conflicts','coverage','dsl-merge/draft','failure-watch','resource-progress','execution-costs','run-input-schema','test-cases/editor','test-cases/draft']);
const PREFLIGHT='execution-limits/preflight';
const REPORT_SAFE='report-r15.md';
const ZIP_SAFE='delivery-r15.zip';

let currentAssertion='setup';
let outputReady=false;
let server=null,browser=null,context=null,page=null;
let fatal=null;
let apiGets=0,mutating=0,foreign=0,forbidden=0,unknown=0,non200=0;
let taskDetailReads=0,preflightRequests=0,reportRequests=0,zipRequests=0,downloadEvents=0;
let summaryFiltered=false,runtimeBuild=null;
const pageErrors=[],consoleErrors=[];
const apiPathCounts=Object.create(null);
const armed={report:false,zip:false};
const downloads={};

function sha256(value){return crypto.createHash('sha256').update(value).digest('hex');}
function countPath(pathname){apiPathCounts[pathname]=(apiPathCounts[pathname]||0)+1;}
function markFatal(code){if(!fatal)fatal=code;}
function abortRoute(route){
  try{return route.abort('blockedbyclient').catch(()=>{});}
  catch{return Promise.resolve();}
}
function check(name,condition){currentAssertion=name;if(!condition)throw Object.assign(new Error(name),{code:name});}
function assertNoFatal(name){currentAssertion=name;if(fatal)throw Object.assign(new Error(name),{code:fatal});}

function counts(){
  return {api_gets:apiGets,api_path_counts:{...apiPathCounts},task_detail_reads:taskDetailReads,
    preflight_requests:preflightRequests,report_requests:reportRequests,zip_requests:zipRequests,
    mutating_requests:mutating,foreign_requests:foreign,forbidden_requests:forbidden,
    unknown_requests:unknown,non_200_upstream:non200,download_events:downloadEvents,
    pageerrors:pageErrors.length,console_errors:consoleErrors.length};
}
function writeProof(value){
  try{fs.mkdirSync(output,{recursive:true});fs.writeFileSync(path.join(output,'proof.json'),JSON.stringify(value,null,2));}catch{}
}

function canonicalPath(value){
  try{return fs.realpathSync.native?fs.realpathSync.native(value):fs.realpathSync(value);}
  catch{return path.resolve(value);}
}
function normalizedPath(value){
  const resolved=canonicalPath(value).replace(/[\\/]+/g,path.sep);
  return process.platform==='win32'?resolved.toLowerCase():resolved;
}
function samePath(a,b){return normalizedPath(a)===normalizedPath(b);}
function insideOrEqual(child,parent){
  const left=normalizedPath(child),right=normalizedPath(parent);
  return left===right||left.startsWith(right+path.sep);
}
function strictlyInside(child,parent){
  const left=normalizedPath(child),right=normalizedPath(parent);
  return left!==right&&left.startsWith(right+path.sep);
}

function validateArgs(){
  const rawDist=process.argv[3],rawOutput=process.argv[4];
  check('argv_dist_raw_present',typeof rawDist==='string'&&rawDist.trim().length>0);
  check('argv_output_raw_present',typeof rawOutput==='string'&&rawOutput.trim().length>0);
  check('argv_dist_raw_absolute',path.isAbsolute(rawDist));
  check('argv_output_raw_absolute',path.isAbsolute(rawOutput));
  check('argv_dist_exists',fs.existsSync(dist)&&fs.statSync(dist).isDirectory());
  check('argv_output_exists',fs.existsSync(output));
  check('argv_output_dir',fs.existsSync(output)&&fs.statSync(output).isDirectory());
  check('argv_output_empty',fs.readdirSync(output).length===0);
  check('dist_allowed',samePath(dist,FRONTEND_DIST)||strictlyInside(dist,WORK_ROOT));
  check('argv_dist_index',fs.existsSync(path.join(dist,'index.html')));
  check('output_under_work',strictlyInside(output,WORK_ROOT));
  check('output_not_work_root',!samePath(output,WORK_ROOT));
  check('output_not_dist',!insideOrEqual(output,dist));
  check('safe_report_name',REPORT_SAFE==='report-r15.md'&&!REPORT_SAFE.includes('/')&&!REPORT_SAFE.includes('\\'));
  check('safe_zip_name',ZIP_SAFE==='delivery-r15.zip'&&!ZIP_SAFE.includes('/')&&!ZIP_SAFE.includes('\\'));
  check('safe_report_path',samePath(path.dirname(path.join(output,REPORT_SAFE)),output));
  check('safe_zip_path',samePath(path.dirname(path.join(output,ZIP_SAFE)),output));
  outputReady=true;
}

function startStaticServer(){
  return new Promise((resolve,reject)=>{
    const distReal=fs.realpathSync(dist),distLower=distReal.toLowerCase();
    const mime={'.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.html':'text/html','.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.woff2':'font/woff2','.json':'application/json','.txt':'text/plain'};
    const s=http.createServer((req,res)=>{
      const url=new URL(req.url,'http://local');
      if(url.pathname==='/favicon.ico'){res.writeHead(204);return res.end();}
      if(req.method!=='GET'){res.writeHead(405);return res.end();}
      let rel;
      try{rel=decodeURIComponent(url.pathname==='/'?'index.html':url.pathname).replace(/^\/+/,'');}catch{res.writeHead(400);return res.end();}
      const file=path.resolve(dist,rel);
      if(!file.startsWith(dist+path.sep)){res.writeHead(404);return res.end();}
      let real;
      try{
        if(!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);return res.end();}
        real=fs.realpathSync(file);
      }catch{res.writeHead(404);return res.end();}
      const realLower=real.toLowerCase();
      if(!(realLower===distLower||realLower.startsWith(distLower+path.sep))){res.writeHead(404);return res.end();}
      res.setHeader('Content-Type',mime[path.extname(file).toLowerCase()]||'application/octet-stream');
      const stream=fs.createReadStream(file);
      stream.on('error',()=>{try{res.destroy();}catch{}});
      stream.pipe(res);
    });
    s.once('error',reject);
    s.listen(0,'127.0.0.1',()=>resolve(s));
  });
}

function validateDetailQuery(url){
  if(url.search==='')return true;
  const keys=[...url.searchParams.keys()];
  return keys.length===1&&keys[0]==='workspace_view'&&
    url.searchParams.getAll('workspace_view').length===1&&
    url.searchParams.get('workspace_view')==='compact-v2';
}
function validatePreflightQuery(url){
  const keys=[...url.searchParams.keys()];
  if(keys.length!==2||new Set(keys).size!==2||!keys.includes('revision')||!keys.includes('requested_runs'))return false;
  if(url.searchParams.getAll('revision').length!==1||url.searchParams.getAll('requested_runs').length!==1)return false;
  if(url.searchParams.get('revision')!=='15')return false;
  const runs=url.searchParams.get('requested_runs')||'';
  return /^([1-9]|[1-9]\d|100)$/.test(runs);
}
function validateZipQuery(url){
  const keys=[...url.searchParams.keys()];
  return keys.length===1&&keys[0]==='revision'&&
    url.searchParams.getAll('revision').length===1&&
    url.searchParams.get('revision')==='15';
}
function validateNextStepQuery(url){
  const keys=[...url.searchParams.keys()];
  return keys.length===1&&keys[0]==='revision'&&
    url.searchParams.getAll('revision').length===1&&
    url.searchParams.get('revision')==='15';
}
function isForbiddenRest(rest){
  return rest.startsWith('runtime-key')||rest.startsWith('environments')||
    rest==='tools'||rest.startsWith('tools/')||rest==='ds'||rest.startsWith('ds/')||
    rest==='run'||rest.startsWith('run/');
}

async function proxyGet(route,url){
  let response;
  try{
    response=await route.fetch({url:UPSTREAM+url.pathname+url.search,method:'GET',timeout:5000,maxRedirects:0,maxRetries:0});
  }catch{
    markFatal('upstream_fetch');abortRoute(route);return null;
  }
  if(response.status()!==200){non200++;markFatal('upstream_status');abortRoute(route);return null;}
  return response;
}

async function handleApi(route,url){
  const pathname=url.pathname;
  countPath(pathname);
  if(GLOBAL_PATHS.has(pathname)){
    if(url.search!==''){forbidden++;markFatal('global_query');return abortRoute(route);}
    const response=await proxyGet(route,url);if(!response)return;
    if(pathname==='/api/task-summaries'){
      let value;try{value=await response.json();}catch{markFatal('summary_json');return abortRoute(route);}
      if(!value||!Array.isArray(value.items)){markFatal('summary_schema');return abortRoute(route);}
      const matches=value.items.filter(item=>item&&item.id===TASK_ID);
      if(matches.length!==1){markFatal('summary_target_count');return abortRoute(route);}
      summaryFiltered=true;
      return route.fulfill({response,json:{...value,items:matches}});
    }
    if(pathname==='/api/runtime'){
      let value;try{value=await response.json();}catch{markFatal('runtime_json');return abortRoute(route);}
      if(!value||value.build_id!==BUILD_ID){markFatal('runtime_build');return abortRoute(route);}
      runtimeBuild=value.build_id;
      return route.fulfill({response});
    }
    return route.fulfill({response});
  }
  if(pathname.startsWith('/api/tasks/')){
    if(pathname===`/api/tasks/${TASK_ID}`){
      if(!validateDetailQuery(url)){forbidden++;markFatal('detail_query');return abortRoute(route);}
      const response=await proxyGet(route,url);if(!response)return;
      let value;try{value=await response.json();}catch{markFatal('detail_json');return abortRoute(route);}
      taskDetailReads++;
      if(!value||value.id!==TASK_ID||value.revision!==REV||value.app_type!==APP_TYPE||
        value.name!==NAME||value.dify_app_id!==APP_ID){markFatal('task_identity');return abortRoute(route);}
      return route.fulfill({response});
    }
    const prefix=`/api/tasks/${TASK_ID}/`;
    if(!pathname.startsWith(prefix)){forbidden++;markFatal('other_task');return abortRoute(route);}
    const rest=pathname.slice(prefix.length);
    if(rest==='report'){
      if(!armed.report){forbidden++;markFatal('report_unarmed');return abortRoute(route);}
      if(reportRequests>=1){forbidden++;markFatal('report_duplicate');return abortRoute(route);}
      if(url.search!==''){forbidden++;markFatal('report_query');return abortRoute(route);}
      armed.report=false;
      reportRequests++;
      const response=await proxyGet(route,url);if(!response)return;
      const headers=response.headers();
      const contentType=(headers['content-type']||'').split(';')[0].trim();
      const disposition=headers['content-disposition']||'';
      if(contentType!=='text/markdown'||!disposition.includes('report-r15.md')){markFatal('report_identity_headers');return abortRoute(route);}
      return route.fulfill({response});
    }
    if(rest==='delivery-bundle'){
      if(!armed.zip){forbidden++;markFatal('zip_unarmed');return abortRoute(route);}
      if(zipRequests>=1){forbidden++;markFatal('zip_duplicate');return abortRoute(route);}
      if(!validateZipQuery(url)){forbidden++;markFatal('zip_query');return abortRoute(route);}
      armed.zip=false;
      zipRequests++;
      const response=await proxyGet(route,url);if(!response)return;
      const headers=response.headers();
      const contentType=(headers['content-type']||'').split(';')[0].trim();
      const disposition=headers['content-disposition']||'';
      if(contentType!=='application/zip'||headers['x-sierra-revision']!=='15'||
        !disposition.includes('sierra-advanced-chat-r15-delivery.zip')){markFatal('zip_identity_headers');return abortRoute(route);}
      return route.fulfill({response});
    }
    if(isForbiddenRest(rest)){forbidden++;markFatal('forbidden_rest');return abortRoute(route);}
    if(rest==='next-step'){
      if(!validateNextStepQuery(url)){forbidden++;markFatal('next_step_query');return abortRoute(route);}
      const response=await proxyGet(route,url);if(!response)return;
      return route.fulfill({response});
    }
    if(rest===PREFLIGHT){
      if(!validatePreflightQuery(url)){forbidden++;markFatal('preflight_query');return abortRoute(route);}
      const response=await proxyGet(route,url);if(!response)return;
      preflightRequests++;
      return route.fulfill({response});
    }
    if(TARGET_SUFFIXES.has(rest)){
      if(url.search!==''){forbidden++;markFatal('target_query');return abortRoute(route);}
      const response=await proxyGet(route,url);if(!response)return;
      return route.fulfill({response});
    }
    unknown++;markFatal('unknown_target_path');return abortRoute(route);
  }
  if(pathname.startsWith('/api/environments/')||pathname.startsWith('/api/tools')||
    pathname.startsWith('/api/ds')||pathname.startsWith('/api/run')){
    forbidden++;markFatal('forbidden_global_path');return abortRoute(route);
  }
  unknown++;markFatal('unknown_api');return abortRoute(route);
}

async function waitApiQuiet(ms,deadline){
  const started=Date.now();let last=apiGets,lastChange=Date.now();
  while(Date.now()-started<deadline){
    if(apiGets!==last){last=apiGets;lastChange=Date.now();}
    if(Date.now()-lastChange>=ms)return;
    await page.waitForTimeout(100);
  }
  throw Object.assign(new Error('api_not_quiet'),{code:'api_not_quiet'});
}

async function waitButtonEnabled(text){
  await page.waitForFunction(label=>{
    const button=[...document.querySelectorAll('button')].find(item=>item.textContent&&item.textContent.trim()===label);
    return !!button&&!button.disabled;
  },text,{timeout:10000});
}

async function clickDownload(button,armKey,safeName){
  const wait=page.waitForEvent('download',{timeout:10000});
  wait.catch(()=>{});
  armed[armKey]=true;
  try{
    await button.click();
    const download=await wait;
    const consumed=armed[armKey]===false;
    const suggested=download.suggestedFilename();
    const target=path.join(output,safeName);
    check(`safe_path_${armKey}`,path.dirname(target)===output);
    await download.saveAs(target);
    const bytes=fs.readFileSync(target);
    check(`file_${armKey}_exists`,fs.existsSync(target)&&fs.statSync(target).isFile());
    check(`file_${armKey}_bytes`,bytes.length>0);
    let scheme='';
    try{scheme=new URL(download.url()).protocol;}catch{}
    downloads[armKey]={path:target,bytes:bytes.length,sha256:sha256(bytes),
      suggested_filename:suggested,event_source:'playwright_download_event',
      event_url_scheme:scheme,event_source_blob:scheme==='blob:',armed_consumed:consumed};
    check(`armed_consumed_${armKey}`,consumed===true);
    return download;
  }finally{
    armed[armKey]=false;
  }
}

(async()=>{
  try{
    validateArgs();
    server=await startStaticServer();
    const origin='http://127.0.0.1:'+server.address().port;
    browser=await chromium.launch({channel:'msedge',headless:true});
    context=await browser.newContext({acceptDownloads:true,serviceWorkers:'block',viewport:{width:1500,height:1100}});
    page=await context.newPage();
    page.setDefaultTimeout(10000);
    page.setDefaultNavigationTimeout(10000);
    page.on('pageerror',error=>pageErrors.push(String((error&&error.name)||'pageerror')));
    page.on('console',message=>{if(message.type()==='error')consoleErrors.push('console_error');});
    page.on('download',()=>{downloadEvents++;});
    await page.route('**/*',async route=>{
      const request=route.request();
      let url;
      try{url=new URL(request.url());}catch{unknown++;markFatal('bad_url');return abortRoute(route);}
      if(url.protocol==='blob:'||url.protocol==='data:'){try{return await route.continue();}catch{return;}}
      if(url.origin!==origin){foreign++;markFatal('foreign_origin');return abortRoute(route);}
      if(!url.pathname.startsWith('/api/')){
        if(url.pathname==='/tools'||url.pathname.startsWith('/tools/')||url.pathname==='/ds'||url.pathname.startsWith('/ds/')||url.pathname==='/run'||url.pathname.startsWith('/run/')){
          forbidden++;markFatal('forbidden_static_path');return abortRoute(route);
        }
        if(request.method()!=='GET'){mutating++;markFatal('mutating_static');return abortRoute(route);}
        return route.continue();
      }
      if(request.method()!=='GET'){mutating++;markFatal('mutating_api');return abortRoute(route);}
      apiGets++;
      try{return await handleApi(route,url);}
      catch{markFatal('route_handler');return abortRoute(route);}
    });

    currentAssertion='initial_navigation';
    await page.goto(origin,{waitUntil:'domcontentloaded',timeout:10000});
    await page.locator('.task-item').filter({hasText:NAME}).first().waitFor({timeout:10000});
    await page.locator('.task-item').filter({hasText:NAME}).first().click();
    await page.locator('h1').filter({hasText:NAME}).waitFor({timeout:10000});
    await page.locator('.busy').waitFor({state:'detached',timeout:10000}).catch(()=>{});
    currentAssertion='initial_api_quiet';
    await waitApiQuiet(700,10000);

    const h1=await page.locator('h1').innerText();
    const top=await page.locator('.top-actions').innerText();
    const active=await page.locator('.task-item.active').innerText();
    check('page_h1',h1.includes(NAME));
    check('page_revision',top.includes('修订版 v15'));
    check('page_active',active.includes(NAME)&&active.includes('v15'));

    currentAssertion='open_build_page';
    await page.locator('.steps button').filter({hasText:'构建'}).first().click();
    await page.getByRole('button',{name:'下载报告',exact:true}).waitFor({timeout:10000});
    await page.locator('.busy').waitFor({state:'detached',timeout:10000}).catch(()=>{});
    currentAssertion='build_api_quiet';
    await waitApiQuiet(700,10000);

    const buildH1=await page.locator('h1').innerText();
    const buildTop=await page.locator('.top-actions').innerText();
    const buildActive=await page.locator('.task-item.active').innerText();
    check('build_h1',buildH1.includes(NAME));
    check('build_revision',buildTop.includes('修订版 v15'));
    check('build_active',buildActive.includes(NAME)&&buildActive.includes('v15'));

    currentAssertion='wait_download_buttons';
    await waitButtonEnabled('下载报告');
    await waitButtonEnabled('下载当前交付包（ZIP）');

    assertNoFatal('no_fatal_before_click');
    check('detail_read',taskDetailReads>=1);
    check('summary_filtered',summaryFiltered===true);
    check('runtime_build',runtimeBuild===BUILD_ID);
    check('no_mutating_before_click',mutating===0);
    check('no_foreign_before_click',foreign===0);
    check('no_forbidden_before_click',forbidden===0);
    check('no_unknown_before_click',unknown===0);
    check('no_non200_before_click',non200===0);
    check('no_pageerror_before_click',pageErrors.length===0);
    check('no_console_error_before_click',consoleErrors.length===0);
    check('no_download_component_error_before_click',await page.locator('.delivery-bundle-download [role="alert"]').count()===0);

    const reportButton=page.getByRole('button',{name:'下载报告',exact:true});
    const zipButton=page.getByRole('button',{name:'下载当前交付包（ZIP）',exact:true});
    currentAssertion='report_download';
    await clickDownload(reportButton,'report',REPORT_SAFE);
    currentAssertion='zip_download';
    await clickDownload(zipButton,'zip',ZIP_SAFE);

    check('report_request_once',reportRequests===1);
    check('zip_request_once',zipRequests===1);
    check('report_download_saved',downloads.report&&downloads.report.bytes>0);
    check('zip_download_saved',downloads.zip&&downloads.zip.bytes>0);
    check('report_event_blob',downloads.report&&downloads.report.event_source_blob===true);
    check('zip_event_blob',downloads.zip&&downloads.zip.event_source_blob===true);
    check('report_path_in_output',downloads.report&&path.dirname(downloads.report.path)===output);
    check('zip_path_in_output',downloads.zip&&path.dirname(downloads.zip.path)===output);
    check('download_events_two',downloadEvents===2);
    assertNoFatal('no_fatal_after_click');
    check('no_mutating_after_click',mutating===0);
    check('no_foreign_after_click',foreign===0);
    check('no_forbidden_after_click',forbidden===0);
    check('no_unknown_after_click',unknown===0);
    check('no_non200_after_click',non200===0);
    check('no_pageerror_after_click',pageErrors.length===0);
    check('no_console_error_after_click',consoleErrors.length===0);
    check('no_download_component_error_after_click',await page.locator('.delivery-bundle-download [role="alert"]').count()===0);

    const warnings={alert_roles:await page.locator('[role="alert"]').count(),
      alert_error:await page.locator('.alert.error').count(),
      callouts:await page.locator('.callout').count(),alerts:await page.locator('.alert').count()};
    const proof={
      schema_version:1,task:'browser_delivery422',state:'passed',captured_at:new Date().toISOString(),
      isolation:{new_headless_edge:true,user_browser_touched:false,service_workers:'block',
        accept_downloads:true,local_readonly_mirror:true,upstream:UPSTREAM,origin},
      expected:{task_id:TASK_ID,revision:REV,app_type:APP_TYPE,name:NAME,app_id:APP_ID,runtime_build_id:BUILD_ID},
      identity:{task_id_matched:true,revision_matched:true,app_type_matched:true,name_matched:true,app_id_matched:true},
      page_identity:{h1_matched:true,revision_matched:true,active_matched:true},
      mirror:{origin,summary_filtered:summaryFiltered,filtered_to_single_task:true},
      runtime:{build_id:runtimeBuild,matched:runtimeBuild===BUILD_ID},
      counts:counts(),
      downloads,
      warnings,
      checks:{report_request_once:true,zip_request_once:true,report_event_blob:true,zip_event_blob:true,
        report_armed_one_shot:true,zip_armed_one_shot:true},
      flags:{download_event_source:'playwright_download_event',original_420_replayed:false,
        api_direct_download_used:false,zip_extracted:false,response_bodies_printed:false,
        product_model_dify_writes:0,source:'strict_get_whitelist'},
      site:{dist,output}
    };
    writeProof(proof);
    console.log(JSON.stringify({state:'passed',report_bytes:downloads.report.bytes,
      zip_bytes:downloads.zip.bytes,report_requests:reportRequests,zip_requests:zipRequests,api_gets:apiGets}));
  }catch(error){
    if(outputReady){
      writeProof({
        schema_version:1,task:'browser_delivery422',state:'failed',captured_at:new Date().toISOString(),
        error:{type:(error&&error.name)||'Error',code:(error&&error.code)||null,assertion:currentAssertion},
        counts:counts(),downloads,
        runtime:{build_id:runtimeBuild,matched:runtimeBuild===BUILD_ID},
        mirror:{summary_filtered:summaryFiltered,fatal},
        flags:{original_420_replayed:false,user_browser_touched:false,api_direct_download_used:false,
          zip_extracted:false,response_bodies_printed:false}
      });
    }
    console.error(JSON.stringify({state:'failed',assertion:currentAssertion,code:(error&&error.code)||null}));
    process.exitCode=1;
  }finally{
    if(context)await context.close().catch(()=>{});
    if(browser)await browser.close().catch(()=>{});
    if(server){
      if(server.closeAllConnections)server.closeAllConnections();
      await new Promise(resolve=>server.close(()=>resolve())).catch(()=>{});
    }
  }
})().catch(error=>{
  if(outputReady){
    writeProof({schema_version:1,task:'browser_delivery422',state:'failed',
      error:{type:(error&&error.name)||'Error',code:(error&&error.code)||null,assertion:currentAssertion}});
  }
  console.error(JSON.stringify({state:'failed',assertion:currentAssertion,code:(error&&error.code)||null}));
  process.exitCode=1;
});
