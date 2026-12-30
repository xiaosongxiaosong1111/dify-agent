const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {analyzeAggregationChains,planAggregationChain,MAX_AGGREGATION_CANDIDATES}=require('../src/aggregationChain.ts');
const {MISSING_BRANCH_MAX_TEXT}=require('../src/missingBranch.ts');
let passed=0;
function check(fn){fn();passed++}
const text=p=>typeof p==='string'?p:JSON.stringify(p,null,2);
const analyze=(p,appType)=>analyzeAggregationChains(text(p),appType);
const plan=(p,source,orphan,appType)=>planAggregationChain(text(p),{source,orphan,appType});
const start=(id='start')=>({id,type:'start',config:{}});
const code=id=>({id,type:'code',title:id+'节点',config:{outputs:{output:{type:'boolean'}}}});
const gate=()=>({id:'gate',type:'if-else',title:'条件',config:{cases:[{case_id:'yes',conditions:[]},{case_id:'no',conditions:[]}]}});
const agg=(id,variables,extra={})=>({id,type:'variable-aggregator',title:id+'聚合',config:{variables,output_type:'boolean',selection_mode:'first_available',...extra}});
const assigner=id=>({id,type:'assigner',title:id+'赋值',config:{items:[{variable_selector:['B','output'],variable:'out'}]}});
const answer=()=>({id:'answer',type:'answer',title:'回复',config:{}});
const edge=(source,target,handle='source')=>({source,source_handle:handle,target});
const baseState=()=>({
 schema_version:1,
 nodes:[start(),gate(),code('c1'),code('c2'),agg('A',[['c1','output'],['c2','output']]),agg('B',[['c1','output'],['c2','output']]),assigner('C'),answer()],
 edges:[
  edge('start','gate'),
  edge('gate','c1','yes'),
  edge('gate','c2','no'),
  edge('c1','A'),
  edge('c2','A'),
  edge('A','C'),
  edge('B','C'),
  edge('C','answer'),
 ],
});
const nodeOf=(p,id)=>p.nodes.find(node=>node.id===id);
const edgeOf=(p,source)=>p.edges.find(item=>item.source===source);

check(()=>{
 const state=baseState();
 const a=analyze(state);
 assert.equal(a.ok,true);
 assert.equal(a.entry,'start');
 assert.equal(a.chains.length,1);
 const c=a.chains[0];
 assert.equal(c.source,'A');assert.equal(c.orphan,'B');assert.equal(c.target,'C');
 assert.equal(c.actionable,true);assert.deepEqual(c.reasons,[]);
 assert.equal(c.oldPathText,'A → C');
 assert.equal(c.newPathText,'A → B → C');
 assert.equal(c.selectionModeLabel,'first_available');
 assert.equal(c.outputTypeLabel,'boolean');
 assert.match(c.coverageNote,/每条路径/);
 assert.match(c.coverageNote,/线性遍历/);
 assert.deepEqual(c.orphanCandidates.map(item=>[item.index,item.node,item.field,item.label,item.kind]),[
  [1,'c1','output','c1.output','node'],
  [2,'c2','output','c2.output','node'],
 ]);
 const r=plan(state,'A','B');
 assert.equal(r.ok,true);
 const parsed=JSON.parse(r.text);
 assert.equal(parsed.edges.length,state.edges.length);
 const idxA=state.edges.findIndex(item=>item.source==='A');
 const idxB=state.edges.findIndex(item=>item.source==='B');
 assert.equal(parsed.edges[idxA].target,'B');
 assert.equal(parsed.edges[idxA].source_handle,'source');
 assert.deepEqual(parsed.edges[idxB],state.edges[idxB]);
 for(let i=0;i<state.edges.length;i++)if(i!==idxA)assert.deepEqual(parsed.edges[i],state.edges[i]);
 assert.deepEqual(parsed.nodes,state.nodes);
 assert.equal(r.preview.source,'A');assert.equal(r.preview.orphan,'B');assert.equal(r.preview.target,'C');
 assert.equal(r.preview.actionable,true);
 // Only the A->C edge object's target 原文 changes; assert the complete expected text.
 const beforeText=text(state);
 const oldEdge=[
  '    {',
  '      "source": "A",',
  '      "source_handle": "source",',
  '      "target": "C"',
  '    }',
 ].join('\n');
 const newEdge=[
  '    {',
  '      "source": "A",',
  '      "source_handle": "source",',
  '      "target": "B"',
  '    }',
 ].join('\n');
 assert.equal(beforeText.split(oldEdge).length-1,1);
 assert.equal(r.text,beforeText.replace(oldEdge,newEdge));
});

