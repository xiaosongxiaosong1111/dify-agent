const fs=require('node:fs'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {analyzeRetrievalSplits,planRetrievalSplit,COLLECT_CODE,MAX_RETRIEVAL_REPLY_LENGTH,MAX_RETRIEVAL_SPLIT_TEXT}=require('../src/retrievalSplit.ts');
let passed=0;
function check(fn){fn();passed++}
const text=p=>typeof p==='string'?p:JSON.stringify(p,null,2);
const start={id:'start',type:'start',config:{variables:[]}};
const retrieval=id=>({id,type:'knowledge-retrieval',title:id+'检索',config:{
 query_variable_selector:['start','query'],dataset_source:'node',dataset_ids:['D'],top_k:3,score_threshold:null,reranking_enable:false,
}});
const llm=(id,source)=>({id,type:'llm',title:id+'回答',config:{
 system_prompt:'只依据资料回答。有片段但证据不足时：请补充。\n检索资料：{{#context#}}',user_prompt:'{{#context#}}',
 context_variable_selector:[source,'result'],
}});
const answer=(id,source)=>({id,type:'answer',title:id+'输出',config:{answer:`{{#${source}.text#}}`}});
const end=(id,source,variable='result')=>({id,type:'end',title:id+'终点',config:{outputs:[{variable,value_selector:[source,'text']}]}});
const template=(id,source,{name='text',tpl='{{ text }}'}={})=>({id,type:'template-transform',title:id+'模板',config:{template:tpl,variables:[{variable:name,value_selector:[source,'text']}]}});
const code=id=>({id,type:'code',config:{}});
const edge=(source,target,handle)=>({source,...(handle!==undefined?{source_handle:handle}:{}),target});
const baseGraph=(consumer,extra={})=>({
 schema_version:1,
 nodes:[start,retrieval('retrieve'),llm('reply','retrieve'),consumer,...(extra.nodes??[])],
 edges:[edge('start','retrieve'),edge('retrieve','reply'),edge('reply',consumer.id),...(extra.edges??[])],
 ...(extra.root??{}),
});
const analyze=(p,appType='workflow')=>analyzeRetrievalSplits(text(p),appType);
const plan=(p,source,reply,appType='workflow')=>planRetrievalSplit(text(p),{appType,source,reply});
const edgeList=parsed=>parsed.edges.map(e=>`${e.source}:${e.source_handle??'source'}:${e.target}`);
const nodeById=(parsed,id)=>parsed.nodes.find(n=>n.id===id);

check(()=>{
 const g=baseGraph(answer('answer','reply'));
 const a=analyze(g);
 assert.equal(a.ok,true);assert.equal(a.relevant,true);assert.equal(a.blocked.length,0);
 assert.equal(a.candidates.length,1);
 const c=a.candidates[0];
 assert.equal(c.key,JSON.stringify(['retrieve','reply','answer']));
 assert.equal(c.source,'retrieve');assert.equal(c.llm,'reply');assert.equal(c.consumer,'answer');
 assert.equal(c.consumerType,'answer');
 assert.deepEqual(c.oldEdges,[
  {source:'retrieve',source_handle:'source',target:'reply'},
  {source:'reply',source_handle:'source',target:'answer'},
 ]);
 const r=plan(g,c.key,'抱歉，没有找到相关资料。');
 assert.equal(r.ok,true);
 assert.equal(r.key,c.key);assert.equal(r.source,'retrieve');assert.equal(r.llm,'reply');assert.equal(r.consumer,'answer');
 assert.equal(r.consumerType,'answer');assert.equal(r.reply,'抱歉，没有找到相关资料。');
 assert.equal(r.consumerTemplate,null);assert.deepEqual(r.warnings,[]);
 assert.deepEqual(r.oldEdges,c.oldEdges);
 assert.deepEqual(r.newEdges.map(e=>`${e.source}:${e.source_handle}:${e.target}`),[
  'retrieve:source:rs_collect',
  'rs_collect:source:rs_check',
  'rs_check:has_result:reply',
  'rs_check:false:rs_nohit',
  'reply:source:rs_merge',
  'rs_nohit:source:rs_merge',
  'rs_merge:source:answer',
 ]);
 assert.deepEqual(r.addedNodes,[
  {id:'rs_collect',type:'code'},
  {id:'rs_check',type:'if-else'},
  {id:'rs_nohit',type:'template-transform'},
  {id:'rs_merge',type:'variable-aggregator'},
 ]);
 const parsed=JSON.parse(r.text);
 assert.equal(parsed.nodes.length,g.nodes.length+4);
 assert.equal(parsed.edges.length,g.edges.length+5);
 assert.deepEqual(parsed.edges[0],g.edges[0]);
 assert.deepEqual(parsed.edges[1],{source:'retrieve',target:'rs_collect'});
 assert.deepEqual(parsed.edges[2],{source:'rs_merge',target:'answer'});
 assert.deepEqual(parsed.edges.slice(3),[
  {source:'rs_collect',target:'rs_check'},
  {source:'rs_check',source_handle:'has_result',target:'reply'},
  {source:'rs_check',source_handle:'false',target:'rs_nohit'},
  {source:'reply',target:'rs_merge'},
  {source:'rs_nohit',target:'rs_merge'},
 ]);
 const collect=nodeById(parsed,'rs_collect');
 assert.equal(collect.type,'code');
 assert.deepEqual(collect.config,{
  code_language:'python3',code:COLLECT_CODE,
  variables:[{variable:'documents',value_selector:['retrieve','result']}],
  outputs:{has_result:{type:'boolean'}},
 });
 assert.ok(collect.config.code.includes('isinstance(documents, list)'));
 assert.ok(collect.config.code.includes('raise ValueError("检索结果须为列表，不将异常当无命中。")'));
 const checkNode=nodeById(parsed,'rs_check');
 assert.equal(checkNode.type,'if-else');
 assert.deepEqual(checkNode.config,{cases:[{case_id:'has_result',logical_operator:'and',conditions:[
  {variable_selector:['rs_collect','has_result'],varType:'boolean',comparison_operator:'is',value:true},
 ]}]});
 const nohit=nodeById(parsed,'rs_nohit');
 assert.deepEqual(nohit,{id:'rs_nohit',type:'template-transform',config:{template:'抱歉，没有找到相关资料。',variables:[]}});
 const merge=nodeById(parsed,'rs_merge');
 assert.deepEqual(merge,{id:'rs_merge',type:'variable-aggregator',config:{
  variables:[['reply','text'],['rs_nohit','output']],output_type:'string',selection_mode:'first_available',
 }});
 assert.equal(nodeById(parsed,'answer').config.answer,'{{#rs_merge.output#}}');
 assert.deepEqual(nodeById(parsed,'reply'),g.nodes[2]);
 assert.deepEqual(nodeById(parsed,'start'),g.nodes[0]);
 const after=analyze(r.text);assert.equal(after.ok,true);assert.equal(after.candidates.length,0);assert.equal(after.blocked.length,0);
 const again=plan(r.text,c.key,'x');assert.equal(again.ok,false);assert.match(again.error,/不存在或不满足/);assert.equal('text' in again,false);
 const bySource=plan(g,'retrieve','按来源选择也可用');assert.equal(bySource.ok,true);
});

check(()=>{
 const g=baseGraph(end('done','reply','final_answer'));
 const a=analyze(g,'advanced-chat');
 assert.equal(a.ok,true);assert.equal(a.candidates.length,1);
 assert.equal(a.candidates[0].consumerType,'end');
 const r=plan(g,a.candidates[0].key,'无命中固定回复', 'advanced-chat');
 assert.equal(r.ok,true);assert.equal(r.consumerType,'end');
 const parsed=JSON.parse(r.text);
 const done=nodeById(parsed,'done');
 assert.deepEqual(done.config.outputs,[{variable:'final_answer',value_selector:['rs_merge','output']}]);
 assert.deepEqual(nodeById(parsed,'reply'),g.nodes[2]);
 assert.equal(nodeById(parsed,'done').config.outputs.length,1);
 assert.deepEqual(parsed.edges[2],{source:'rs_merge',target:'done'});
});

check(()=>{
 const tpl=template('tpl','reply');
 const done=end('after','tpl','answer_text');
 const g=baseGraph(tpl,{nodes:[done],edges:[edge('tpl','after')]});
 const a=analyze(g,'workflow');
 assert.equal(a.ok,true);assert.equal(a.candidates.length,1);
 const c=a.candidates[0];
 assert.equal(c.consumerType,'template-transform');assert.equal(c.consumerTemplate,'{{ text }}');
 const r=plan(g,c.key,'对不起，暂未查到资料。');
 assert.equal(r.ok,true);assert.equal(r.consumerType,'template-transform');
 assert.equal(r.consumerTemplate,'{{ text }}');
 assert.ok(r.warnings.length>0);assert.match(r.warnings[0],/仍会处理空结果回复/);
 const parsed=JSON.parse(r.text);
 const newTpl=nodeById(parsed,'tpl');
 assert.deepEqual(newTpl.config,{template:'{{ text }}',variables:[{variable:'text',value_selector:['rs_merge','output']}]});
 assert.deepEqual(nodeById(parsed,'after'),done);
 assert.deepEqual(parsed.edges[3],{source:'tpl',target:'after'});
 const customName=template('tpl','reply',{name:'answer_text',tpl:'{{  answer_text  }}'});
 const custom=baseGraph(customName);
 assert.equal(analyze(custom).candidates.length,1);
 const customPlan=plan(custom,'retrieve','ok');
 assert.equal(customPlan.ok,true);
 assert.deepEqual(nodeById(JSON.parse(customPlan.text),'tpl').config.variables,[{variable:'answer_text',value_selector:['rs_merge','output']}]);
 const complex=baseGraph(template('tpl','reply',{tpl:'前缀 {{ text }}'}));
 const ca=analyze(complex);assert.equal(ca.ok,true);assert.equal(ca.candidates.length,0);assert.match(ca.blocked[0].error,/简单原样转发/);
 assert.equal(plan(complex,'retrieve','x').ok,false);
});

check(()=>{
 const raw=[
  '{',
  '  "schema_version": 1,',
  '  "big": 123456789012345678901234567890,',
  '  "decimal": 1.2300,',
  '  "meta": {"nodes": [{"id": "nested", "type": "code", "config": {}}], "edges": "not root"},',
  '  "note": "line\\nquote\\"slash\\\\unicode\\u4e2d",',
  '  "nodes": [',
  '    {"id": "start", "type": "start", "config": {}},',
  '    {"id": "retrieve", "type": "knowledge-retrieval", "title": "检索\\"一", "config": {"query_variable_selector": ["start", "query"], "dataset_source": "node", "dataset_ids": ["D"], "top_k": 3, "score_threshold": null, "reranking_enable": false}},',
  '    {"id": "reply", "type": "llm", "title": "回答\\"二", "config": {"system_prompt": "依据资料\\n{{#context#}}", "context_variable_selector": ["retrieve", "result"], "max_tokens": 512}},',
  '    {"id": "answer", "type": "answer", "config": {"answer": "{{#reply.text#}}"}}',
  '  ],',
  '  "edges": [',
  '    {"source": "start", "source_handle": "source", "target": "retrieve"},',
  '    {"source": "retrieve", "source_handle": "source", "target": "reply", "keep": {"k": 1}},',
  '    {"source": "reply", "sourceHandle": "source", "target": "answer"}',
  '  ],',
  '  "extra": {"nodes": "not root", "edges": [{"source":"x"}]}',
  '}',
 ].join('\r\n');
 const a=analyzeRetrievalSplits(raw,'workflow');
 assert.equal(a.ok,true);assert.equal(a.candidates.length,1);
 const r=planRetrievalSplit(raw,{appType:'workflow',source:a.candidates[0].key,reply:'请补充具体信息。'});
 assert.equal(r.ok,true);
 assert.equal(r.text.split('\r\n').length,raw.split('\r\n').length);
 for(const keep of [
  '123456789012345678901234567890','"decimal": 1.2300',
  '"note": "line\\nquote\\"slash\\\\unicode\\u4e2d"',
  '"meta": {"nodes": [{"id": "nested", "type": "code", "config": {}}], "edges": "not root"}',
  '"extra": {"nodes": "not root", "edges": [{"source":"x"}]}',
  '"title": "检索\\"一"','"title": "回答\\"二"','"max_tokens": 512',
  '"target": "rs_collect", "keep": {"k": 1}',
  '"source": "rs_merge", "sourceHandle": "source", "target": "answer"',
  '"answer": "{{#rs_merge.output#}}"',
 ])assert.ok(r.text.includes(keep),keep);
 const parsed=JSON.parse(r.text);
 assert.deepEqual(parsed.edges[1],{source:'retrieve',source_handle:'source',target:'rs_collect',keep:{k:1}});
 assert.deepEqual(parsed.edges[2],{source:'rs_merge',sourceHandle:'source',target:'answer'});
 assert.deepEqual(parsed.meta,{nodes:[{id:'nested',type:'code',config:{}}],edges:'not root'});
 assert.deepEqual(nodeById(parsed,'reply'),{
  id:'reply',type:'llm',title:'回答"二',config:{system_prompt:'依据资料\n{{#context#}}',context_variable_selector:['retrieve','result'],max_tokens:512},
 });
});

check(()=>{
 const g=baseGraph(answer('answer','reply'));
 const badReply='a'.repeat(MAX_RETRIEVAL_REPLY_LENGTH+1);
 const cases=[
  ['',/1—500/],
  ['   ',/空白/],
  [badReply,/1—500/],
  ['a'.repeat(501),/1—500/],
  ['x\ny',/控制字符/],
  ['x\ty',/控制字符/],
  ['x\u0000y',/控制字符/],
  ['x\u007fy',/控制字符/],
  ['x\u0085y',/控制字符/],
  ['{{7*7}}',/花括号|模板/],
  ['{% raw %}',/花括号|模板/],
  ['${7*7}',/花括号|模板/],
  ['<%= 7 %>',/花括号|模板/],
  ['{x}',/花括号|模板/],
  ['\uD800',/代理项/],
  ['a\uD800b',/代理项/],
  ['\uD83D',/代理项/],
  ['\uDC00',/代理项/],
  ['\uDC00\uD800',/代理项/],
  ['\uD83Dx',/代理项/],
 ];
 for(const [reply,regex] of cases){
  const r=plan(g,'retrieve',reply);
  assert.equal(r.ok,false,JSON.stringify(reply));assert.match(r.error,regex);assert.equal('text' in r,false);
 }
 const max=plan(g,'retrieve','a'.repeat(MAX_RETRIEVAL_REPLY_LENGTH));
 assert.equal(max.ok,true);
 const pairReply=plan(g,'retrieve','有效\uD83D\uDE00表情');
 assert.equal(pairReply.ok,true);
 assert.equal(nodeById(JSON.parse(pairReply.text),'rs_nohit').config.template,'有效\uD83D\uDE00表情');
 const emoji='😀'.repeat(MAX_RETRIEVAL_REPLY_LENGTH);
 assert.equal(Array.from(emoji).length,500);
 const emojiPlan=plan(g,'retrieve',emoji);
 assert.equal(emojiPlan.ok,true);
 assert.equal(nodeById(JSON.parse(emojiPlan.text),'rs_nohit').config.template,emoji);
 assert.match(plan(g,'retrieve','😀'.repeat(MAX_RETRIEVAL_REPLY_LENGTH+1)).error,/1—500/);
 assert.match(planRetrievalSplit(text(g),{appType:'workflow',source:'retrieve',reply:7}).error,/参数不完整/);
 assert.match(planRetrievalSplit(text(g),null).error,/参数不完整/);
 assert.match(planRetrievalSplit(text(g),{}).error,/参数不完整/);
 assert.match(plan(g,'', 'x').error,/参数不完整/);
});

check(()=>{
 const g=baseGraph(answer('answer','reply'));
 const raw=text(g);
 const dupRoot=raw.replace('"schema_version": 1','"schema_version": 1, "schema_version": 1');
 assert.match(analyzeRetrievalSplits(dupRoot,'workflow').error,/重复键/);
 assert.match(planRetrievalSplit(dupRoot,{appType:'workflow',source:'retrieve',reply:'x'}).error,/重复键/);
 const dupNested=raw.replace('"answer": "{{#reply.text#}}"','"answer": "{{#reply.text#}}", "answer": "{{#reply.text#}}"');
 assert.match(analyzeRetrievalSplits(dupNested,'workflow').error,/重复键/);
 assert.equal(analyzeRetrievalSplits('{','workflow').ok,false);
 assert.ok(analyzeRetrievalSplits('{','workflow').error.length>0);
 assert.match(analyzeRetrievalSplits('[]','workflow').error,/JSON 对象/);
 assert.match(analyzeRetrievalSplits(text({...g,schema_version:2}),'workflow').error,/schema_version 1/);
 assert.match(analyzeRetrievalSplits(text({...g,schema_version:'1'}),'workflow').error,/schema_version 1/);
 assert.match(analyzeRetrievalSplits(text(g),'agent').error,/仅支持/);
 assert.match(plan(g,'retrieve','x','agent').error,/仅支持/);
 assert.match(analyzeRetrievalSplits('x'.repeat(MAX_RETRIEVAL_SPLIT_TEXT+1),'workflow').error,/超过本面板扫描上限/);
 assert.equal(analyzeRetrievalSplits('x'.repeat(MAX_RETRIEVAL_SPLIT_TEXT+1),'workflow').limited,true);
});

check(()=>{
 const g=baseGraph(answer('answer','reply'));
 const conflict={...g,edges:g.edges.map((e,i)=>i===1?{...e,source_handle:'source',sourceHandle:'other'}:e)};
 assert.match(analyze(conflict).error,/不一致|歧义/);
 const sameHandle={...g,edges:g.edges.map((e,i)=>i===1?{...e,source_handle:'source',sourceHandle:'source'}:e)};
 assert.equal(analyze(sameHandle).ok,true);
 const wrongTarget={...g,edges:g.edges.map((e,i)=>i===1?{...e,target_handle:'wrong'}:e)};
 assert.match(analyze(wrongTarget).error,/必须是 target/);
 const wrongType={...g,edges:g.edges.map((e,i)=>i===1?{...e,source_handle:7}:e)};
 assert.match(analyze(wrongType).error,/必须是字符串/);
 const dupEdge={...g,edges:[...g.edges,edge('retrieve','reply')]};
 assert.match(analyze(dupEdge).error,/重复边/);
 const unknown={...g,edges:[...g.edges,edge('start','ghost')]};
 assert.match(analyze(unknown).error,/不存在或非根层/);
 assert.equal(plan(unknown,'retrieve','x').ok,false);
 const dupNode={...g,nodes:[...g.nodes,code('answer')]};
 assert.match(analyze(dupNode).error,/节点 id 重复/);
 const badId={...g,nodes:g.nodes.map(n=>n.id==='reply'?{...n,id:'bad id'}:n)};
 assert.match(analyze(badId).error,/id 无效/);
 const badQuote={...g,nodes:g.nodes.map(n=>n.id==='reply'?{...n,id:'bad"id'}:n)};
 assert.match(analyze(badQuote).error,/id 无效/);
 const longId={...g,nodes:g.nodes.map(n=>n.id==='reply'?{...n,id:'r'.repeat(65)}:n)};
 assert.match(analyze(longId).error,/id 无效/);
 const terminalOut={...g,nodes:[...g.nodes,code('x')],edges:[...g.edges,edge('answer','x')]};
 assert.match(analyze(terminalOut).error,/终点.*出边/);
 const selfLoop={...g,nodes:[...g.nodes,code('x')],edges:[...g.edges,edge('x','x')]};
 assert.match(analyze(selfLoop).error,/有向环/);
 const cycle={...g,nodes:[...g.nodes,code('x'),code('y')],edges:[...g.edges,edge('x','y'),edge('y','x')]};
 assert.match(analyze(cycle).error,/有向环/);
 const iteration={...g,nodes:[...g.nodes,{id:'iter',type:'iteration',config:{nodes:[]}}]};
 assert.match(analyze(iteration).error,/容器/);
 const loop={...g,nodes:[...g.nodes,{id:'lp',type:'loop',config:{nodes:[]}}]};
 assert.match(analyze(loop).error,/容器/);
 const nested={...g,nodes:[...g.nodes,{id:'box',type:'code',config:{nodes:[]}}]};
 assert.match(analyze(nested).error,/容器|嵌套/);
 const badIf={...g,nodes:[...g.nodes,{id:'q',type:'if-else',config:{cases:[]}}]};
 assert.match(analyze(badIf).error,/分支声明无效/);
 const badNodesEntry={...g,nodes:[...g.nodes,7]};
 assert.match(analyze(badNodesEntry).error,/必须是对象/);
 const badEdgeEntry={...g,edges:[...g.edges,7]};
 assert.match(analyze(badEdgeEntry).error,/必须是对象/);
 assert.match(analyze({...g,nodes:[],edges:[]}).error,/非空数组/);
 assert.match(analyze({...g,edges:{}}).error,/必须是数组/);
 assert.match(analyze({...g,edges:[{source:'start',target:7}]}).error,/必须是字符串/);
 assert.match(plan(g,'ghost','x').error,/不存在或不满足/);
});

check(()=>{
 const g=baseGraph(answer('answer','reply'));
 const selectorElsewhere={...g,nodes:[...g.nodes,{id:'other',type:'template-transform',config:{template:'{{ x }}',variables:[{variable:'x',value_selector:['reply','text']}]}}]};
 const a1=analyze(selectorElsewhere);
 assert.equal(a1.ok,true);assert.equal(a1.candidates.length,0);assert.match(a1.blocked[0].error,/仍被其它位置使用/);
 assert.match(plan(selectorElsewhere,'retrieve','x').error,/仍被其它位置使用/);
 const interpolationElsewhere={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{...n.config,note:'{{#reply.text#}}'}}:n)};
 const a2=analyze(interpolationElsewhere);
 assert.equal(a2.candidates.length,0);assert.match(a2.blocked[0].error,/文字插值/);
 const jinjaElsewhere={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{...n.config,note:'{{ reply.text }}'}}:n)};
 assert.match(analyze(jinjaElsewhere).blocked[0].error,/文字插值/);
 const substringId={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{...n.config,note:'myreply.text 不是引用'}}:n)};
 assert.equal(analyze(substringId).candidates.length,1);
 const answerExtra={...g,nodes:g.nodes.map(n=>n.id==='answer'?{...n,config:{...n.config,extra:'{{#reply.text#}}'}}:n)};
 const a3=analyze(answerExtra);assert.equal(a3.candidates.length,0);assert.match(a3.blocked[0].error,/仍被其它位置使用/);
 const endExtra={...g,nodes:[...g.nodes],edges:g.edges};
 endExtra.nodes=endExtra.nodes.map(n=>n.id==='answer'?end('answer','reply','result'):n);
 endExtra.nodes.push({id:'other',type:'template-transform',config:{template:'{{ y }}',variables:[{variable:'y',value_selector:['reply','text']}]}});
 assert.equal(analyze(endExtra).candidates.length,0);
 const usageSelector={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{variables:[],extra:['reply','usage']}}:n)};
 const us=analyze(usageSelector);
 assert.equal(us.ok,true);assert.equal(us.candidates.length,0);assert.match(us.blocked[0].error,/仍被其它位置使用/);
 assert.match(us.blocked[0].error,/usage/);
 assert.match(plan(usageSelector,'retrieve','x').error,/仍被其它位置使用/);
 const usageInterpolation={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{variables:[],note:'{{#reply.usage#}}'}}:n)};
 const ui=analyze(usageInterpolation);
 assert.equal(ui.ok,true);assert.equal(ui.candidates.length,0);assert.match(ui.blocked[0].error,/文字插值/);
 assert.match(ui.blocked[0].error,/usage/);
 assert.match(plan(usageInterpolation,'retrieve','x').error,/文字插值/);
 const usageJinja={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{variables:[],note:'{{ reply.usage }}'}}:n)};
 assert.equal(analyze(usageJinja).candidates.length,0);
 const similarButOtherId={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{variables:[],note:'{{ myreply.usage }}'}}:n)};
 assert.equal(analyze(similarButOtherId).candidates.length,1);
});

