const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const page=require('../src/datasetPage.ts');
const {initialDatasetState,applyDatasetPage,switchDatasetSource,failDatasetPage,datasetRequestUrl}=page;
const req=(n,over={})=>({environmentId:'env-1',source:'console',page:n,...over});
const body=(rows,has_more=false,over={})=>({data:rows,has_more,environment_id:'env-1',source:'console',connection_revision:'rev-1',...over});
const row=(id,name)=>({id,name});
let passed=0;
function check(fn){fn();passed++}

check(()=>{
  let state=initialDatasetState('console','env-1');
  state=applyDatasetPage(state,req(1),body([row('a','Alpha')],true));
  assert.deepEqual(state.datasets.map(d=>d.id),['a']);
  assert.equal(state.page,1);assert.equal(state.hasMore,true);assert.equal(state.stale,false);assert.equal(state.revision,'rev-1');
  state=applyDatasetPage(state,req(2),body([row('b','Beta')],false));
  assert.deepEqual(state.datasets.map(d=>d.id),['a','b']);
  assert.equal(state.page,2);assert.equal(state.hasMore,false);
});

check(()=>{
  let state=initialDatasetState('console','env-1');
  state=applyDatasetPage(state,req(1),body([row('a','Alpha')],true));
  const failed=applyDatasetPage(state,req(2),body([row('a','Alpha renamed')],false));
  assert.equal(failed.stale,true);assert.match(failed.error,/重新读取/);
  assert.deepEqual(failed.datasets,state.datasets);assert.equal(failed.page,1);assert.equal(failed.hasMore,true);
  const blocked=applyDatasetPage(failed,req(2),body([row('b','Beta')],false));
  assert.equal(blocked.stale,true);assert.deepEqual(blocked.datasets,state.datasets);
  const restored=applyDatasetPage(failed,req(1),body([row('a','Alpha fresh')],false));
  assert.equal(restored.stale,false);assert.equal(restored.error,'');assert.equal(restored.datasets[0].name,'Alpha fresh');
});

check(()=>{
  let state=initialDatasetState('console','env-1');
  state=applyDatasetPage(state,req(1),body([row('a','Alpha')],false));
  const reloaded=applyDatasetPage(state,req(1),body([row('a','Alpha again')],false));
  assert.equal(reloaded.stale,false);assert.equal(reloaded.datasets.length,1);assert.equal(reloaded.datasets[0].name,'Alpha again');
});

check(()=>{
  let state=initialDatasetState('console','env-1');
  const same=applyDatasetPage(state,req(1),body([row('a','Alpha'),row('a','Alpha')],false));
  assert.equal(same.stale,true);assert.equal(same.error,page.DATASET_ERROR_DUPLICATE);assert.equal(same.datasets.length,0);
  const conflict=applyDatasetPage(state,req(1),body([row('a','Alpha'),row('a','Other')],false));
  assert.equal(conflict.stale,true);assert.equal(conflict.error,page.DATASET_ERROR_DUPLICATE);
  const sameNameDifferentId=applyDatasetPage(state,req(1),body([row('a','同名'),row('b','同名')],false));
  assert.equal(sameNameDifferentId.stale,false);assert.equal(sameNameDifferentId.datasets.length,2);
});

check(()=>{
  let state=initialDatasetState('console','env-1');
  state=applyDatasetPage(state,req(1),body([row('a','Alpha')],true));
  assert.equal(applyDatasetPage(state,req(2),body([row('b','B')],false,{environment_id:'env-2'})).stale,true);
  assert.equal(applyDatasetPage(state,req(2),body([row('b','B')],false,{source:'service'})).stale,true);
  assert.equal(applyDatasetPage(state,req(2),body([row('b','B')],false,{environment_id:undefined})).stale,true);
  assert.equal(applyDatasetPage(initialDatasetState('console','env-1'),req(1),body([row('a','A')],false,{environment_id:'env-2'})).error,page.DATASET_ERROR_ORIGIN);
});