check(()=>{
 const p=baseState();
 p.edges=p.edges.map(item=>item.source==='gate'?item:{source:item.source,target:item.target});
 const a=analyze(p);
 assert.equal(a.ok,true);assert.equal(a.chains.length,1);assert.equal(a.chains[0].actionable,true);
 const r=plan(p,'A','B');
 assert.equal(r.ok,true);
 assert.equal(JSON.parse(r.text).edges.find(item=>item.source==='A').target,'B');
});

check(()=>{
 const bad=mutate=>{const p=baseState();mutate(p);return analyze(p)};
 assert.match(analyzeAggregationChains(JSON.stringify({...baseState(),schema_version:2})).error,/schema_version=1/);
 assert.match(analyzeAggregationChains(JSON.stringify({...baseState(),schema_version:'1'})).error,/schema_version=1/);
 let p=baseState();p.nodes[2]={id:'c1',type:'iteration',config:{nodes:[]}};
 assert.match(analyze(p).error,/容器/);
 p=baseState();p.nodes[2]={id:'c1',type:'code',config:{nodes:[]}};
 assert.match(analyze(p).error,/容器/);
 p=baseState();p.nodes[2].id='bad id';
 assert.match(analyze(p).error,/节点 ID 不合法/);
 p=baseState();p.nodes[2].id='x'.repeat(41);
 assert.match(analyze(p).error,/节点 ID 不合法/);
 p=baseState();p.nodes.push(code('c1'));
 assert.match(analyze(p).error,/节点 id 重复/);
 p=baseState();p.edges.push(edge('c1','A'));
 assert.match(analyze(p).error,/重复边/);
 p=baseState();p.edges.push(edge('c1','ghost'));
 assert.match(analyze(p).error,/不存在或非根层/);
 p=baseState();edgeOf(p,'A').sourceHandle='other';
 assert.match(analyze(p).error,/歧义|不一致/);
 p=baseState();edgeOf(p,'A').target_handle='target';edgeOf(p,'A').targetHandle='other';
 assert.match(analyze(p).error,/歧义|不一致/);
 p=baseState();edgeOf(p,'A').target_handle='wrong';
 assert.match(analyze(p).error,/必须是 target/);
 p=baseState();p.nodes[0].type='code';
 assert.match(analyze(p).error,/入口/);
 p=baseState();p.nodes.push(start('start2'));
 assert.match(analyze(p).error,/入口/);
 p=baseState();p.edges.push(edge('C','A'));
 assert.match(analyze(p).error,/有向环/);
 assert.match(plan(p,'A','B').error,/有向环/);
 assert.match(analyzeAggregationChains(text(baseState()),'agent').error,/仅支持/);
 assert.match(planAggregationChain(text(baseState()),{source:'A',orphan:'B',appType:'agent'}).error,/仅支持/);
 const duplicateKey=text(baseState()).replace('"schema_version": 1','"schema_version": 1, "schema_version": 1');
 assert.match(analyzeAggregationChains(duplicateKey).error,/重复键/);
 assert.match(analyzeAggregationChains('{').error,/不是有效 JSON/);
 assert.match(analyzeAggregationChains('[]').error,/顶层必须是 JSON 对象/);
 assert.match(analyzeAggregationChains('{"schema_version":1,"nodes":[],"edges":[]}').error,/非空数组/);
 assert.match(analyzeAggregationChains('{"schema_version":1,"nodes":[{"id":"start","type":"start"}],"edges":{}}').error,/必须是数组/);
 assert.match(analyzeAggregationChains('{"schema_version":1,"nodes":[1],"edges":[]}').error,/必须是对象/);
 assert.match(analyzeAggregationChains('{"schema_version":1,"nodes":[{"id":"a","type":""}],"edges":[]}').error,/类型无效/);
 assert.match(planAggregationChain(text(baseState()),{}).error,/参数不完整/);
 assert.match(planAggregationChain(text(baseState()),null).error,/参数不完整/);
 assert.equal(bad(()=>{}).ok,true);
});

