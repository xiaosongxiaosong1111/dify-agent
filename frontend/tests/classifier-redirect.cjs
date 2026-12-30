const fs=require('node:fs'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {analyzeClassifierRedirects,planClassifierRedirect,MAX_CLASSIFIER_REDIRECT_EDGES,MAX_CLASSIFIER_REDIRECT_TARGET_PAIRS,MAX_CLASSIFIER_REDIRECT_TEXT,MAX_CLASSIFIER_REDIRECT_SAMPLE}=require('../src/classifierRedirect.ts');
let passed=0;
function check(fn){fn();passed++}
const start={id:'start',type:'start',config:{}},end={id:'end',type:'end',config:{}};
const code=id=>({id,type:'code',config:{}});
const classifier=(id,classes)=>({
 id,type:'question-classifier',title:id+'分类',
 config:{
  classes:classes.map(row=>{const [cid,name,label]=row;const item={id:cid,name:name??cid};if(label!==undefined)item.label=label;return item}),
  query_variable_selector:['start','query'],instruction:'',
  unmatched_policy:{behavior:'first_class',class_id:classes[0][0]},
 },
});
const text=p=>typeof p==='string'?p:JSON.stringify(p,null,2);
const analyze=(p,appType)=>analyzeClassifierRedirects(text(p),appType);
const plan=(p,source,handle,target,appType)=>planClassifierRedirect(text(p),{source,handle,target,appType});
const edge=(source,handle,target)=>({source,source_handle:handle,target});
const opt=(candidate,id)=>candidate.targets.find(item=>item.id===id);

check(()=>{
 const p={
  schema_version:1,
  nodes:[start,classifier('qc',[['billing','账单问题','billing-label'],['tech','技术问题'],['other','其他']]),code('b1'),code('t1'),end],
  edges:[
   edge('start','source','qc'),
   edge('qc','billing','b1'),
   edge('qc','tech','t1'),
   edge('qc','other','t1'),
   edge('b1','source','end'),
   edge('t1','source','end'),
  ],
 };
 const a=analyze(p);
 assert.equal(a.ok,true);
 assert.deepEqual(a.candidates.map(c=>[c.source,c.handle,c.first]),[['qc','billing',true],['qc','tech',false],['qc','other',false]]);
 const billing=a.candidates[0],tech=a.candidates[1],other=a.candidates[2];
 assert.equal(billing.name,'账单问题');assert.equal(billing.label,'billing-label');assert.equal(billing.target,'b1');
 assert.deepEqual(billing.sharedWith,[]);
 assert.deepEqual(tech.sharedWith,['other']);assert.deepEqual(other.sharedWith,['tech']);
 assert.deepEqual(billing.targets.map(t=>t.id),['t1','end']);
 assert.deepEqual(tech.targets.map(t=>t.id),['b1','end']);
 const r=plan(p,'qc','billing','t1');
 assert.equal(r.ok,true);
 const pv=r.preview;
 assert.equal(pv.source,'qc');assert.equal(pv.handle,'billing');assert.equal(pv.oldTarget,'b1');assert.equal(pv.newTarget,'t1');
 assert.equal(pv.oldTargetLostReachable,true);
 assert.equal(pv.lostReachableCount,1);assert.deepEqual(pv.lostReachableSample,['b1']);
 assert.equal(pv.newlyReachableCount,0);assert.deepEqual(pv.newlyReachableSample,[]);
 assert.equal(pv.deadEndBeforeCount,0);assert.equal(pv.deadEndAfterCount,0);
 assert.equal(pv.becameDeadEndCount,0);assert.equal(pv.recoveredTerminalCount,0);
 const parsed=JSON.parse(r.text);
 assert.equal(parsed.edges.length,p.edges.length);
 assert.deepEqual(parsed.edges[1],{source:'qc',source_handle:'billing',target:'t1'});
 assert.deepEqual(parsed.edges[0],p.edges[0]);assert.deepEqual(parsed.edges[2],p.edges[2]);
 const keep=plan(p,'qc','tech','b1');
 assert.equal(keep.ok,true);
 assert.equal(keep.preview.oldTarget,'t1');assert.equal(keep.preview.newTarget,'b1');
 assert.equal(keep.preview.oldTargetLostReachable,false);
 assert.equal(keep.preview.lostReachableCount,0);
 assert.equal(JSON.parse(keep.text).edges[2].target,'b1');
 const stay=plan(p,'qc','other','b1');
 assert.equal(stay.ok,true);assert.equal(stay.preview.lostReachableCount,0);
});

check(()=>{
 const p={
  schema_version:1,
  nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),code('a1'),code('b1'),code('o1'),code('o2'),code('o3'),end],
  edges:[
   edge('start','source','qc'),
   edge('qc','A','a1'),
   edge('qc','B','b1'),
   edge('a1','source','end'),
   edge('o1','source','o2'),
   edge('o2','source','o3'),
  ],
 };
 const toB=plan(p,'qc','A','b1');
 assert.equal(toB.ok,true);
 assert.equal(toB.preview.oldTargetLostReachable,true);
 assert.equal(toB.preview.lostReachableCount,2);assert.deepEqual(toB.preview.lostReachableSample,['a1','end']);
 assert.equal(toB.preview.newlyReachableCount,0);
 assert.equal(toB.preview.becameDeadEndCount,2);assert.deepEqual(toB.preview.becameDeadEndSample,['start','qc']);
 assert.equal(toB.preview.recoveredTerminalCount,0);
 assert.equal(toB.preview.deadEndBeforeCount,4);assert.equal(toB.preview.deadEndAfterCount,6);
 const toO=plan(p,'qc','A','o1');
 assert.equal(toO.ok,true);
 assert.equal(toO.preview.newlyReachableCount,3);assert.deepEqual(toO.preview.newlyReachableSample,['o1','o2','o3']);
 assert.equal(toO.preview.lostReachableCount,2);assert.deepEqual(toO.preview.lostReachableSample,['a1','end']);
 assert.equal(toO.preview.becameDeadEndCount,2);assert.deepEqual(toO.preview.becameDeadEndSample,['start','qc']);
 assert.equal(toO.preview.deadEndBeforeCount,4);assert.equal(toO.preview.deadEndAfterCount,6);
});