check(()=>{
 const multiOut=baseGraph(answer('answer','reply'),{nodes:[code('x')],edges:[edge('retrieve','x')]});
 const a=analyze(multiOut);assert.equal(a.ok,true);assert.equal(a.candidates.length,0);assert.match(a.blocked[0].error,/多条出边/);
 const multiIn=baseGraph(answer('answer','reply'),{nodes:[code('x')],edges:[edge('x','reply')]});
 assert.match(analyze(multiIn).blocked[0].error,/多条入边/);
 const llmMultiOut=baseGraph(answer('answer','reply'),{nodes:[code('x')],edges:[edge('reply','x')]});
 assert.match(analyze(llmMultiOut).blocked[0].error,/出边不唯一/);
 const cMultiIn=baseGraph(answer('answer','reply'),{nodes:[code('x')],edges:[edge('x','answer')]});
 assert.match(analyze(cMultiIn).blocked[0].error,/多条入边/);
 const wrongSelector={...baseGraph(answer('answer','reply')),nodes:[start,retrieval('retrieve'),llm('reply','retrieve'),answer('answer','reply')]};
 wrongSelector.nodes[2].config.context_variable_selector=['retrieve','query'];
 assert.match(analyze(wrongSelector).blocked[0].error,/context_variable_selector/);
 wrongSelector.nodes[2].config.context_variable_selector=['retrieve','result','extra'];
 assert.match(analyze(wrongSelector).blocked[0].error,/context_variable_selector/);
 const unsupported=baseGraph(code('code'),{});
 const ua=analyze(unsupported);assert.equal(ua.candidates.length,0);assert.match(ua.blocked[0].error,/仅支持/);
 const wrongAnswer={...baseGraph(answer('answer','reply'))};
 wrongAnswer.nodes[3].config.answer='{{#reply.text#}} ';
 assert.match(analyze(wrongAnswer).blocked[0].error,/answer/);
 const wrongAnswerSource={...baseGraph(answer('answer','reply'))};
 wrongAnswerSource.nodes[3].config.answer='{{#other.text#}}';
 assert.match(analyze(wrongAnswerSource).blocked[0].error,/answer/);
 const twoOutputs={...baseGraph(end('done','reply'))};
 twoOutputs.nodes[3].config.outputs.push({variable:'second',value_selector:['reply','text']});
 assert.match(analyze(twoOutputs).blocked[0].error,/只有一个输出/);
 const wrongEndSelector={...baseGraph(end('done','reply'))};
 wrongEndSelector.nodes[3].config.outputs[0].value_selector=['reply','usage'];
 assert.match(analyze(wrongEndSelector).blocked[0].error,/value_selector/);
 const twoBindings=baseGraph(template('tpl','reply'));
 twoBindings.nodes[3].config.variables.push({variable:'other',value_selector:['reply','text']});
 assert.match(analyze(twoBindings).blocked[0].error,/只有一个变量绑定/);
 const badTemplateSelector=baseGraph(template('tpl','reply'));
 badTemplateSelector.nodes[3].config.variables[0].value_selector=['reply','usage'];
 assert.match(analyze(badTemplateSelector).blocked[0].error,/唯一绑定/);
 const badTemplateName=baseGraph(template('tpl','reply',{name:'bad name',tpl:'{{ bad name }}'}));
 assert.match(analyze(badTemplateName).blocked[0].error,/简单标识符/);
 const doubleTemplate=baseGraph(template('tpl','reply',{tpl:'{{ text }}{{ text }}'}));
 assert.match(analyze(doubleTemplate).blocked[0].error,/简单原样转发/);
 const unreachableUnrelated={schema_version:1,nodes:[start,retrieval('retrieve'),code('c')],edges:[edge('start','retrieve'),edge('retrieve','c')]};
 const ua2=analyze(unreachableUnrelated);assert.equal(ua2.ok,true);assert.equal(ua2.candidates.length,0);assert.equal(ua2.blocked.length,0);assert.equal(ua2.relevant,false);
 const noRetrieval={schema_version:1,nodes:[start,llm('reply','start'),answer('answer','reply')],edges:[edge('start','reply'),edge('reply','answer')]};
 const na=analyze(noRetrieval);assert.equal(na.ok,true);assert.equal(na.candidates.length,0);assert.equal(na.blocked.length,0);assert.equal(na.relevant,false);
 const noOut={
  schema_version:1,
  nodes:[start,retrieval('retrieve'),llm('reply','retrieve')],
  edges:[edge('start','retrieve'),edge('retrieve','reply')],
 };
 const nx=analyze(noOut);assert.equal(nx.candidates.length,0);assert.ok(nx.blocked.length>0);
});