check(()=>{
 const tooManyNodes={schema_version:1,nodes:Array.from({length:501},(_,i)=>({id:'n'+i,type:'code',config:{}})),edges:[]};
 const a=analyzeAggregationChains(text(tooManyNodes));
 assert.equal(a.ok,false);assert.equal(a.limited,true);assert.match(a.error,/500/);
 assert.match(planAggregationChain(text(tooManyNodes),{source:'A',orphan:'B'}).error,/500/);
 const tooManyEdges={schema_version:1,nodes:[start(),{id:'end',type:'end',config:{}}],edges:Array.from({length:2001},()=>edge('start','end'))};
 const b=analyzeAggregationChains(text(tooManyEdges));
 assert.equal(b.ok,false);assert.equal(b.limited,true);assert.match(b.error,/2000/);
 const tooLong='x'.repeat(MISSING_BRANCH_MAX_TEXT+1);
 const c=analyzeAggregationChains(tooLong);
 assert.equal(c.ok,false);assert.equal(c.limited,true);assert.match(c.error,/超过本面板扫描上限/);
});

check(()=>{
 let p=baseState();nodeOf(p,'B').config.selection_mode='last_available';
 let c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/first_available/.test(reason)));
 assert.match(c.suggestion,/不会自动删除/);
 assert.deepEqual(c.orphanCandidates,[]);
 assert.match(plan(p,'A','B').error,/不可写入/);
 p=baseState();nodeOf(p,'B').config.variables=[['c1','output'],['c1','output']];
 c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/第 2 个候选/.test(reason)&&/重复/.test(reason)));
 assert.equal(MAX_AGGREGATION_CANDIDATES,12);
 p=baseState();nodeOf(p,'B').config.variables=Array.from({length:13},(_,i)=>['c1','f'+i]);
 c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/13 项/.test(reason)&&/1—12/.test(reason)));
 p=baseState();nodeOf(p,'B').config.variables=[];
 c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/0 项/.test(reason)&&/1—12/.test(reason)));
 p=baseState();delete nodeOf(p,'B').config.variables;
 c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/缺少 variables/.test(reason)));
 p=baseState();nodeOf(p,'B').config.variables=[['c1',{secret:'MARKER'}],['c2','output']];
 c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 let joined=c.reasons.join(' ');
 assert.match(joined,/第 1 个候选.*格式无效/);
 assert.equal(joined.includes('MARKER'),false);
 assert.equal(joined.includes('secret'),false);
 p=baseState();nodeOf(p,'B').config.variables=[['bad id','output']];
 c=analyze(p).chains[0];
 joined=c.reasons.join(' ');
 assert.match(joined,/第 1 个候选.*节点 ID 不合法/);
 assert.equal(joined.includes('bad id'),false);
 p=baseState();nodeOf(p,'B').config.variables=[['ghost','output'],['c2','output']];
 c=analyze(p).chains[0];
 joined=c.reasons.join(' ');
 assert.match(joined,/第 1 个候选.*不存在或不是根层节点/);
 assert.equal(joined.includes('ghost'),false);
 p=baseState();nodeOf(p,'B').config.variables=[['B','output'],['c2','output']];
 c=analyze(p).chains[0];
 assert.ok(c.reasons.some(reason=>/第 1 个候选.*自身/.test(reason)));
 p=baseState();p.nodes.push(code('island'));nodeOf(p,'B').config.variables=[['island','output'],['c2','output']];
 c=analyze(p).chains[0];
 assert.ok(c.reasons.some(reason=>/第 1 个候选.*不可达/.test(reason)));
 p=baseState();p.nodes.push(code('side'));p.edges.push(edge('gate','side','extra'));p.edges.push(edge('side','answer'));
 nodeOf(p,'B').config.variables=[['side','output'],['c1','output'],['c2','output']];
 c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/第 1 个候选.*上游/.test(reason)));
 assert.equal(c.reasons.some(reason=>/不经过任何 B 候选生产者/.test(reason)),false);
 p=baseState();nodeOf(p,'B').config.variables=[['sys','query'],['c1','output'],['c2','output']];
 c=analyze(p).chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/第 1 个候选.*sys\.query/.test(reason)));
 const a=analyze(p,'advanced-chat');
 c=a.chains[0];
 assert.equal(c.actionable,true);
 assert.equal(c.orphanCandidates[0].label,'sys.query');
 assert.equal(c.orphanCandidates[0].kind,'sys');
 assert.equal(plan(p,'A','B','advanced-chat').ok,true);
});

