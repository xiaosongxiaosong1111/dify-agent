const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {analyzeMissingBranches,planMissingEdge,MISSING_BRANCH_MAX_TEXT,MAX_PANEL_ROOT_NODES,MAX_PANEL_EDGES,MAX_PANEL_DECLARED_EXITS,MAX_PANEL_MISSING_EXITS,MAX_PANEL_MISSING_TARGET_PAIRS,MAX_PANEL_ID_LENGTH,MAX_PANEL_TITLE_LENGTH,panelIdentifier,panelTitle}=require('../src/missingBranch.ts');
let passed=0;
function check(fn){fn();passed++}
const start={id:'start',type:'start',config:{}},end={id:'end',type:'end',config:{}};
const code=id=>({id,type:'code',config:{outputs:{result:{type:'string'}}}});
const cond=(id,cases,extra={})=>({id,type:'if-else',title:id+'条件',config:{cases:cases.map(case_id=>({case_id,logical_operator:'and',conditions:[{comparison_operator:'contains',varType:'string',value:'x'}]}))},...extra});
const text=p=>typeof p==='string'?p:JSON.stringify(p,null,2);
const analyze=(p,appType)=>analyzeMissingBranches(text(p),appType);
const planEdge=(p,source,handle,target,appType)=>planMissingEdge(text(p),{source,handle,target,appType});
const broken=()=>({
 schema_version:1,
 nodes:[start,cond('c1',['hit','miss']),end],
 edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
 ],
});
const lastEdge=p=>{const parsed=JSON.parse(p);return parsed.edges[parsed.edges.length-1]};