check(()=>{
 const p={
  schema_version:1,
  nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),code('b1'),code('a1'),end],
  edges:[
   edge('start','source','qc'),
   edge('qc','A','b1'),
   edge('qc','B','b1'),
   edge('a1','source','end'),
  ],
 };
 const r=plan(p,'qc','A','a1');
 assert.equal(r.ok,true);
 assert.equal(r.preview.oldTarget,'b1');assert.equal(r.preview.newTarget,'a1');
 assert.equal(r.preview.oldTargetLostReachable,false);
 assert.equal(r.preview.newlyReachableCount,2);assert.deepEqual(r.preview.newlyReachableSample,['a1','end']);
 assert.equal(r.preview.lostReachableCount,0);
 assert.equal(r.preview.recoveredTerminalCount,2);assert.deepEqual(r.preview.recoveredTerminalSample,['start','qc']);
 assert.equal(r.preview.deadEndBeforeCount,3);assert.equal(r.preview.deadEndAfterCount,1);
 assert.equal(r.preview.becameDeadEndCount,0);
});

check(()=>{
 const chain=[],edges=[];
 for(let i=0;i<7;i++)chain.push(code('x'+i));
 edges.push(edge('start','source','qc'),edge('qc','A','x0'),edge('qc','B','end'));
 for(let i=0;i<6;i++)edges.push(edge('x'+i,'source','x'+(i+1)));
 edges.push(edge('x6','source','end'));
 const p={schema_version:1,nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),...chain,end],edges};
 const a=analyze(p);assert.equal(a.ok,true);
 const r=plan(p,'qc','A','end');
 assert.equal(r.ok,true);
 assert.equal(r.preview.lostReachableCount,7);
 assert.equal(r.preview.lostReachableSample.length,MAX_CLASSIFIER_REDIRECT_SAMPLE);
 assert.deepEqual(r.preview.lostReachableSample,['x0','x1','x2','x3','x4']);
 assert.equal(r.preview.oldTargetLostReachable,true);
});