check(()=>{
 const p=baseState();
 p.nodes[1].config.cases.push({case_id:'fallback',conditions:[]});
 p.edges.push(edge('gate','A','fallback'));
 const a=analyze(p);
 assert.equal(a.ok,true);assert.equal(a.chains.length,1);
 const c=a.chains[0];
 assert.equal(c.actionable,false);
 assert.ok(c.reasons.some(reason=>/路径不经过任何 B 候选生产者/.test(reason)&&/start → gate → A/.test(reason)));
 assert.match(c.coverageNote,/未覆盖/);
 assert.match(c.suggestion,/不会自动删除/);
 assert.match(plan(p,'A','B').error,/不可写入/);
});

check(()=>{
 let p=baseState();p.nodes.push(code('x'));p.edges.push(edge('x','B'));
 assert.equal(analyze(p).ok,true);assert.equal(analyze(p).chains.length,0);
 assert.match(plan(p,'A','B').error,/未找到匹配/);
 p=baseState();p.edges.push(edge('A','answer'));
 assert.equal(analyze(p).chains.length,0);
 p=baseState();p.nodes.push(code('x'));p.edges.push(edge('x','C'));
 assert.equal(analyze(p).chains.length,0);
 p=baseState();p.edges.push(edge('B','answer'));
 assert.equal(analyze(p).chains.length,0);
 p=baseState();p.edges=p.edges.filter(item=>!(item.source==='C'&&item.target==='answer'));
 assert.equal(analyze(p).chains.length,0);
 p=baseState();p.edges=p.edges.filter(item=>!(item.source==='start'&&item.target==='gate'));
 assert.equal(analyze(p).ok,true);assert.equal(analyze(p).chains.length,0);
 p=baseState();edgeOf(p,'A').source_handle='other';
 assert.match(analyze(p).error,/只能使用 source 出口/);
 p=baseState();nodeOf(p,'C').type='template-transform';nodeOf(p,'C').config={};
 assert.equal(analyze(p).chains.length,1);assert.equal(analyze(p).chains[0].actionable,true);
 assert.equal(plan(p,'A','B').ok,true);
 p=baseState();p.nodes=p.nodes.filter(node=>node.id!=='answer');nodeOf(p,'C').type='answer';p.edges=p.edges.filter(item=>item.source!=='C');
 assert.equal(analyze(p).chains.length,1);assert.equal(analyze(p).chains[0].actionable,true);
});

check(()=>{
 const raw=[
  '{',
  '  "schema_version": 1,',
  '  "big": 123456789012345678901234567890,',
  '  "decimal": 1.2300,',
  '  "meta": {"edges": [{"nested": true}], "note": "line\\nquote\\"slash\\\\unicode\\u4e2d"},',
  '  "nodes": [',
  '    {"id": "start", "type": "start", "config": {}},',
  '    {"id": "gate", "type": "if-else", "title": "条件\\"一", "config": {"cases": [{"case_id": "yes"}, {"case_id": "no"}]}},',
  '    {"id": "c1", "type": "code", "config": {}},',
  '    {"id": "c2", "type": "code", "config": {}},',
  '    {"id": "A", "type": "variable-aggregator", "title": "聚合\\nA", "config": {"variables": [["c1", "output"], ["c2", "output"]], "output_type": "boolean", "selection_mode": "first_available"}},',
  '    {"id": "B", "type": "variable-aggregator", "title": "无入边\\u805A\\u5408", "config": {"variables": [["c1", "output"], ["c2", "output"]], "output_type": "boolean", "selection_mode": "first_available"}},',
  '    {"id": "C", "type": "assigner", "title": "读取B", "config": {"items": [{"variable_selector": ["B", "output"]}]}},',
  '    {"id": "end", "type": "end", "config": {}}',
  '  ],',
  '  "edges": [',
  '    {"source": "start", "source_handle": "source", "target": "gate"},',
  '    {"source": "gate", "source_handle": "yes", "target": "c1"},',
  '    {"source": "gate", "source_handle": "no", "target": "c2"},',
  '    {"source": "c1", "source_handle": "source", "target": "A"},',
  '    {"source": "c2", "source_handle": "source", "target": "A"},',
  '    {"source": "A", "source_handle": "source", "target":"C", "unknown_edge_field": {"k": 1}},',
  '    {"source": "B", "source_handle": "source", "target": "C"},',
  '    {"source": "C", "source_handle": "source", "target": "end"}',
  '  ],',
  '  "extra": {"edges": "not root"}',
  '}',
 ].join('\r\n');
 const a=analyzeAggregationChains(raw);
 assert.equal(a.ok,true);assert.equal(a.chains.length,1);assert.equal(a.chains[0].actionable,true);
 assert.equal(a.chains[0].orphanTitle,'无入边聚合');
 const r=planAggregationChain(raw,{source:'A',orphan:'B'});
 assert.equal(r.ok,true);
 const marker='"target":"C"';
 assert.equal(raw.split(marker).length-1,1);
 const expected=raw.replace(marker,'"target":"B"');
 assert.equal(r.text,expected);
 assert.equal(r.text.split('\r\n').length,raw.split('\r\n').length);
 assert.ok(r.text.includes('123456789012345678901234567890'));
 assert.ok(r.text.includes('"decimal": 1.2300'));
 assert.ok(r.text.includes('"note": "line\\nquote\\"slash\\\\unicode\\u4e2d"'));
 assert.ok(r.text.includes('"edges": [{"nested": true}]'));
 assert.ok(r.text.includes('"extra": {"edges": "not root"}'));
 assert.ok(r.text.includes('"unknown_edge_field": {"k": 1}'));
 const parsed=JSON.parse(r.text);
 assert.equal(parsed.edges[5].target,'B');
 assert.equal(parsed.edges[6].target,'C');
 assert.deepEqual(parsed.nodes,JSON.parse(raw).nodes);
 assert.equal(r.preview.oldPathText,'A → C');
 assert.equal(r.preview.newPathText,'A → B → C');
});

