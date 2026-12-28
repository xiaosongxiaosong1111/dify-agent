const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {analyzeTemplateBindings,fixTemplateBinding,MAX_TEMPLATE_ROOT_NODES,MAX_TEMPLATE_BINDINGS,MAX_TEMPLATE_CANDIDATES,MAX_TEMPLATE_SNIPPET_LENGTH}=require('../src/templateBinding.ts');
let passed=0;
function check(fn){fn();passed++}
const start={id:'start',type:'start',config:{}},answer={id:'answer',type:'answer',config:{answer:'ok'}};
const decl=(name,var_type)=>({name,var_type,initial_value:var_type==='boolean'?false:var_type==='number'?0:'',description:'',persistence_policy:'per_conversation',unwritten_policy:'retain_current'});
const binding=(variable,name,value_type)=>({variable,value_selector:['conversation',name],...(value_type===undefined?{}:{value_type})});
const planOf=(nodes,declarations)=>({schema_version:1,conversation_variables:declarations,nodes,edges:[]});
const analyze=(p,appType='advanced-chat')=>analyzeTemplateBindings(typeof p==='string'?p:JSON.stringify(p,null,2),appType);
const fix=(p,nodeId,bindingIndex,extra={},appType='advanced-chat')=>fixTemplateBinding(typeof p==='string'?p:JSON.stringify(p,null,2),{appType,nodeId,bindingIndex,...extra});

