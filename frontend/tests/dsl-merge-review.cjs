const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {
 fileReadStillCurrent,
 previewBelongsToContext,
 previewMatchesChoices,
 sameMergeContext,
 savedDraftMatchesContext,
}=require('../src/dslMergeReview.ts');

let passed=0;
function check(fn){fn();passed++}
function deepFreeze(value){
 if(value&&typeof value==='object'&&!Object.isFrozen(value)){
  Object.freeze(value);
  for(const key of Object.keys(value))deepFreeze(value[key]);
 }
 return value;
}
const context=(patch={})=>({taskId:'task-1',revision:7,referenceId:'ref-A',...patch});
const preview=(patch={})=>({
 revision:7,reference_id:'ref-A',document_token:'doc-A',merge_token:'merge-A',
 conflicts:[{path:'/workflow/app/name',choice:'current'}],
 ...patch,
});

check(()=>{
 assert.equal(sameMergeContext(context(),context()),true);
 for(const variant of [context({taskId:'task-2'}),context({revision:8}),context({referenceId:'ref-B'}),context({referenceId:null})]){
  assert.equal(sameMergeContext(context(),variant),false);
 }
});

check(()=>{
 assert.equal(previewBelongsToContext(preview(),context(),context()),true);
 const copy=deepFreeze(JSON.parse(JSON.stringify(preview())));
 assert.equal(previewBelongsToContext(copy,context(),context()),true);
 assert.equal(previewBelongsToContext(preview({revision:8}),context(),context()),false);
 assert.equal(previewBelongsToContext(preview({reference_id:'ref-B'}),context(),context()),false);
 assert.equal(previewBelongsToContext(preview({document_token:''}),context(),context()),false);
 assert.equal(previewBelongsToContext(preview({merge_token:''}),context(),context()),false);
 assert.equal(previewBelongsToContext(preview({conflicts:{}}),context(),context()),false);
 assert.equal(previewBelongsToContext(null,context(),context()),false);
 assert.equal(previewBelongsToContext(preview(),context(),context({revision:8})),false);
 assert.equal(previewBelongsToContext(preview(),context(),context({taskId:'task-2'})),false);
 assert.equal(previewBelongsToContext(preview(),context(),context({referenceId:'ref-B'})),false);
});

check(()=>{
 assert.equal(previewMatchesChoices(preview(),{'/workflow/app/name':'current'}),true);
 assert.equal(previewMatchesChoices(preview({conflicts:[]}),{}),true);
 assert.equal(previewMatchesChoices(preview(),{}),false);
 assert.equal(previewMatchesChoices(preview({conflicts:[{path:'/a',reason:'未选'}]}),{'/a':'current'}),false);
 assert.equal(previewMatchesChoices(preview(),{'/workflow/app/name':'generated'}),false);
 assert.equal(previewMatchesChoices(preview(),{'/other':'current'}),false);
 assert.equal(previewMatchesChoices(preview({conflicts:[{path:'/a',choice:'current'},{path:'/b',reason:'未选'}]}),{'/a':'current'}),true);
 assert.equal(previewMatchesChoices(preview({conflicts:[{path:'/a',choice:'current'},{path:'/b',choice:'generated'}]}),{'/a':'current'}),false);
 assert.equal(previewMatchesChoices(null,{}),false);
});

check(()=>{
 const state={record:{revision:7,reference_id:'ref-A',document_token:'doc-A',choices:{}},stale:false,draft_revision:1};
 assert.equal(savedDraftMatchesContext(state,context()),true);
 assert.equal(savedDraftMatchesContext({...state,record:{...state.record,revision:8}},context()),false);
 assert.equal(savedDraftMatchesContext({...state,record:{...state.record,reference_id:'ref-B'}},context()),false);
 assert.equal(savedDraftMatchesContext({...state,record:{...state.record,document_token:''}},context()),false);
 assert.equal(savedDraftMatchesContext({record:null},context()),false);
 assert.equal(savedDraftMatchesContext(null,context()),false);
});

check(()=>{
 const start={context:context(),version:3,draftDirty:false};
 assert.equal(fileReadStillCurrent(start,{context:context(),version:3,draftDirty:false}),true);
 assert.equal(fileReadStillCurrent(start,{context:context(),version:4,draftDirty:false}),false);
 assert.equal(fileReadStillCurrent(start,{context:context(),version:3,draftDirty:true}),false);
 assert.equal(fileReadStillCurrent(start,{context:context({revision:8}),version:3,draftDirty:false}),false);
 assert.equal(fileReadStillCurrent(start,{context:context({taskId:'task-2'}),version:3,draftDirty:false}),false);
 assert.equal(fileReadStillCurrent(start,{context:context({referenceId:'ref-B'}),version:3,draftDirty:false}),false);
 assert.equal(fileReadStillCurrent(start,{context:context(),version:3,draftDirty:false}),true);
});

console.log(JSON.stringify({passed,failed:0}));
