const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {resetTaskStepAfterSelection}=require('../src/taskStepSelection.ts');
let passed=0;
function check(fn){fn();passed++}
check(()=>assert.equal(resetTaskStepAfterSelection('t1','t1',true),false));
check(()=>assert.equal(resetTaskStepAfterSelection('t1','t2',true),true));
check(()=>assert.equal(resetTaskStepAfterSelection('t1','t2',false),false));
check(()=>assert.equal(resetTaskStepAfterSelection('t1','t1',false),false));
check(()=>assert.equal(resetTaskStepAfterSelection(null,'t1',true),true));
check(()=>assert.equal(resetTaskStepAfterSelection(undefined,'t1',true),true));
console.log(JSON.stringify({passed,failed:0}));