check(()=>{
 const p={
  schema_version:1,
  nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),code('a1'),code('b1'),end],
  edges:[edge('start','source','qc'),edge('qc','A','a1'),edge('qc','B','b1'),edge('a1','source','end'),edge('b1','source','end')],
 };
 const missing={...p,edges:p.edges.filter(e=>!(e.source==='qc'&&e.source_handle==='B'))};
 const skipped=analyze(missing);
 assert.equal(skipped.ok,true);assert.equal(skipped.candidates.length,0);
 assert.match(plan(missing,'qc','A','a1').error,/一一对应/);
 assert.match(plan(missing,'qc','B','end').error,/一一对应/);
 const dup={...p,edges:[...p.edges,edge('qc','A','end')]};
 const dupA=analyze(dup);
 assert.equal(dupA.ok,false);assert.match(dupA.error,/多条现有边|一一对应/);
 assert.match(plan(dup,'qc','A','a1').error,/多条现有边|一一对应/);
 const undeclared={...p,edges:[...p.edges,edge('qc','bogus','end')]};
 assert.match(analyze(undeclared).error,/未声明类别/);
 const implicit={...p,edges:p.edges.map(e=>e.source==='qc'&&e.source_handle==='A'?{source:'qc',target:'a1'}:e)};
 assert.match(analyze(implicit).error,/明确写出类别出口/);
 const wrongHandle=plan(p,'qc','bogus','a1');
 assert.match(wrongHandle.error,/不是当前分类器已声明类别/);
 const wrongSource=plan(p,'start','A','a1');
 assert.match(wrongSource.error,/来源不是当前根层问题分类节点/);
});

check(()=>{
 const badClass=(classes,regex)=>{
  const p={schema_version:1,nodes:[start,{id:'qc',type:'question-classifier',config:{classes}},end],edges:[edge('start','source','qc')]};
  assert.match(analyze(p).error,regex);
 };
 badClass([{id:'A',name:'甲'},{id:'A',name:'乙'}],/类别 id 重复/);
 badClass([{id:'A',name:'甲'}],/类别声明无效/);
 badClass(Array.from({length:21},(_,i)=>({id:'c'+i,name:'类'+i})),/类别声明无效/);
 badClass([{id:'A',name:'甲'},{id:'bad id',name:'乙'}],/类别 id 无效/);
 badClass([{id:'source',name:'甲'},{id:'B',name:'乙'}],/类别 id 无效/);
 badClass([{id:'A',name:'甲'},{id:'B',name:'  '}],/缺少有效名称/);
 badClass([{id:'A',name:'甲',label:7},{id:'B',name:'乙'}],/标签必须是字符串/);
 const p={schema_version:1,nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),code('a1'),end],edges:[edge('start','source','qc'),edge('qc','A','a1'),edge('qc','B','end')]};
 const a=analyze(p);
 assert.equal(a.ok,true);
 assert.equal(a.candidates[0].first,true);
 assert.equal(a.candidates[1].first,false);
});

check(()=>{
 const badId=(badId,forbidden)=>{
  const p={schema_version:1,nodes:[start,{id:'qc',type:'question-classifier',config:{classes:[{id:badId,name:'甲'},{id:'B',name:'乙'}]}},end],edges:[edge('start','source','qc')]};
  const source=text(p);
  const a=analyzeClassifierRedirects(source);
  assert.equal(a.ok,false);assert.match(a.error,/类别 id 必须是字符串/);
  assert.equal(a.error.includes(forbidden),false);
  const r=planClassifierRedirect(source,{source:'qc',handle:'B',target:'end'});
  assert.equal(r.ok,false);assert.match(r.error,/类别 id 必须是字符串/);
  assert.equal(r.error.includes(forbidden),false);
 };
 badId({toString:'invalid'},'toString');
 badId(['invalid'],'invalid');
});