check(()=>{
 // A Unicode-escaped target 原文 is refused instead of being silently rewritten.
 const base=text(baseState());
 const marker='"source": "A",\n      "source_handle": "source",\n      "target": "C"';
 assert.equal(base.split(marker).length-1,1);
 const raw=base.replace(marker,'"source": "A",\n      "source_handle": "source",\n      "target": "\\u0043"');
 assert.ok(raw.includes('"target": "\\u0043"'));
 const a=analyzeAggregationChains(raw);
 assert.equal(a.ok,true);assert.equal(a.chains.length,1);
 assert.equal(a.chains[0].actionable,true);assert.equal(a.chains[0].target,'C');
 const refused=planAggregationChain(raw,{source:'A',orphan:'B'});
 assert.equal(refused.ok,false);
 assert.match(refused.error,/原文与解析结果不一致/);
 assert.equal('text' in refused,false);
 assert.match(planAggregationChain(raw,{source:'A',orphan:'B'}).error,/未修改/);
});

check(()=>{
 const source=fs.readFileSync(path.join(__dirname,'../src/AggregationChainPanel.tsx'),'utf8');
 // Selector defaults to unselected, keys options by A+B, and resets on stamp changes.
 assert.ok(source.includes('请选择一个聚合串接'));
 assert.ok(source.includes("const keyOf=(candidate:{source:string;orphan:string})=>JSON.stringify([candidate.source,candidate.orphan])"));
 assert.ok(source.includes("value={active&&candidate?active.key:''}"));
 assert.ok(source.includes('useEffect(()=>{setSelection(null);setError(\'\')},[stamp])'));
 assert.ok(source.includes('analysis.chains.length===0'));
 // Explicit confirmation is required before onAdopt; cancel/blocked paths never write.
 const adoptIndex=source.indexOf('const adopt=');
 const onAdoptIndex=source.indexOf('onAdopt({taskId',adoptIndex);
 assert.ok(adoptIndex>=0&&onAdoptIndex>adoptIndex);
 assert.ok(source.slice(adoptIndex,onAdoptIndex).includes('!active.confirmed'));
 assert.ok(source.includes('type="checkbox"'));
 assert.ok(source.includes('{candidate.actionable&&<label className="repair-ack">'));
 assert.ok(source.includes('取消'));
 assert.ok(source.includes('first_available'));
 assert.ok(source.includes('false、0、空字符串'));
 assert.ok(source.includes('后台静态检查'));
 assert.ok(source.includes('校正')||source.includes('纠正建议'));
 assert.equal(/\b(fetch|XMLHttpRequest|WebSocket)\b/.test(source),false);
});

console.log(JSON.stringify({passed,failed:0}));
