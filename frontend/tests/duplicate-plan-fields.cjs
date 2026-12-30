const fs=require('node:fs'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {inspectPlanText,planFieldIssueMessage,unsafePlanNumbers}=require('../src/PlanText.ts');
const {MISSING_BRANCH_MAX_TEXT}=require('../src/missingBranch.ts');
let passed=0;
function check(fn){fn();passed++}
const okText=text=>{const result=inspectPlanText(text);assert.equal(result.kind,'ok');return result.parsed};
const assertIssue=(text,issueKind)=>{
 const result=inspectPlanText(text);
 assert.equal(result.kind,'field_issue');
 assert.equal(result.issue,issueKind);
 assert.equal('parsed' in result,false);
 assert.ok(!JSON.stringify(result).includes('output_type'));
 return result;
};

check(()=>{
 assert.equal(inspectPlanText('').kind,'empty');
 assert.equal(inspectPlanText('  \n\t ').kind,'empty');
 assert.equal(inspectPlanText(null).kind,'empty');
 assert.equal(inspectPlanText(undefined).kind,'empty');
 assert.equal(inspectPlanText(7).kind,'empty');
});

check(()=>{
 assertIssue('{"output_type":"boolean","output_\\u0074ype":"string"}','duplicate');
 assertIssue('{"a":1,"a":2}','duplicate');
 assertIssue('{"a":1,"\\u0061":2}','duplicate');
 assertIssue('{"A":1,"\\u0041":2}','duplicate');
 assertIssue('{"a\\"b":1,"a\\"b":2}','duplicate');
 assertIssue('{"output_type":"boolean","output_type":"string"}','duplicate');
});

check(()=>{
 assertIssue('{"nodes":[{"id":"a"},{"id":"b","config":{"output_type":"boolean","output_\\u0074ype":"string"}}]}','duplicate');
 assertIssue('{"nodes":[{"config":{"nested":{"x":1,"x":2}}}]}','duplicate');
 assertIssue('{"a":'.repeat(40)+'{"x":1,"x":2}'+'}'.repeat(40),'duplicate');
 assertIssue('{"root":{"items":[{"deep":{"same":1,"same":2}}]}}','duplicate');
});

check(()=>{
 assert.deepEqual(okText('{"a":{"same":1},"b":{"same":2},"nodes":[{"same":1},{"same":2}]}'),{a:{same:1},b:{same:2},nodes:[{same:1},{same:2}]});
 assert.deepEqual(okText('{"output_type":"boolean","output_type_extra":"string"}'),{output_type:'boolean',output_type_extra:'string'});
 assert.deepEqual(okText('{"output_\\u0074ype":"string"}'),{output_type:'string'});
 assert.deepEqual(okText('{"a":1,"b":{"a":2},"c":[{"a":3},{"b":4}]}'),{a:1,b:{a:2},c:[{a:3},{b:4}]});
});

check(()=>{
 assert.deepEqual(okText('{"note":"\\"a\\":1,\\"a\\":2","a":1}'),{note:'"a":1,"a":2',a:1});
 assert.deepEqual(okText('{"note":"\\"output_type\\":\\"boolean\\",\\"output_\\\\u0074ype\\":\\"string\\"","output_type":"string"}'),{
  note:'"output_type":"boolean","output_\\u0074ype":"string"',output_type:'string',
 });
 assert.deepEqual(okText('{"note":"{\\"same\\":1,\\"same\\":2}","nested":"[1,2,3]"}'),{note:'{"same":1,"same":2}',nested:'[1,2,3]'});
 assert.deepEqual(okText('{"path":"C:\\\\keys\\\\a","quote":"say \\"hi\\""}'),{path:'C:\\keys\\a',quote:'say "hi"'});
});

check(()=>{
 const text='{"big":123456789012345678901234567890,"negative":-999999999999999999999999,"decimal":1.2300,"huge":1e400}';
 const parsed=okText(text);
 assert.equal(unsafePlanNumbers(parsed),true);
 assertIssue('{"big":1,"big":123456789012345678901234567890}','duplicate');
 assertIssue('{"big":123456789012345678901234567890,"\\u0062ig":-999999999999999999999}','duplicate');
});

check(()=>{
 const deep=n=>'{"a":'.repeat(n)+'1'+'}'.repeat(n);
 assert.equal(inspectPlanText(deep(8)).kind,'ok');
 assertIssue(deep(140),'boundary');
 const huge='{"a":"'+'x'.repeat(MISSING_BRANCH_MAX_TEXT)+'"}';
 assert.ok(huge.length>MISSING_BRANCH_MAX_TEXT);
 assertIssue(huge,'boundary');
 assertIssue('{"a":"'+'x'.repeat(MISSING_BRANCH_MAX_TEXT)+'","a":"y"}','boundary');
});

check(()=>{
 issueAfterFix();
 function issueAfterFix(){
  assertIssue('{"output_type":"boolean","output_\\u0074ype":"string"}','duplicate');
  assert.deepEqual(okText('{"output_type":"string"}'),{output_type:'string'});
  assert.deepEqual(okText('{"output_\\u0074ype":"string"}'),{output_type:'string'});
  assertIssue('{"nodes":[{"config":{"a":1,"a":2}}]}','duplicate');
  assert.deepEqual(okText('{"nodes":[{"config":{"a":2}}]}'),{nodes:[{config:{a:2}}]});
 }
});

check(()=>{
 for(const bad of [
  '{','{"a":1,}','{"a":1,,}','{"a":1','{"a":"unterminated}','{a:1}','{"a":1} trailing','{"a":1,"a":2,}',
 ]){
  const result=inspectPlanText(bad);
  assert.equal(result.kind,'invalid',JSON.stringify(bad));
  assert.equal('issue' in result,false,JSON.stringify(bad));
 }
 assert.deepEqual(okText('{}'),{});
 assert.deepEqual(okText('{"fixed":true}'),{fixed:true});
});

check(()=>{
 for(const issueKind of ['duplicate','boundary']){
  const message=planFieldIssueMessage(issueKind);
  assert.match(message,/高级 JSON/);
  assert.match(message,/后台只读检查/);
  assert.match(message,/图预览/);
  assert.ok(!message.includes('output_type'));
  assert.ok(!message.includes('boolean'));
  assert.ok(!message.includes('string'));
 }
 assert.notEqual(planFieldIssueMessage('duplicate'),planFieldIssueMessage('boundary'));
});

console.log(JSON.stringify({passed,failed:0}));