check(()=>{
 const oldCycle={schema_version:1,nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),code('x'),end],edges:[
  edge('start','source','qc'),edge('qc','A','x'),edge('x','source','qc'),edge('qc','B','end'),
 ]};
 assert.match(analyze(oldCycle).error,/有向环/);
 assert.match(plan(oldCycle,'qc','A','end').error,/有向环/);
 const acyclic={schema_version:1,nodes:[start,code('x'),classifier('qc',[['A','甲'],['B','乙']]),end],edges:[
  edge('start','source','x'),edge('x','source','qc'),edge('qc','A','end'),edge('qc','B','end'),
 ]};
 const a=analyze(acyclic);assert.equal(a.ok,true);
 const cand=a.candidates.find(c=>c.handle==='A');
 assert.ok(!cand.targets.some(t=>['start','x','qc','end'].includes(t.id)));
 assert.deepEqual(cand.targets,[]);
 assert.match(plan(acyclic,'qc','A','x').error,/有向环/);
 assert.match(plan(acyclic,'qc','A','start').error,/入口/);
 assert.match(plan(acyclic,'qc','A','qc').error,/自身/);
 assert.match(plan(acyclic,'qc','A','end').error,/相同/);
 assert.match(plan(acyclic,'qc','A','ghost').error,/不存在或不是根层/);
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
  '    {"id": "qc", "type": "question-classifier", "title": "分类\\"一", "config": {"classes": [{"id": "hit", "name": "命中", "label": "H"}, {"id": "miss", "name": "未命中"}], "query_variable_selector": ["start", "q"], "unmatched_policy": {"behavior": "first_class", "class_id": "hit"}}},',
  '    {"id": "a", "type": "code", "config": {}},',
  '    {"id": "b\\"x", "type": "code", "config": {}},',
  '    {"id": "end", "type": "end", "config": {}}',
  '  ],',
  '  "edges": [',
  '    {"source": "start", "source_handle": "source", "target": "qc"},',
  '    {"source": "qc", "sourceHandle": "hit", "target": "a", "unknown_edge_field": {"k": 1}},',
  '    {"source": "qc", "sourceHandle": "miss", "target": "b\\"x"},',
  '    {"source": "a", "source_handle": "source", "target": "b\\"x"},',
  '    {"source": "b\\"x", "source_handle": "source", "target": "end"}',
  '  ],',
  '  "extra": {"edges": "not root"}',
  '}',
 ].join('\r\n');
 const a=analyzeClassifierRedirects(raw);
 assert.equal(a.ok,true);
 assert.equal(a.candidates[0].first,true);assert.equal(a.candidates[0].name,'命中');assert.equal(a.candidates[0].label,'H');
 assert.equal(a.candidates[1].first,false);
 const r=planClassifierRedirect(raw,{source:'qc',handle:'hit',target:'b"x'});
 assert.equal(r.ok,true);
 const marker='"target": "a"';
 assert.equal(raw.split(marker).length-1,1);
 const expected=raw.replace(marker,'"target": '+JSON.stringify('b"x'));
 assert.equal(r.text,expected);
 assert.equal(r.text.split('\r\n').length,raw.split('\r\n').length);
 assert.ok(r.text.includes('123456789012345678901234567890'));
 assert.ok(r.text.includes('"decimal": 1.2300'));
 assert.ok(r.text.includes('"note": "line\\nquote\\"slash\\\\unicode\\u4e2d"'));
 assert.ok(r.text.includes('"edges": [{"nested": true}]'));
 assert.ok(r.text.includes('"extra": {"edges": "not root"}'));
 assert.ok(r.text.includes('"unknown_edge_field": {"k": 1}'));
 assert.ok(r.text.includes('"sourceHandle": "hit"'));
 assert.equal(r.preview.oldTargetLostReachable,true);
 assert.equal(r.preview.lostReachableCount,1);assert.deepEqual(r.preview.lostReachableSample,['a']);
 const parsed=JSON.parse(r.text);
 assert.equal(parsed.edges[1].target,'b"x');
 assert.equal(parsed.edges[1].sourceHandle,'hit');
 assert.equal(parsed.meta.edges.length,1);
});