check(()=>{
 const p=broken(),a=analyze(p);
 assert.equal(a.ok,true);assert.equal(a.entry,'start');assert.equal(a.rootNodeCount,3);
 assert.deepEqual(a.candidates.map(c=>[c.source,c.handle,c.kind]),[['c1','miss','case'],['c1','false','false']]);
 const miss=a.candidates[0];assert.match(miss.label,/声明分支 2/);assert.match(miss.label,/miss/);
 assert.deepEqual(miss.targets.map(t=>[t.id,t.unreachable]),[['end',false]]);
 const falseBranch=a.candidates[1];assert.match(falseBranch.label,/兜底/);assert.match(falseBranch.label,/未命中任一条件分支/);
 const r=planEdge(p,'c1','miss','end');
 assert.equal(r.ok,true);assert.deepEqual(r.edge,{source:'c1',source_handle:'miss',target:'end'});
 assert.equal(r.newlyReachable,0);assert.equal(r.sourceWasUnreachable,false);
 const parsed=JSON.parse(r.text);assert.equal(parsed.edges.length,3);assert.deepEqual(parsed.edges.slice(0,2),p.edges);assert.deepEqual(parsed.edges[2],r.edge);
 assert.ok(r.text.includes('"miss"'));
});
check(()=>{
 const p=broken(),a=analyze(p),falseBranch=a.candidates.find(c=>c.handle==='false');
 assert.equal(falseBranch.kind,'false');
 const r=planEdge(p,'c1','false','end');
 assert.equal(r.ok,true);assert.deepEqual(r.edge,{source:'c1',source_handle:'false',target:'end'});
 assert.equal(r.newlyReachable,0);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['first','second']),end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'first',target:'end'},
 ]};
 const a=analyze(p),second=a.candidates.find(c=>c.handle==='second');
 assert.match(second.label,/声明分支 2 · case_id「second」/);
 assert.equal(planEdge(p,'c1','second','end').ok,true);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['hit']),code('orphan'),code('leaf'),end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
  {source:'orphan',source_handle:'source',target:'leaf'},
 ]};
 const a=analyze(p),falseBranch=a.candidates.find(c=>c.handle==='false');
 assert.deepEqual(a.candidates.map(c=>c.handle),['false']);
 assert.deepEqual(falseBranch.targets.map(t=>[t.id,t.unreachable]),[['orphan',true],['leaf',true],['end',false]]);
 const r=planEdge(p,'c1','false','orphan');
 assert.equal(r.ok,true);assert.equal(r.newlyReachable,2);assert.equal(r.sourceWasUnreachable,false);
 const rLeaf=planEdge(p,'c1','false','leaf');
 assert.equal(rLeaf.ok,true);assert.equal(rLeaf.newlyReachable,1);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['hit']),code('orphan'),end],edges:[
  {source:'start',source_handle:'source',target:'end'},
  {source:'c1',source_handle:'hit',target:'orphan'},
 ]};
 const a=analyze(p),falseBranch=a.candidates.find(c=>c.handle==='false');
 assert.deepEqual(falseBranch.targets.map(t=>t.id),['orphan','end']);
 const r=planEdge(p,'c1','false','orphan');
 assert.equal(r.ok,true);assert.equal(r.newlyReachable,0);assert.equal(r.sourceWasUnreachable,true);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['hit']),code('a'),end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
  {source:'a',source_handle:'source',target:'c1'},
 ]};
 const a=analyze(p),falseBranch=a.candidates[0];
 assert.ok(!falseBranch.targets.some(t=>['start','c1','a'].includes(t.id)));
 assert.deepEqual(falseBranch.targets.map(t=>t.id),['end']);
 assert.match(planEdge(p,'c1','false','a').error,/有向环/);
 assert.match(planEdge(p,'c1','false','c1').error,/自环/);
 assert.match(planEdge(p,'c1','false','start').error,/入口/);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['hit']),{id:'iter',type:'iteration',config:{nodes:[{id:'inner',type:'code',config:{}}]}},end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
 ]};
 const a=analyze(p),falseBranch=a.candidates[0];
 assert.ok(!falseBranch.targets.some(t=>t.id==='inner'));
 assert.match(planEdge(p,'c1','false','inner').error,/不存在或不是根层/);
 const badRoot={...p,edges:[...p.edges,{source:'start',source_handle:'source',target:'inner'}]};
 assert.match(analyze(badRoot).error,/非根层/);
 const collide={...p,nodes:p.nodes.map(n=>n.type==='iteration'?{...n,config:{nodes:[{id:'end',type:'code',config:{}}]}}:n)};
 assert.match(analyze(collide).error,/容器内部节点 id/);
});
check(()=>{
 const p=broken();p.edges[1].source_handle='bogus';
 assert.match(analyze(p).error,/未声明出口/);
});
check(()=>{
 const p=broken();p.edges.push({...p.edges[1]});
 assert.match(analyze(p).error,/重复边/);
 const p2=broken();p2.nodes.push(code('a'));p2.edges.push({source:'c1',source_handle:'hit',target:'a'});
 assert.match(analyze(p2).error,/多条现有边/);
});
check(()=>{
 const p=broken();p.edges[0].sourceHandle='source';
 assert.equal(analyze(p).ok,true);
 p.edges[0].sourceHandle='other';
 assert.match(analyze(p).error,/歧义|不一致/);
 const p2=broken();p2.edges[0].source_handle=7;
 assert.match(analyze(p2).error,/必须是字符串/);
 const p3=broken();p3.edges[0].target_handle='wrong';
 assert.match(analyze(p3).error,/必须是 target/);
 const camel={schema_version:1,nodes:[start,cond('c1',['hit']),end],edges:[
  {source:'start',sourceHandle:'source',target:'c1'},
  {source:'c1',sourceHandle:'hit',target:'end'},
 ]};
 const camelAnalysis=analyze(camel);
 assert.equal(camelAnalysis.ok,true);assert.deepEqual(camelAnalysis.candidates.map(c=>c.handle),['false']);
});
check(()=>{
 const p=broken();p.edges[0].source_handle='other';
 assert.match(analyze(p).error,/只能使用 source/);
 const p2=broken();p2.edges[0].target='ghost';
 assert.match(analyze(p2).error,/非根层|不存在/);
 const p3=broken();p3.nodes.push({...end});
 assert.match(analyze(p3).error,/节点 id 重复/);
 const p4=broken();p4.nodes[1]={id:'c1',type:'if-else',config:{cases:[]}};
 assert.match(analyze(p4).error,/分支声明无效/);
 const p5=broken();p5.nodes[1]={id:'c1',type:'if-else',config:{cases:[{case_id:'false'}]}};
 assert.match(analyze(p5).error,/分支声明无效/);
 const p6=broken();p6.nodes[1]={id:'c1',type:'if-else',config:{cases:[{case_id:'hit'},{case_id:'hit'}]}};
 assert.match(analyze(p6).error,/分支声明无效/);
});
check(()=>{
 const base=JSON.stringify(broken());
 const dupRoot=base.slice(0,-1)+',"extra":1,"\\u0065xtra":2}';
 assert.match(analyzeMissingBranches(dupRoot).error,/重复键/);
 const dupEdge='{"nodes":[{"id":"start","type":"start","config":{}},{"id":"c1","type":"if-else","config":{"cases":[{"case_id":"hit"}]}},{"id":"end","type":"end","config":{}}],"edges":[{"source":"start","source_handle":"source","source_handle":"source","target":"c1"}]}';
 assert.match(analyzeMissingBranches(dupEdge).error,/重复键/);
 const escapedEdgeKey='{"nodes":[{"id":"start","type":"start","config":{}},{"id":"c1","type":"if-else","config":{"cases":[{"case_id":"hit"}]}},{"id":"end","type":"end","config":{}}],"\\u0065dges":[{"source":"start","source_handle":"source","target":"c1"}]}';
 const a=analyzeMissingBranches(escapedEdgeKey);
 assert.equal(a.ok,true);assert.deepEqual(a.candidates.map(c=>c.handle),['hit','false']);
 const r=planMissingEdge(escapedEdgeKey,{source:'c1',handle:'hit',target:'end'});
 assert.equal(r.ok,true);assert.equal(JSON.parse(r.text).edges.length,2);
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
  '    {"id": "cond", "type": "if-else", "title": "条件\\"一", "config": {"cases": [{"case_id": "hit", "logical_operator": "and", "conditions": [{}]}]}},',
  '    {"id": "end\\"x", "type": "end", "config": {}}',
  '  ],',
  '  "edges": [',
  '    {"source": "start", "source_handle": "source", "target": "cond"},',
  '    {"source": "cond", "source_handle": "hit", "target": "end\\"x", "unknown_edge_field": {"k": 1}}',
  '  ],',
  '  "extra": {"edges": "not root"}',
  '}',
 ].join('\n');
 const a=analyzeMissingBranches(raw);
 assert.equal(a.ok,true);
 const falseBranch=a.candidates.find(c=>c.handle==='false');
 assert.equal(falseBranch.sourceTitle,'条件"一');
 assert.deepEqual(falseBranch.targets.map(t=>t.id),['end"x']);
 const r=planMissingEdge(raw,{source:'cond',handle:'false',target:'end"x'});
 assert.equal(r.ok,true);
 const edgeJson=JSON.stringify({source:'cond',source_handle:'false',target:'end"x'});
 const marker='    {"source": "cond", "source_handle": "hit", "target": "end\\"x", "unknown_edge_field": {"k": 1}}';
 assert.equal(r.text,raw.replace(marker,marker+','+edgeJson));
 assert.ok(r.text.includes('123456789012345678901234567890'));
 assert.ok(r.text.includes('"decimal": 1.2300'));
 assert.ok(r.text.includes('"note": "line\\nquote\\"slash\\\\unicode\\u4e2d"'));
 assert.ok(r.text.includes('"edges": [{"nested": true}]'));
 assert.ok(r.text.includes('"extra": {"edges": "not root"}'));
 assert.equal(r.text.includes('"big": 123456789012345678901234567891'),false);
 assert.deepEqual(lastEdge(r.text),r.edge);
 assert.equal(JSON.parse(r.text).meta.edges.length,1);
});
check(()=>{
 const p=broken();
 assert.match(analyzeMissingBranches('{').error,/不是有效 JSON/);
 assert.match(analyzeMissingBranches('[]').error,/顶层必须是 JSON 对象/);
 assert.match(analyzeMissingBranches('{"nodes":[],"edges":[]}').error,/nodes 必须是非空数组/);
 assert.match(analyzeMissingBranches('{"nodes":[{"id":"a","type":"code","config":{}},{"id":"b","type":"code","config":{}}],"edges":{}}').error,/edges|未找到/);
 const deep='{"nodes":[],"edges":[],"deep":'+'['.repeat(200)+'0'+']'.repeat(200)+'}';
 assert.match(analyzeMissingBranches(deep).error,/嵌套超过限制/);
 assert.match(analyzeMissingBranches('x'.repeat(MISSING_BRANCH_MAX_TEXT+1)).error,/超过本面板扫描上限/);
 assert.equal(analyzeMissingBranches(text(p),'agent').ok,false);
 assert.match(planMissingEdge(text(p),{source:'c1',handle:'miss',target:'end',appType:'agent'}).error,/仅支持/);
});
check(()=>{
 const p=broken();
 const r=planEdge(p,'c1','miss','end');assert.equal(r.ok,true);
 assert.match(planMissingEdge(r.text,{source:'c1',handle:'miss',target:'end'}).error,/已有连接/);
 assert.match(planEdge(p,'c1','bogus','end').error,/不是当前已声明/);
 assert.match(planEdge(p,'start','miss','end').error,/来源不是当前根层条件节点/);
 assert.match(planEdge(p,'c1','miss','ghost').error,/不存在或不是根层/);
 assert.match(planEdge(p,'c1','miss','miss').error,/不存在或不是根层/);
 assert.match(planMissingEdge(text(p),{}).error,/参数不完整/);
 assert.match(planMissingEdge(text(p),null).error,/参数不完整/);
 assert.match(planMissingEdge('not json',{source:'c1',handle:'miss',target:'end'}).error,/不是有效 JSON/);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['hit']),code('a'),end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
 ]};
 assert.equal(analyze(p).candidates[0].targets.some(t=>t.id==='a'),true);
 const changed=text({...p,edges:[...p.edges,{source:'a',source_handle:'source',target:'c1'}]});
 assert.match(planMissingEdge(changed,{source:'c1',handle:'false',target:'a'}).error,/有向环/);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['hit']),end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
  {source:'c1',source_handle:'false',target:'end'},
 ]};
 const a=analyze(p);assert.equal(a.ok,true);assert.equal(a.candidates.length,0);
 assert.match(planEdge(p,'c1','false','end').error,/已有连接/);
});
check(()=>{
 const p={schema_version:1,nodes:[start,cond('c1',['hit']),end],edges:[]};
 const a=analyze(p);
 assert.equal(a.candidates.length,2);
 assert.deepEqual(a.candidates[0].targets.map(t=>t.id),['end']);
 const r=planEdge(p,'c1','hit','end');
 assert.equal(r.ok,true);assert.equal(JSON.parse(r.text).edges.length,1);assert.deepEqual(lastEdge(r.text),r.edge);
});
check(()=>{
 const p={schema_version:1,nodes:[{id:'t',type:'trigger-schedule',config:{}},cond('c1',['hit']),end],edges:[
  {source:'t',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
 ]};
 const a=analyze(p);assert.equal(a.entry,'t');assert.ok(!a.candidates[0].targets.some(t=>t.id==='t'));
});
check(()=>{
 const p={schema_version:1,nodes:[start,{id:'start2',type:'start',config:{}},cond('c1',['hit']),end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'hit',target:'end'},
 ]};
 const a=analyze(p);assert.equal(a.entry,null);assert.equal(a.candidates[0].targets.some(t=>t.unreachable),false);
 assert.ok(!a.candidates[0].targets.some(t=>t.id==='start'||t.id==='start2'));
 assert.equal(planEdge(p,'c1','false','start2').ok,false);
 const r=planEdge(p,'c1','false','end');
 assert.equal(r.ok,true);assert.equal(r.newlyReachable,null);
});
check(()=>{
 assert.equal(panelIdentifier('x'.repeat(200)).length,MAX_PANEL_ID_LENGTH);
 assert.ok(panelIdentifier('x'.repeat(200)).endsWith('…'));
 assert.equal(panelTitle('标'.repeat(200)).length,MAX_PANEL_TITLE_LENGTH);
 assert.ok(panelTitle('标'.repeat(200)).endsWith('…'));
 const longId='t'.repeat(120),longTitle='很长的标题'.repeat(30),longCase='case_'+'c'.repeat(120);
 const p={schema_version:1,nodes:[
  {...start},
  {...cond('c1',[longCase]),title:longTitle},
  {id:longId,type:'code',title:longTitle,config:{}},
  end,
 ],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:longCase,target:'end'},
 ]};
 const a=analyze(p);
 assert.equal(a.ok,true);
 const c=a.candidates.find(item=>item.handle==='false');
 assert.ok(c.sourceTitle.length<=MAX_PANEL_TITLE_LENGTH);
 assert.ok(c.label.length<=120);
 const target=c.targets.find(item=>item.id===longId);
 assert.ok(target);assert.equal(target.id,longId);assert.ok(target.title.length<=MAX_PANEL_TITLE_LENGTH);
 const r=planEdge(p,'c1','false',longId);
 assert.equal(r.ok,true);assert.equal(r.edge.target,longId);
});
check(()=>{
 const tooManyNodes={nodes:Array.from({length:MAX_PANEL_ROOT_NODES+1},(_,i)=>({id:'n'+i,type:'code',config:{}})),edges:[]};
 const a=analyze(tooManyNodes);
 assert.equal(a.ok,false);assert.equal(a.limited,true);assert.match(a.error,/500/);
 assert.match(planMissingEdge(text(tooManyNodes),{source:'n0',handle:'false',target:'n1'}).error,/500/);
 const tooManyEdges={nodes:[start,cond('c1',['hit']),end],edges:Array.from({length:MAX_PANEL_EDGES+1},()=>({source:'start',source_handle:'source',target:'c1'}))};
 const b=analyze(tooManyEdges);
 assert.equal(b.ok,false);assert.equal(b.limited,true);assert.match(b.error,/2000/);
 assert.match(planMissingEdge(text(tooManyEdges),{source:'c1',handle:'false',target:'end'}).error,/2000/);
 const manyCases=Array.from({length:MAX_PANEL_DECLARED_EXITS},(_,i)=>'case'+i);
 const tooManyDeclared={nodes:[start,cond('c1',manyCases),end],edges:[{source:'start',source_handle:'source',target:'c1'}]};
 const c=analyze(tooManyDeclared);
 assert.equal(c.ok,false);assert.equal(c.limited,true);assert.match(c.error,/2000/);
 assert.match(planMissingEdge(text(tooManyDeclared),{source:'c1',handle:'case0',target:'end'}).error,/2000/);
});
check(()=>{
 const cases60=Array.from({length:MAX_PANEL_MISSING_EXITS},(_,i)=>'c'+i);
 const allowed={nodes:[start,cond('c1',cases60),end],edges:[
  {source:'start',source_handle:'source',target:'c1'},
  {source:'c1',source_handle:'c0',target:'end'},
 ]};
 const a=analyze(allowed);
 assert.equal(a.ok,true);assert.equal(a.candidates.length,60);
 const rejected={nodes:[start,cond('c1',cases60),end],edges:[{source:'start',source_handle:'source',target:'c1'}]};
 const b=analyze(rejected);
 assert.equal(b.ok,false);assert.equal(b.limited,true);assert.match(b.error,/60/);
 assert.match(planMissingEdge(text(rejected),{source:'c1',handle:'c0',target:'end'}).error,/60/);
 const cases50=Array.from({length:49},(_,i)=>'p'+i);
 const extra98=Array.from({length:98},(_,i)=>code('x'+i));
 const tooManyPairs={nodes:[start,cond('c1',cases50),end,...extra98],edges:[{source:'start',source_handle:'source',target:'c1'}]};
 const c=analyze(tooManyPairs);
 assert.equal(c.ok,false);assert.equal(c.limited,true);assert.match(c.error,new RegExp(String(MAX_PANEL_MISSING_TARGET_PAIRS)));
 assert.match(planMissingEdge(text(tooManyPairs),{source:'c1',handle:'p0',target:'end'}).error,new RegExp(String(MAX_PANEL_MISSING_TARGET_PAIRS)));
 const extra97=Array.from({length:97},(_,i)=>code('x'+i));
 const boundary={nodes:[start,cond('c1',cases50),end,...extra97],edges:[{source:'start',source_handle:'source',target:'c1'}]};
 const d=analyze(boundary);
 assert.equal(d.ok,true);assert.equal(d.candidates.length,50);
});
console.log(JSON.stringify({passed,failed:0}));