check(()=>{
 const raw=JSON.stringify(planOf([
  start,
  {id:'tpl',type:'template-transform',title:'模板一',config:{template:'{{ flag }}',variables:[binding('flag','flag')]}},
  answer,
  {id:'code1',type:'code',config:{code:'def main():\n    return {"result": "x"}',variables:[]}},
 ],[decl('flag','boolean')]),null,2);
 const a=analyzeTemplateBindings(raw,'advanced-chat');
 assert.equal(a.ok,true);assert.equal(a.limited,false);assert.equal(a.candidates.length,1);
 const c=a.candidates[0];
 assert.deepEqual([c.nodeId,c.bindingIndex,c.variable,c.sourceName,c.currentType,c.inserted,c.targetType],['tpl',0,'flag','flag','string',true,'boolean']);
 assert.equal(c.templateSnippet,'{{ flag }}');
 const r=fixTemplateBinding(raw,{appType:'advanced-chat',nodeId:'tpl',bindingIndex:0,variable:'flag',sourceName:'flag',currentType:'string',inserted:true,targetType:'boolean'});
 assert.equal(r.ok,true);assert.equal(r.inserted,true);assert.equal(r.fromType,'string');assert.equal(r.toType,'boolean');
 const parsed=JSON.parse(r.text);
 assert.deepEqual(parsed.nodes[1].config.variables[0],{variable:'flag',value_selector:['conversation','flag'],value_type:'boolean'});
 assert.equal(parsed.nodes[1].config.template,'{{ flag }}');
 assert.deepEqual(parsed.conversation_variables,[decl('flag','boolean')]);
 assert.equal(parsed.nodes[2].config.answer,'ok');
 assert.ok(r.text.includes('def main():\\n    return {\\"result\\": \\"x\\"}'));
 assert.equal(analyze(r.text).candidates.length,0);
});
check(()=>{
 const p=planOf([
  start,
  {id:'tpl',type:'template-transform',config:{template:'{{ n }}',variables:[binding('n','n','string')]}},
  answer,
 ],[decl('n','number')]);
 const raw=JSON.stringify(p,null,2).replace('"value_type": "string"','"value_type":  "string"');
 const a=analyze(raw);assert.equal(a.candidates.length,1);
 const c=a.candidates[0];
 assert.deepEqual([c.currentType,c.inserted,c.targetType],['string',false,'number']);
 const r=fix(raw,'tpl',0);
 assert.equal(r.ok,true);assert.equal(r.inserted,false);
 assert.equal(r.text,raw.replace('"value_type":  "string"','"value_type":  "number"'));
 assert.deepEqual(JSON.parse(r.text).nodes[1].config.variables[0],binding('n','n','number'));
});
check(()=>{
 const matched=planOf([
  start,
  {id:'tpl',type:'template-transform',config:{template:'{{ s }}{{ n }}{{ b }}',variables:[
   binding('s','s'),binding('n','n','number'),binding('b','b','boolean'),
   {variable:'q',value_selector:['start','query']},
  ]}},
  answer,
 ],[decl('s','string'),decl('n','number'),decl('b','boolean')]);
 const a=analyze(matched);
 assert.equal(a.ok,true);assert.equal(a.candidates.length,0);
 const raw=JSON.stringify(matched,null,2);
 assert.match(fixTemplateBinding(raw,{appType:'advanced-chat',nodeId:'tpl',bindingIndex:0}).error,/已匹配|已变化/);
 assert.match(fixTemplateBinding(raw,{appType:'advanced-chat',nodeId:'tpl',bindingIndex:1,variable:'s',sourceName:'s',currentType:'string',inserted:true,targetType:'boolean'}).error,/已匹配|已变化/);
});
check(()=>{
 const mismatchBinding=binding('flag','flag','string');
 assert.match(analyze(planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[mismatchBinding]}},answer],[decl('flag','boolean')]),'workflow').error,/仅支持/);
 assert.match(fix(planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[mismatchBinding]}},answer],[decl('flag','boolean')]),'tpl',0,{},'workflow').error,/仅支持/);
 assert.match(fixTemplateBinding(JSON.stringify(planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[mismatchBinding]}}],[decl('flag','boolean')])),{appType:'workflow',nodeId:'tpl',bindingIndex:0}).error,/仅支持/);
 const codeOnly=planOf([
  start,
  {id:'code1',type:'code',config:{variables:[{variable:'flag',value_selector:['conversation','flag'],value_type:'string'}]}},
  answer,
 ],[decl('flag','boolean')]);
 const codeAnalysis=analyze(codeOnly);assert.equal(codeAnalysis.ok,true);assert.equal(codeAnalysis.candidates.length,0);
 const nestedOnly=planOf([
  start,
  {id:'iter',type:'iteration',config:{nodes:[{id:'inner',type:'template-transform',config:{template:'x',variables:[mismatchBinding]}}]}},
  answer,
 ],[decl('flag','boolean')]);
 const nestedAnalysis=analyze(nestedOnly);assert.equal(nestedAnalysis.ok,true);assert.equal(nestedAnalysis.candidates.length,0);
 const reservedRoot=planOf([start,{id:'conversation',type:'code',config:{}},answer],[]);
 assert.match(analyze(reservedRoot).error,/conversation/);
 const reservedNested=planOf([start,{id:'iter',type:'iteration',config:{nodes:[{id:'conversation',type:'code',config:{}}]}},answer],[]);
 assert.match(analyze(reservedNested).error,/conversation/);
 const dupNodes=planOf([start,{id:'x',type:'code',config:{}},{id:'x',type:'code',config:{}},answer],[]);
 assert.match(analyze(dupNodes).error,/节点 id 重复/);
 const dupAcross=planOf([start,{id:'x',type:'code',config:{}},{id:'iter',type:'iteration',config:{nodes:[{id:'x',type:'code',config:{}}]}},answer],[]);
 assert.match(analyze(dupAcross).error,/节点 id 重复/);
});
check(()=>{
 const mismatch=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[binding('flag','flag')]}},answer],[decl('flag','boolean')]);
 const dupDecl=planOf(mismatch.nodes,[decl('flag','boolean'),decl('flag','boolean')]);
 assert.match(analyze(dupDecl).error,/声明名称重复/);
 const dupVars=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[binding('flag','flag'),binding('flag','flag')]}},answer],[decl('flag','boolean')]);
 assert.match(analyze(dupVars).error,/变量名重复/);
 const extraKey=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[{...binding('flag','flag'),extra:1}]}},answer],[decl('flag','boolean')]);
 assert.match(analyze(extraKey).error,/未知绑定结构/);
 const badBinding=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[7]}},answer],[decl('flag','boolean')]);
 assert.match(analyze(badBinding).error,/结构无效/);
 const badSelector=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[{variable:'flag',value_selector:['conversation','flag','x']}]}},answer],[decl('flag','boolean')]);
 assert.match(analyze(badSelector).error,/结构无效/);
 const badVariable=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[{variable:'',value_selector:['conversation','flag']}]}},answer],[decl('flag','boolean')]);
 assert.match(analyze(badVariable).error,/变量名无效/);
 const badType=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[binding('flag','flag','object')]}},answer],[decl('flag','boolean')]);
 assert.match(analyze(badType).error,/value_type 未知/);
 const badType2=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[{variable:'flag',value_selector:['conversation','flag'],value_type:5}]}},answer],[decl('flag','boolean')]);
 assert.match(analyze(badType2).error,/value_type 未知/);
 const badVars=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:{}}},answer],[decl('flag','boolean')]);
 assert.match(analyze(badVars).error,/variables 必须是数组/);
 const unknownName=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[binding('other','other')]}},answer],[decl('flag','boolean')]);
 assert.equal(analyze(unknownName).ok,true);assert.equal(analyze(unknownName).candidates.length,0);
 const unknownDeclType=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:[binding('other','other')]}},answer],[{...decl('other','boolean'),var_type:'object'}]);
 assert.equal(analyze(unknownDeclType).ok,true);assert.equal(analyze(unknownDeclType).candidates.length,0);
});
check(()=>{
 const p=planOf([
  start,
  {id:'t1',type:'template-transform',config:{template:'{{ count }}{{ flag }}',variables:[binding('count','count','number'),binding('flag','flag','string')]}},
  {id:'t2',type:'template-transform',config:{template:'{{ flag }}',variables:[binding('flag','flag')]}},
  {id:'iter',type:'iteration',config:{nodes:[{id:'inner',type:'template-transform',config:{template:'nan',variables:[binding('flag','flag','string'),binding('count','count')]}}]}},
  answer,
 ],[decl('count','number'),decl('flag','boolean')]);
 const raw=JSON.stringify(p,null,2);
 const a=analyzeTemplateBindings(raw);
 assert.equal(a.ok,true);
 assert.deepEqual(a.candidates.map(c=>[c.nodeId,c.bindingIndex,c.variable,c.inserted,c.targetType]),[['t1',1,'flag',false,'boolean'],['t2',0,'flag',true,'boolean']]);
 const r1=fixTemplateBinding(raw,{appType:'advanced-chat',nodeId:'t1',bindingIndex:1,variable:'flag',sourceName:'flag',currentType:'string',inserted:false,targetType:'boolean'});
 assert.equal(r1.ok,true);
 const parsed1=JSON.parse(r1.text);
 assert.deepEqual(parsed1.nodes[1].config.variables,[binding('count','count','number'),binding('flag','flag','boolean')]);
 assert.deepEqual(parsed1.nodes[2].config.variables,[binding('flag','flag')]);
 assert.equal(parsed1.nodes[3].config.nodes[0].config.variables[0].value_type,'string');
 assert.deepEqual(parsed1.nodes[3].config.nodes[0].config.variables[1],binding('count','count'));
 const r2=fixTemplateBinding(raw,{appType:'advanced-chat',nodeId:'t2',bindingIndex:0,variable:'flag',sourceName:'flag',currentType:'string',inserted:true,targetType:'boolean'});
 assert.equal(r2.ok,true);
 const parsed2=JSON.parse(r2.text);
 assert.equal(parsed2.nodes[1].config.variables[1].value_type,'string');
 assert.deepEqual(parsed2.nodes[2].config.variables[0],binding('flag','flag','boolean'));
 assert.equal(parsed2.nodes[3].config.nodes[0].config.variables[0].value_type,'string');
});
check(()=>{
 const clean=[
  '{',
  '  "schema_version": 1,',
  '  "big": 123456789012345678901234567890,',
  '  "decimal": 1.2300,',
  '  "meta": {"note": "line\\nquote\\"slash\\\\unicode\\u4e2d", "edges": [1, 2]},',
  '  "conversation_variables": [',
  '    {"name": "flag", "var_type": "boolean", "initial_value": false, "description": "", "persistence_policy": "per_conversation", "unwritten_policy": "retain_current"}',
  '  ],',
  '  "nodes": [',
  '    {"id": "start", "type": "start", "config": {}},',
  '    {',
  '      "id": "tpl",',
  '      "type": "template-transform",',
  '      "title": "模板\\"一",',
  '      "config": {',
  '        "template": "行\\n\\"引\\" \\\\ \\u4e2d {{ flag }}",',
  '        "variables": [',
  '          {',
  '            "variable": "flag",',
  '            "value_selector": ["conversation", "flag"]',
  '          }',
  '        ]',
  '      }',
  '    },',
  '    {"id": "code1", "type": "code", "config": {"code": "def main():\\n    return {\\"result\\": \\"ok\\"}"}}',
  '  ],',
  '  "edges": []',
  '}',
 ].join('\n');
 const a=analyzeTemplateBindings(clean,'advanced-chat');
 assert.equal(a.ok,true);assert.equal(a.candidates.length,1);
 assert.equal(a.candidates[0].templateSnippet,'行\n"引" \\ 中 {{ flag }}');
 const r=fixTemplateBinding(clean,{appType:'advanced-chat',nodeId:'tpl',bindingIndex:0,variable:'flag',sourceName:'flag',currentType:'string',inserted:true,targetType:'boolean'});
 assert.equal(r.ok,true);
 const marker='            "value_selector": ["conversation", "flag"]';
 assert.equal(r.text,clean.replace(marker,marker+',"value_type":"boolean"'));
 assert.ok(r.text.includes('"big": 123456789012345678901234567890'));
 assert.ok(r.text.includes('"decimal": 1.2300'));
 assert.ok(r.text.includes('"note": "line\\nquote\\"slash\\\\unicode\\u4e2d"'));
 assert.ok(r.text.includes('"meta": {"note": "line\\nquote\\"slash\\\\unicode\\u4e2d", "edges": [1, 2]}'));
 assert.ok(r.text.includes('"code": "def main():\\n    return {\\"result\\": \\"ok\\"}"'));
 assert.ok(!r.text.includes('900719925474099'));
 const parsed=JSON.parse(r.text);
 assert.equal(parsed.nodes[1].config.variables[0].value_type,'boolean');
 assert.equal(parsed.nodes[1].config.template,'行\n"引" \\ 中 {{ flag }}');
 assert.equal(parsed.conversation_variables[0].var_type,'boolean');
});
check(()=>{
 const raw='{"conversation_variables":[{"name":"n","var_type":"number"}],"nodes":[{"id":"start","type":"start","config":{}},{"id":"tpl","type":"template-transform","config":{"template":"{{ n }}","variables":[{"variable":"n","value_selector":["conversation","n"],"value\\u005ftype": "string"}]}}],"edges":[]}';
 const a=analyzeTemplateBindings(raw,'advanced-chat');
 assert.equal(a.ok,true);assert.equal(a.candidates.length,1);
 assert.deepEqual([a.candidates[0].currentType,a.candidates[0].inserted,a.candidates[0].targetType],['string',false,'number']);
 const r=fixTemplateBinding(raw,{appType:'advanced-chat',nodeId:'tpl',bindingIndex:0,variable:'n',sourceName:'n',currentType:'string',inserted:false,targetType:'number'});
 assert.equal(r.ok,true);
 assert.equal(r.text,raw.replace('"value\\u005ftype": "string"','"value\\u005ftype": "number"'));
 assert.equal(JSON.parse(r.text).nodes[1].config.variables[0].value_type,'number');
});
check(()=>{
 const duplicateRoot='{"conversation_variables":[{"name":"flag","var_type":"boolean"}],"extra":1,"\\u0065xtra":2,"nodes":[{"id":"start","type":"start","config":{}},{"id":"tpl","type":"template-transform","config":{"template":"x","variables":[{"variable":"flag","value_selector":["conversation","flag"],"value_type":"string"}]}}],"edges":[]}';
 assert.match(analyzeTemplateBindings(duplicateRoot,'advanced-chat').error,/重复键/);
 const duplicateBinding='{"conversation_variables":[{"name":"flag","var_type":"boolean"}],"nodes":[{"id":"start","type":"start","config":{}},{"id":"tpl","type":"template-transform","config":{"template":"x","variables":[{"variable":"flag","value_selector":["conversation","flag"],"value_type":"string","value\\u005ftype":"string"}]}}],"edges":[]}';
 assert.match(analyzeTemplateBindings(duplicateBinding,'advanced-chat').error,/重复键/);
});
check(()=>{
 const raw=JSON.stringify(planOf([
  start,
  {id:'tpl',type:'template-transform',config:{template:'{{ flag }}',variables:[binding('flag','flag','string')]}},
  answer,
 ],[decl('flag','boolean')]),null,2);
 const choice={appType:'advanced-chat',nodeId:'tpl',bindingIndex:0,variable:'flag',sourceName:'flag',currentType:'string',inserted:false,targetType:'boolean'};
 assert.match(fixTemplateBinding(raw,null).error,/参数不完整/);
 assert.match(fixTemplateBinding(raw,{}).error,/参数不完整/);
 assert.match(fixTemplateBinding(raw,{...choice,bindingIndex:-1}).error,/参数不完整/);
 assert.match(fixTemplateBinding(raw,{...choice,bindingIndex:0.5}).error,/参数不完整/);
 assert.match(fixTemplateBinding(raw,{...choice,nodeId:'missing'}).error,/已匹配|已变化/);
 assert.match(fixTemplateBinding(raw,{...choice,bindingIndex:9}).error,/已匹配|已变化/);
 assert.match(fixTemplateBinding(raw,{...choice,variable:'other'}).error,/变量/);
 assert.match(fixTemplateBinding(raw,{...choice,sourceName:'other'}).error,/来源/);
 assert.match(fixTemplateBinding(raw,{...choice,currentType:'boolean'}).error,/当前类型/);
 assert.match(fixTemplateBinding(raw,{...choice,inserted:true}).error,/结构/);
 assert.match(fixTemplateBinding(raw,{...choice,targetType:'number'}).error,/目标类型/);
 const fixed=fixTemplateBinding(raw,choice);
 assert.equal(fixed.ok,true);
 assert.match(fixTemplateBinding(fixed.text,choice).error,/已匹配|已变化/);
 const staleDeclaration=raw.replace('"var_type": "boolean"','"var_type": "number"');
 assert.match(fixTemplateBinding(staleDeclaration,choice).error,/目标类型/);
 const staleVariable=JSON.stringify(planOf([
  start,
  {id:'tpl',type:'template-transform',config:{template:'{{ flag }}',variables:[binding('renamed','flag','string')]}},
  answer,
 ],[decl('flag','boolean')]),null,2);
 assert.match(fixTemplateBinding(staleVariable,choice).error,/变量/);
 const missingChoice={appType:'advanced-chat',nodeId:'tpl',bindingIndex:0,variable:'flag',sourceName:'flag',currentType:'string',inserted:true,targetType:'boolean'};
 const explicitStillWrong=JSON.stringify(planOf([
  start,
  {id:'tpl',type:'template-transform',config:{template:'{{ flag }}',variables:[binding('flag','flag','string')]}},
  answer,
 ],[decl('flag','boolean')]),null,2);
 assert.match(fixTemplateBinding(explicitStillWrong,missingChoice).error,/结构/);
});
check(()=>{
 const manyNodes={schema_version:1,conversation_variables:[],nodes:Array.from({length:MAX_TEMPLATE_ROOT_NODES+1},(_,i)=>({id:'n'+i,type:'code',config:{}})),edges:[]};
 const a=analyze(manyNodes);assert.equal(a.ok,false);assert.equal(a.limited,true);assert.match(a.error,/500/);
 const manyBindings=planOf([
  start,
  {id:'tpl',type:'template-transform',config:{template:'x',variables:Array.from({length:MAX_TEMPLATE_BINDINGS+1},(_,i)=>({variable:'v'+i,value_selector:['start','x'],value_type:'string'}))}},
  answer,
 ],[]);
 const b=analyze(manyBindings);assert.equal(b.ok,false);assert.equal(b.limited,true);assert.match(b.error,/2000/);
 const variables60=(n)=>Array.from({length:n},(_,i)=>binding('v'+i,'flag'));
 const allowed=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:variables60(MAX_TEMPLATE_CANDIDATES)}},answer],[decl('flag','boolean')]);
 const c=analyze(allowed);assert.equal(c.ok,true);assert.equal(c.candidates.length,MAX_TEMPLATE_CANDIDATES);
 const rejected=planOf([start,{id:'tpl',type:'template-transform',config:{template:'x',variables:variables60(MAX_TEMPLATE_CANDIDATES+1)}},answer],[decl('flag','boolean')]);
 const d=analyze(rejected);assert.equal(d.ok,false);assert.equal(d.limited,true);assert.match(d.error,/60/);
 const longTemplate=planOf([start,{id:'tpl',type:'template-transform',config:{template:'长'.repeat(300),variables:[binding('flag','flag')]}},answer],[decl('flag','boolean')]);
 const e=analyze(longTemplate);assert.equal(e.ok,true);assert.equal(e.candidates[0].templateSnippet.length,MAX_TEMPLATE_SNIPPET_LENGTH);assert.ok(e.candidates[0].templateSnippet.endsWith('…'));
});
console.log(JSON.stringify({passed,failed:0}));