check(()=>{
 const base={schema_version:1,nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),code('a'),code('b'),end],edges:[
  edge('start','source','qc'),edge('qc','A','a'),edge('qc','B','b'),edge('a','source','end'),edge('b','source','end'),
 ]};
 const same={...base,edges:base.edges.map((e,i)=>i===1?{...e,sourceHandle:'A'}:e)};
 assert.equal(analyze(same).ok,true);
 const samePlan=plan(same,'qc','A','b');
 assert.equal(samePlan.ok,true);
 assert.equal(JSON.parse(samePlan.text).edges[1].sourceHandle,'A');
 const conflict={...base,edges:base.edges.map((e,i)=>i===1?{...e,sourceHandle:'B'}:e)};
 assert.match(analyze(conflict).error,/歧义|不一致/);
 const wrongTargetHandle={...base,edges:base.edges.map((e,i)=>i===1?{...e,target_handle:'wrong'}:e)};
 assert.match(analyze(wrongTargetHandle).error,/必须是 target/);
 const conflictTargetHandle={...base,edges:base.edges.map((e,i)=>i===1?{...e,targetHandle:'wrong'}:e)};
 assert.match(analyze(conflictTargetHandle).error,/必须是 target/);
 const wrongSourceType={...base,edges:base.edges.map((e,i)=>i===1?{source_handle:7}:e)};
 assert.match(analyze(wrongSourceType).error,/必须是字符串/);
 const dupKey=text(base).replace('"source": "start"','"source": "start", "source": "start"');
 assert.match(analyzeClassifierRedirects(dupKey).error,/重复键/);
 const dupNode={...base,nodes:[...base.nodes,code('b')]};
 assert.match(analyze(dupNode).error,/节点 id 重复/);
 const dupEdge={...base,edges:[...base.edges,edge('a','source','end')]};
 assert.match(analyze(dupEdge).error,/重复边/);
});

check(()=>{
 const iter={id:'iter',type:'iteration',config:{nodes:[{id:'inner',type:'code',config:{}}],edges:[{source:'inner',source_handle:'source',target:'inner'}]}};
 const p={schema_version:1,nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),iter,end],edges:[
  edge('start','source','qc'),edge('qc','A','end'),edge('qc','B','iter'),
 ]};
 const a=analyze(p);
 assert.equal(a.ok,true);
 const candA=a.candidates.find(c=>c.handle==='A');
 assert.ok(!candA.targets.some(t=>t.id==='inner'));
 assert.ok(candA.targets.some(t=>t.id==='iter'));
 const r=plan(p,'qc','A','iter');
 assert.equal(r.ok,true);assert.equal(JSON.parse(r.text).edges[1].target,'iter');
 const collide={...p,nodes:p.nodes.map(n=>n.type==='iteration'?{...n,config:{nodes:[{id:'end',type:'code',config:{}}]}}:n)};
 assert.match(analyze(collide).error,/容器内部节点 id/);
 const badContainer={...p,nodes:p.nodes.map(n=>n.type==='iteration'?{...n,config:{nodes:'nope'}}:n)};
 assert.match(analyze(badContainer).error,/必须是数组/);
 const innerRef={...p,edges:[...p.edges,edge('start','source','inner')]};
 assert.match(analyze(innerRef).error,/非根层|不存在/);
});

