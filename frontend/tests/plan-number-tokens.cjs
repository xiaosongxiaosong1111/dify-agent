const fs=require('node:fs'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {inspectPlanText,planFieldIssueMessage,unsafePlanNumbers}=require('../src/PlanText.ts');
const {scanPlanNumberTokens,planTextAfterEdit,lossyPlanNumberLexeme}=require('../src/planNumberTokens.ts');
let passed=0;
function check(fn){fn();passed++}
const okText=text=>{const result=inspectPlanText(text);assert.equal(result.kind,'ok',JSON.stringify(text));return result.parsed};
const assertIssue=(text,issueKind)=>{
 const result=inspectPlanText(text);
 assert.equal(result.kind,'field_issue',JSON.stringify(text));
 assert.equal(result.issue,issueKind,JSON.stringify(text));
 assert.equal('parsed' in result,false);
 return result;
};

check(()=>{
 assert.equal(lossyPlanNumberLexeme('1e-999',Number('1e-999')),true);
 assert.equal(lossyPlanNumberLexeme('0.123456789012345678901',Number('0.123456789012345678901')),true);
 assert.equal(lossyPlanNumberLexeme('0.2',Number('0.2')),false);
 assert.equal(lossyPlanNumberLexeme('0.0',Number('0.0')),false);
 assert.equal(lossyPlanNumberLexeme('1e3',Number('1e3')),false);
 assert.equal(lossyPlanNumberLexeme('1.2300',Number('1.2300')),false);
 assert.equal(lossyPlanNumberLexeme('123456789012345678901234567890',Number('123456789012345678901234567890')),false);
 assert.equal(lossyPlanNumberLexeme('1e400',Number('1e400')),false);
});

check(()=>{
 assertIssue('{"temperature":1e-999}','number');
 assertIssue('{"temperature":0.123456789012345678901}','number');
 assertIssue('{"nodes":[{"model":{"completion_params":{"temperature":1e-999}}}]}','number');
 assertIssue('{"a":[1e-999,{"b":0.123456789012345678901}]}','number');
});

check(()=>{
 assert.deepEqual(okText('{"a":0.0,"b":1e3,"c":0.2,"d":1e-3,"e":-0.0}'),{a:0,b:1000,c:0.2,d:0.001,e:-0});
 assert.deepEqual(okText('{"note":"1e-999","quote":"say \\"0.123456789012345678901\\"","path":"C:\\\\keys\\\\1e-999"}'),{
  note:'1e-999',quote:'say "0.123456789012345678901"',path:'C:\\keys\\1e-999',
 });
 assert.deepEqual(okText('{"a":"\\"1e-999\\"","b":0.0}'),{a:'"1e-999"',b:0});
 const parsed=okText('{"big":123456789012345678901234567890,"huge":1e400,"decimal":1.2300}');
 assert.equal(unsafePlanNumbers(parsed),true);
 assertIssue('{"a":1e-999,"a":1}','duplicate');
 assertIssue('{"a":1e-999,"\\u0061":2}','duplicate');
 assertIssue('{"a":'.repeat(140)+'1e-999'+'}'.repeat(140),'boundary');
});

check(()=>{
 const scan=scanPlanNumberTokens('{"a":[0.0,1e3,"2e5",-4.5e-2],"s":"0.0"}');
 assert.equal(scan.ok,true);
 assert.equal(scan.lossy,false);
 assert.deepEqual(scan.tokens.map(token=>({path:token.path,lexeme:token.lexeme,floatLexeme:token.floatLexeme})),[
  {path:'["a",0]',lexeme:'0.0',floatLexeme:true},
  {path:'["a",1]',lexeme:'1e3',floatLexeme:true},
  {path:'["a",3]',lexeme:'-4.5e-2',floatLexeme:true},
 ]);
 assert.equal(scanPlanNumberTokens('{"s":"1e-999"}').lossy,false);
 assert.equal(scanPlanNumberTokens('{"a":1e-999}').lossy,true);
});

check(()=>{
 const message=planFieldIssueMessage('number');
 assert.match(message,/高级 JSON/);
 assert.match(message,/后台只读检查/);
 assert.match(message,/图预览/);
 assert.match(message,/节点结构编辑/);
 assert.match(message,/保留原文/);
 assert.ok(!message.includes('output_type'));
 assert.notEqual(message,planFieldIssueMessage('duplicate'));
 assert.notEqual(message,planFieldIssueMessage('boundary'));
});

check(()=>{
 const original='{"nodes":[{"id":"llm","type":"llm","model":{"completion_params":{"temperature":0.0,"top_p":1e3,"ratio":0.20}}},{"id":"answer","type":"answer","config":{"user_prompt":"hi","count":2}}],"edges":[]}';
 const edited=JSON.parse(original);
 edited.nodes[1].config.user_prompt='changed';
 const text=planTextAfterEdit(original,edited);
 assert.match(text,/"temperature": 0\.0/);
 assert.match(text,/"top_p": 1e3/);
 assert.match(text,/"ratio": 0\.20/);
 assert.match(text,/"count": 2/);
 assert.match(text,/"user_prompt": "changed"/);
 assert.deepEqual(JSON.parse(text),edited);
});

check(()=>{
 const original='{"a":0.0,"nested":{"b":1e3},"list":[0.0,5,{"x":0.0}],"empty":{},"arr":[]}';
 const edited=JSON.parse(original);
 edited.a=1;
 edited.nested.b=2000;
 edited.extra=0;
 edited.nested.zero=0;
 edited.list[1]=0;
 edited.list.push(0);
 edited.list[2].x=3;
 const text=planTextAfterEdit(original,edited);
 assert.match(text,/"a": 1(?:,|\n)/);
 assert.match(text,/"b": 2000(?:,|\n)/);
 assert.match(text,/"extra": 0(?:,|\n)/);
 assert.match(text,/"zero": 0(?:,|\n)/);
 assert.ok(!text.includes('"extra": 0.0'));
 assert.ok(!text.includes('"zero": 0.0'));
 assert.ok(!text.includes('"x": 0.0'));
 assert.match(text,/"x": 3/);
 assert.deepEqual(JSON.parse(text),edited);
});

check(()=>{
 const original='{"\\u0061":0.0,"list":[0.0,0.0,0.0],"note":"\\"1e-999\\""}';
 const edited=JSON.parse(original);
 edited.note='say "0.123456789012345678901"';
 const text=planTextAfterEdit(original,edited);
 assert.match(text,/"a": 0\.0/);
 assert.match(text,/"list": \[\n    0\.0,\n    0\.0,\n    0\.0\n  \]/);
 assert.deepEqual(JSON.parse(text),edited);
});

check(()=>{
 assert.throws(()=>planTextAfterEdit('{"a":1e-999}',{a:0}),/保留原文/);
 assert.throws(()=>planTextAfterEdit('{"a":0.123456789012345678901}',{a:0.12345678901234568}),/保留原文/);
 const original='{"a":0,"b":"x","list":[1,{"y":true}],"empty":{}}';
 const edited=JSON.parse(original);
 edited.a=2;
 edited.list.push(false);
 assert.equal(planTextAfterEdit(original,edited),JSON.stringify(edited,null,2));
});

check(()=>{
 const original='{"nodes":[{"id":"A","v":1.0},{"id":"B","v":1}]}';
 const swapped=JSON.parse(original);swapped.nodes.reverse();
 const swappedText=planTextAfterEdit(original,swapped);
 assert.match(swappedText,/"id": "B",\s*"v": 1(?:,|\n)/);
 assert.ok(!/"id": "B",\s*"v": 1\.0/.test(swappedText));
 assert.match(swappedText,/"id": "A",\s*"v": 1\.0/);
 assert.deepEqual(JSON.parse(swappedText),swapped);

 const added=JSON.parse(original);added.nodes.push({id:'C',v:1});
 const addedText=planTextAfterEdit(original,added);
 assert.match(addedText,/"id": "C",\s*"v": 1(?:,|\n)/);
 assert.ok(!/"id": "C",\s*"v": 1\.0/.test(addedText));
 assert.match(addedText,/"id": "A",\s*"v": 1\.0/);

 const removed=JSON.parse(original);removed.nodes.shift();
 const removedText=planTextAfterEdit(original,removed);
 assert.match(removedText,/"id": "B",\s*"v": 1(?:,|\n)/);
 assert.ok(!removedText.includes('1.0'));

 const nested='{"nodes":[{"id":"p\\"q\\\\r","config":{"nodes":[{"id":"shared","v":1.0}]}},{"id":"other","config":{"nodes":[{"id":"shared","v":1}]}}]}';
 const reordered=JSON.parse(nested);reordered.nodes.reverse();
 const nestedText=planTextAfterEdit(nested,reordered);
 assert.deepEqual(JSON.parse(nestedText),reordered);
 const firstValue=nestedText.indexOf('"v":');
 assert.match(nestedText.slice(firstValue,firstValue+12),/"v": 1(?:,|\n)/);
 assert.ok(!nestedText.slice(firstValue,firstValue+12).includes('1.0'));
 assert.equal((nestedText.match(/1\.0/g)||[]).length,1);
 assert.ok(nestedText.indexOf('1.0')>nestedText.indexOf('"other"'));

 const changed=JSON.parse(nested);
 changed.nodes[0].config.nodes[0].v=2;
 const changedText=planTextAfterEdit(nested,changed);
 assert.match(changedText,/"id": "shared",\s*"v": 2/);
 assert.equal((changedText.match(/1\.0/g)||[]).length,0);
 assert.match(changedText,/"id": "other"[\s\S]*?"id": "shared",\s*"v": 1(?:,|\n)/);
});

check(()=>{
 const key='k'.repeat(8192);
 const huge='{"'+key+'":['+Array(1024).fill('1.0').join(',')+']}';
 assert.ok(huge.length>12000&&huge.length<13000);
 const scan=scanPlanNumberTokens(huge);
 assert.equal(scan.ok,false);
 assert.equal(scan.limited,true);
 assertIssue(huge,'boundary');
 const edited={};
 edited[key]=Array(2048).fill(1);
 assert.throws(()=>planTextAfterEdit('{"a":0.0}',edited),/路径过大/);
});

check(()=>{
 assert.throws(()=>planTextAfterEdit('{"a":0}',{a:Infinity}),/非有限/);
 assert.throws(()=>planTextAfterEdit('{"a":0}',{a:NaN}),/非有限/);
 assert.throws(()=>planTextAfterEdit('{"a":0}',{a:-Infinity}),/非有限/);
});

check(()=>{
 const trailing='0.1'+'0'.repeat(60000);
 assert.equal(lossyPlanNumberLexeme(trailing,Number(trailing)),false);
 const internal='0.'+'0'.repeat(30000)+'1'+'0'.repeat(30000)+'2';
 assert.equal(lossyPlanNumberLexeme(internal,Number(internal)),true);
});

console.log(JSON.stringify({passed,failed:0}));