check(()=>{
 const g={
  schema_version:1,
  nodes:[start,retrieval('r1'),llm('l1','r1'),answer('a1','l1'),retrieval('r2'),llm('l2','r2'),end('a2','l2')],
  edges:[edge('start','r1'),edge('r1','l1'),edge('l1','a1'),edge('start','r2'),edge('r2','l2'),edge('l2','a2')],
 };
 const a=analyze(g);assert.equal(a.ok,true);assert.equal(a.candidates.length,2);
 assert.deepEqual(a.candidates.map(c=>c.source),['r1','r2']);
 const first=plan(g,a.candidates[0].key,'第一分支无结果');
 assert.equal(first.ok,true);
 const mid=analyze(first.text);assert.equal(mid.ok,true);assert.equal(mid.candidates.length,1);assert.equal(mid.candidates[0].source,'r2');
 const second=plan(first.text,mid.candidates[0].key,'第二分支无结果');
 assert.equal(second.ok,true);
 const parsed=JSON.parse(second.text);
 assert.deepEqual(['rs_collect','rs_check','rs_nohit','rs_merge'].map(id=>nodeById(parsed,id)?.id),['rs_collect','rs_check','rs_nohit','rs_merge']);
 assert.ok(nodeById(parsed,'rs_collect_2'));assert.ok(nodeById(parsed,'rs_check_2'));assert.ok(nodeById(parsed,'rs_nohit_2'));assert.ok(nodeById(parsed,'rs_merge_2'));
 assert.equal(nodeById(parsed,'rs_collect_2').config.variables[0].value_selector[0],'r2');
 assert.equal(nodeById(parsed,'rs_merge_2').config.variables[0][0],'l2');
 assert.equal(nodeById(parsed,'a2').config.outputs[0].value_selector[0],'rs_merge_2');
 const repeat=plan(first.text,mid.candidates[0].key,'第二分支无结果');
 assert.equal(repeat.ok,true);assert.equal(repeat.text,second.text);
 const collide={
  ...g,
  nodes:[...g.nodes,code('rs_collect'),code('rs_check'),code('rs_merge')],
  edges:g.edges,
 };
 const ca=analyze(collide);assert.equal(ca.candidates.length,2);
 const cp=plan(collide,ca.candidates[0].key,'碰撞测试');
 assert.equal(cp.ok,true);
 const cparsed=JSON.parse(cp.text);
 assert.ok(nodeById(cparsed,'rs_collect_2'));assert.ok(nodeById(cparsed,'rs_check_2'));assert.ok(nodeById(cparsed,'rs_nohit'));assert.ok(nodeById(cparsed,'rs_merge_2'));
 const cpr=plan(collide,ca.candidates[0].key,'碰撞测试');assert.equal(cpr.text,cp.text);
});