check(()=>{
 const base={schema_version:1,nodes:[start,classifier('qc',[['A','甲'],['B','乙']]),code('a'),end],edges:[
  edge('start','source','qc'),edge('qc','A','a'),edge('qc','B','end'),edge('a','source','end'),
 ]};
 assert.match(analyzeClassifierRedirects('{').error,/不是有效 JSON/);
 assert.match(analyzeClassifierRedirects('[]').error,/顶层必须是 JSON 对象/);
 assert.match(analyzeClassifierRedirects('{"nodes":[],"edges":[]}').error,/非空数组/);
 assert.match(analyzeClassifierRedirects('{"nodes":[{"id":"a","type":"code"}],"edges":{}}').error,/必须是数组/);
 assert.match(analyzeClassifierRedirects('{"nodes":[1],"edges":[]}').error,/必须是对象/);
 assert.match(analyzeClassifierRedirects('{"nodes":[{"id":"","type":"code"}],"edges":[]}').error,/id 必须/);
 assert.match(analyzeClassifierRedirects('{"nodes":[{"id":"a","type":""}],"edges":[]}').error,/类型无效/);
 assert.match(analyzeClassifierRedirects(JSON.stringify({schema_version:1,nodes:[start,end],edges:[edge('end','source','start')]})).error,/终点.*不能再有出边/);
 assert.match(analyze(base,'agent').error,/仅支持/);
 assert.match(planClassifierRedirect(text(base),{source:'qc',handle:'A',target:'a',appType:'agent'}).error,/仅支持/);
 assert.match(analyzeClassifierRedirects('x'.repeat(MAX_CLASSIFIER_REDIRECT_TEXT+1)).error,/超过本面板扫描上限/);
 assert.match(planClassifierRedirect(text(base),{}).error,/参数不完整/);
 assert.match(planClassifierRedirect(text(base),null).error,/参数不完整/);
 assert.match(analyzeClassifierRedirects(JSON.stringify({schema_version:1,nodes:[start,end],edges:[edge('start','source','ghost')]})).error,/不存在或非根层|非根层/);
 assert.match(analyzeClassifierRedirects(JSON.stringify({schema_version:1,nodes:[start,end],edges:[{source:'start',source_handle:'source',target:7}]})).error,/必须是字符串/);
});

check(()=>{
 const tooManyNodes={nodes:Array.from({length:501},(_,i)=>({id:'n'+i,type:'code',config:{}})),edges:[]};
 const a=analyze(tooManyNodes);
 assert.equal(a.ok,false);assert.equal(a.limited,true);assert.match(a.error,/500/);
 assert.match(plan(tooManyNodes,'n0','false','n1').error,/500/);
 const tooManyEdges={nodes:[start,end],edges:Array.from({length:2001},()=>edge('start','source','end'))};
 const b=analyze(tooManyEdges);
 assert.equal(b.ok,false);assert.equal(b.limited,true);assert.match(b.error,/2000/);
 const manyClasses=Array.from({length:20},(_,i)=>['c'+i,'类'+i]);
 const tooManyDeclared={
  nodes:[start,end,...Array.from({length:101},(_,i)=>classifier('q'+i,manyClasses))],
  edges:[],
 };
 const c=analyze(tooManyDeclared);
 assert.equal(c.ok,false);assert.equal(c.limited,true);assert.match(c.error,/2000/);
 const sixClassifiers=Array.from({length:6},(_,i)=>classifier('q'+i,manyClasses));
 const edges=[];
 for(let i=0;i<6;i++)for(let j=0;j<20;j++)edges.push(edge('q'+i,'c'+j,'end'));
 const tooManyRedirects={nodes:[start,end,...sixClassifiers],edges};
 const d=analyze(tooManyRedirects);
 assert.equal(d.ok,false);assert.equal(d.limited,true);assert.match(d.error,new RegExp(String(MAX_CLASSIFIER_REDIRECT_EDGES)));
 const pairPlan=codeCount=>({
  nodes:[start,end,classifier('qc',manyClasses),...Array.from({length:codeCount},(_,i)=>code('x'+i))],
  edges:Array.from({length:20},(_,j)=>edge('qc','c'+j,'end')),
 });
 const boundary=pairPlan(247);
 assert.equal(boundary.nodes.length,250);
 const okBoundary=analyze(boundary);
 assert.equal(okBoundary.ok,true);assert.equal(okBoundary.candidates.length,20);
 const overPairs=pairPlan(249);
 assert.equal(overPairs.nodes.length,252);
 const e=analyze(overPairs);
 assert.equal(e.ok,false);assert.equal(e.limited,true);assert.match(e.error,new RegExp(String(MAX_CLASSIFIER_REDIRECT_TARGET_PAIRS)));
});

console.log(JSON.stringify({passed,failed:0}));