check(()=>{
  let state=initialDatasetState('console','env-1');
  state=applyDatasetPage(state,req(1),body([row('a','A')],true));
  const changed=applyDatasetPage(state,req(2),body([row('b','B')],false,{connection_revision:'rev-2'}));
  assert.equal(changed.stale,true);assert.equal(changed.error,page.DATASET_ERROR_REVISION);assert.deepEqual(changed.datasets,state.datasets);
  const equal=applyDatasetPage(state,req(2),body([row('b','B')],false,{connection_revision:'rev-1'}));
  assert.equal(equal.stale,false);assert.equal(equal.datasets.length,2);
  for(const missing of [undefined,null]){
    const dropped=applyDatasetPage(state,req(2),body([row('b','B')],false,{connection_revision:missing}));
    assert.equal(dropped.stale,true);assert.deepEqual(dropped.datasets,state.datasets);
  }
  for(const other of ['rev-1 ', ' rev-1', 'r']){
    const normalized=applyDatasetPage(state,req(2),body([row('b','B')],false,{connection_revision:other}));
    assert.equal(normalized.stale,true);assert.deepEqual(normalized.datasets,state.datasets);
  }
  let noRevision=initialDatasetState('console','env-1');
  noRevision=applyDatasetPage(noRevision,req(1),body([row('a','A')],true,{connection_revision:null}));
  assert.equal(noRevision.revision,null);
  for(const unset of [undefined,null]){
    const stillCompatible=applyDatasetPage(noRevision,req(2),body([row('b','B')],false,{connection_revision:unset}));
    assert.equal(stillCompatible.stale,false);assert.equal(stillCompatible.datasets.length,2);
  }
  let missingThenPresent=initialDatasetState('console','env-1');
  missingThenPresent=applyDatasetPage(missingThenPresent,req(1),body([row('a','A')],true,{connection_revision:undefined}));
  const appeared=applyDatasetPage(missingThenPresent,req(2),body([row('b','B')],false,{connection_revision:'r'}));
  assert.equal(appeared.stale,true);assert.deepEqual(appeared.datasets,missingThenPresent.datasets);
});

check(()=>{
  for(const bad of [1,1]){
    const state=initialDatasetState('console','env-1');
    const first=applyDatasetPage(state,req(1),body([row('a','A')],true,{connection_revision:bad}));
    assert.equal(first.stale,true);assert.equal(first.error,page.DATASET_ERROR_REVISION_FORMAT);assert.equal(first.datasets.length,0);
    const locked=applyDatasetPage(initialDatasetState('console','env-1'),req(1),body([row('a','A')],true,{connection_revision:'r'}));
    const second=applyDatasetPage(locked,req(2),body([row('b','B')],false,{connection_revision:bad}));
    assert.equal(second.stale,true);assert.equal(second.error,page.DATASET_ERROR_REVISION_FORMAT);assert.deepEqual(second.datasets,locked.datasets);
  }
  for(const bad of [' ','  ', '', 1, true, {}, [], 'x'.repeat(201)]){
    const state=initialDatasetState('console','env-1');
    const first=applyDatasetPage(state,req(1),body([row('a','A')],true,{connection_revision:bad}));
    assert.equal(first.stale,true);assert.ok(first.error);assert.equal(first.datasets.length,0);
    const locked=applyDatasetPage(initialDatasetState('console','env-1'),req(1),body([row('a','A')],true,{connection_revision:'r'}));
    const second=applyDatasetPage(locked,req(2),body([row('b','B')],false,{connection_revision:bad}));
    assert.equal(second.stale,true);assert.deepEqual(second.datasets,locked.datasets);
  }
  for(const bad of [' ','  ']){
    const locked=applyDatasetPage(initialDatasetState('console','env-1'),req(1),body([row('a','A')],true,{connection_revision:bad}));
    assert.equal(locked.stale,true);assert.equal(locked.datasets.length,0);
  }
  const boundary='x'.repeat(200);
  const ok=applyDatasetPage(initialDatasetState('console','env-1'),req(1),body([row('a','A')],false,{connection_revision:boundary}));
  assert.equal(ok.stale,false);assert.equal(ok.revision,boundary);
});

check(()=>{
  let state=initialDatasetState('console','env-1');
  state=applyDatasetPage(state,req(1),body([row('a','A')],true));
  const emptyMore=applyDatasetPage(state,req(2),body([],true));
  assert.equal(emptyMore.stale,true);assert.equal(emptyMore.error,page.DATASET_ERROR_EMPTY_MORE);assert.deepEqual(emptyMore.datasets,state.datasets);
  const badFormat=applyDatasetPage(state,req(2),{data:[{}],has_more:false,environment_id:'env-1',source:'console'});
  assert.equal(badFormat.stale,true);
  const httpFail=failDatasetPage(state,'HTTP 409');
  assert.equal(httpFail.stale,true);assert.deepEqual(httpFail.datasets,state.datasets);
});

check(()=>{
  let state=initialDatasetState('console','env-1');
  state=applyDatasetPage(state,req(1),body([row('a','A')],true));
  state=failDatasetPage(state,'错误');
  const switched=switchDatasetSource(state,'service');
  assert.deepEqual(switched.datasets,[]);assert.equal(switched.page,0);assert.equal(switched.hasMore,false);assert.equal(switched.error,'');assert.equal(switched.stale,false);assert.equal(switched.source,'service');
  assert.equal(datasetRequestUrl('/api',{environmentId:'env-1',source:'console',page:2}),'/api/environments/env-1/datasets?page=2&limit=100&source=console');
});

console.log(JSON.stringify({passed,failed:0}));