check(()=>{
 const g=baseGraph(answer('answer','reply'));
 const withStart=(mutate)=>({...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:mutate({...n.config})}:n)});
 const danglingSelector=withStart(c=>{c.dangling=['rs_merge','output'];return c});
 const ds=analyze(danglingSelector);assert.equal(ds.ok,true);assert.equal(ds.candidates.length,1);
 const dsp=plan(danglingSelector,ds.candidates[0].key,'悬空选择器反例');
 assert.equal(dsp.ok,true);
 const dparsed=JSON.parse(dsp.text);
 assert.equal(nodeById(dparsed,'rs_merge'),undefined);
 assert.ok(nodeById(dparsed,'rs_merge_2'));
 assert.equal(nodeById(dparsed,'answer').config.answer,'{{#rs_merge_2.output#}}');
 assert.deepEqual(nodeById(dparsed,'start').config.dangling,['rs_merge','output']);
 assert.deepEqual(nodeById(dparsed,'rs_merge_2').config.variables,[['reply','text'],['rs_nohit','output']]);
 const danglingInterpolation=withStart(c=>{c.note='{{#rs_merge.output#}}';return c});
 const di=analyze(danglingInterpolation);assert.equal(di.candidates.length,1);
 const dip=plan(danglingInterpolation,di.candidates[0].key,'悬空插值反例');
 assert.equal(dip.ok,true);
 const diparsed=JSON.parse(dip.text);
 assert.equal(nodeById(diparsed,'rs_merge'),undefined);
 assert.ok(nodeById(diparsed,'rs_merge_2'));
 assert.equal(nodeById(diparsed,'answer').config.answer,'{{#rs_merge_2.output#}}');
 assert.equal(nodeById(diparsed,'start').config.note,'{{#rs_merge.output#}}');
 const allBaseRefs=withStart(c=>{c.notes=['rs_collect','rs_check','rs_nohit','rs_merge'];return c});
 const abp=plan(allBaseRefs,'retrieve','四个基础名保留');
 assert.equal(abp.ok,true);
 const abparsed=JSON.parse(abp.text);
 for(const base of ['rs_collect','rs_check','rs_nohit','rs_merge'])assert.equal(nodeById(abparsed,base),undefined,base);
 assert.ok(nodeById(abparsed,'rs_collect_2'));assert.ok(nodeById(abparsed,'rs_check_2'));
 assert.ok(nodeById(abparsed,'rs_nohit_2'));assert.ok(nodeById(abparsed,'rs_merge_2'));
 const keyRef={...g,nodes:g.nodes.map(n=>n.id==='start'?{...n,config:{variables:[],rs_collect:true}}:n)};
 const kp=plan(keyRef,'retrieve','键名保留');
 assert.equal(kp.ok,true);
 const kparsed=JSON.parse(kp.text);
 assert.equal(nodeById(kparsed,'rs_collect'),undefined);assert.ok(nodeById(kparsed,'rs_collect_2'));
 const suffixGraph=baseGraph(answer('answer','reply'),{nodes:[code('rs_merge')]});
 suffixGraph.nodes=suffixGraph.nodes.map(n=>n.id==='start'?{...n,config:{variables:[],note:'{{#rs_merge_2.output#}}'}}:n);
 const suffixRaw=text(suffixGraph).replace('{{#rs_merge_2.output#}}','{{#\\u0072s_merge_2.output#}}');
 const sr=planRetrievalSplit(suffixRaw,{appType:'workflow',source:'retrieve',reply:'后缀与转义保留'});
 assert.equal(sr.ok,true);
 assert.ok(sr.text.includes('{{#\\u0072s_merge_2.output#}}'));
 const srparsed=JSON.parse(sr.text);
 assert.equal(nodeById(srparsed,'rs_merge_2'),undefined);
 assert.ok(nodeById(srparsed,'rs_merge_3'));
 assert.equal(nodeById(srparsed,'answer').config.answer,'{{#rs_merge_3.output#}}');
 assert.equal(nodeById(srparsed,'start').config.note,'{{#rs_merge_2.output#}}');
 const srp=planRetrievalSplit(suffixRaw,{appType:'workflow',source:'retrieve',reply:'后缀与转义保留'});
 assert.equal(srp.text,sr.text);
});

check(()=>{
 const tooManyNodes={schema_version:1,nodes:Array.from({length:501},(_,i)=>({id:'n'+i,type:'code',config:{}})),edges:[]};
 const a=analyze(tooManyNodes);assert.equal(a.ok,false);assert.equal(a.limited,true);assert.match(a.error,/500/);
 const tooManyEdges={schema_version:1,nodes:[start,end('done','start')],edges:Array.from({length:2001},()=>edge('start','done'))};
 const b=analyze(tooManyEdges);assert.equal(b.ok,false);assert.equal(b.limited,true);assert.match(b.error,/2000/);
 const manyCases=Array.from({length:20},(_,i)=>({case_id:'c'+i,logical_operator:'and',conditions:[]}));
 const manyIf=Array.from({length:101},(_,i)=>({id:'q'+i,type:'if-else',config:{cases:manyCases}}));
 const c=analyze({schema_version:1,nodes:[start,...manyIf],edges:[]});
 assert.equal(c.ok,false);assert.equal(c.limited,true);assert.match(c.error,/2000/);
});

check(()=>{
 const trimGraph=(tpl,name='msg')=>baseGraph(template('tpl','reply',{name,tpl}));
 for(const tpl of ['{{msg|trim}}','{{ msg | trim }}','{{\tmsg\t|\ttrim\t}}']){
  const g=trimGraph(tpl);
  const a=analyze(g);assert.equal(a.ok,true,tpl);assert.equal(a.candidates.length,1,tpl);
  const c=a.candidates[0];
  assert.equal(c.consumerType,'template-transform');
  assert.equal(c.consumerTemplate,tpl);
  assert.equal(c.consumerTrim,true);
  const r=plan(g,c.key,'未找到资料');
  assert.equal(r.ok,true,tpl);
  assert.equal(r.consumerTemplate,tpl);
  assert.equal(r.consumerTrim,true);
  assert.ok(r.warnings.length>0);
  assert.match(r.warnings[0],/trim/);
  assert.match(r.warnings[0],/两支/);
  assert.match(r.warnings[0],/首尾/);
  const parsed=JSON.parse(r.text);
  assert.deepEqual(nodeById(parsed,'tpl').config,{template:tpl,variables:[{variable:'msg',value_selector:['rs_merge','output']}]});
 }
 const internal=trimGraph('{{ msg | trim }}');
 const ir=plan(internal,'retrieve','前\u3000后 中间空白');
 assert.equal(ir.ok,true);
 assert.equal(nodeById(JSON.parse(ir.text),'rs_nohit').config.template,'前\u3000后 中间空白');
 const badTemplates=[
  ' {{ msg | trim }}','{{ msg | trim }} ','\n{{ msg | trim }}','{{ msg | trim }}\n',
  '{{ msg | trim }}{{ msg | trim }}','{{ msg | trim }}{{ msg }}','前缀{{ msg | trim }}',
  '{{ msg | trim() }}','{{ msg | trim(1) }}','{{ msg | upper }}','{{ msg | trim | upper }}',
  '{{ msg | lower }}','{% if msg %}{{ msg | trim }}{% endif %}','{{ msg | TRIM }}',
  '{{\nmsg | trim\n}}','{{ msg | trim -}}','{{ msg || trim }}','{{ other | trim }}','{{ text | trim }}',
 ];
 for(const tpl of badTemplates){
  const g=trimGraph(tpl);
  const a=analyze(g);
  assert.equal(a.ok,true,tpl);assert.equal(a.candidates.length,0,tpl);
  assert.ok(a.blocked.length>0,tpl);assert.match(a.blocked[0].error,/简单原样转发/,tpl);
  assert.equal(plan(g,'retrieve','x').ok,false,tpl);
 }
 const g=trimGraph('{{ msg | trim }}');
 const badReplies=[
  ' 未命中','未命中 ','\u3000未命中','未命中\u3000','\u0085未命中','未命中\u0085',
  '\ufeff未命中','未命中\ufeff','\u00a0未命中','未命中\u00a0','\u1680未命中',
  '\u2000未命中','\u200a未命中','\u2028未命中','\u2029未命中','\u202f未命中','\u205f未命中','\u001c未命中',
 ];
 for(const reply of badReplies){
  const r=plan(g,'retrieve',reply);
  assert.equal(r.ok,false,JSON.stringify(reply));
  assert.match(r.error,/空白/,JSON.stringify(reply));
  assert.equal('text' in r,false);
 }
 const pt=baseGraph(template('tpl','reply'));
 const pr=plan(pt,'retrieve','\u3000保留 首尾\u3000');
 assert.equal(pr.ok,true);
 assert.equal(nodeById(JSON.parse(pr.text),'rs_nohit').config.template,'\u3000保留 首尾\u3000');
 const outside=baseGraph(template('tpl','reply',{tpl:' {{ text }} '}));
 assert.equal(analyze(outside).candidates.length,0);
 assert.match(analyze(outside).blocked[0].error,/简单原样转发/);
 const pure=baseGraph(template('tpl','reply',{tpl:'{{\ttext\t}}'}));
 assert.equal(analyze(pure).candidates.length,1);
 assert.equal(analyze(pure).candidates[0].consumerTrim,false);
});

console.log(JSON.stringify({passed,failed:0}));
