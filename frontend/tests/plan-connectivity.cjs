const fs=require('node:fs'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {analyzePlanConnectivity,MAX_CONNECTIVITY_TEXT,MAX_CONNECTIVITY_NODES,MAX_CONNECTIVITY_EDGES,MAX_CONNECTIVITY_PROBLEM_NODES}=require('../src/planConnectivity.ts');

let passed=0;
function check(fn){fn();passed++}
const start=id=>({id:id||'start',type:'start',config:{}});
const end=id=>({id:id||'end',type:'end',config:{}});
const answer=id=>({id:id||'answer',type:'answer',config:{}});
const code=id=>({id,type:'code',config:{}});
const node=id=>({id,type:'code',config:{}});
const text=plan=>typeof plan==='string'?plan:JSON.stringify(plan,null,2);

function backendErrors(plan){
 const nodes=Array.isArray(plan.nodes)?plan.nodes:[];
 const byId=new Map();
 for(const item of nodes)if(item&&typeof item==='object'&&typeof item.id==='string'&&item.id.trim()&&!byId.has(item.id))byId.set(item.id,item);
 const succ=new Map(),pred=new Map();
 for(const id of byId.keys()){succ.set(id,[]);pred.set(id,[])}
 for(const edge of Array.isArray(plan.edges)?plan.edges:[]){
  if(!edge||typeof edge!=='object'||!byId.has(edge.source)||!byId.has(edge.target))continue;
  succ.get(edge.source).push(edge.target);pred.get(edge.target).push(edge.source);
 }
 const starts=nodes.filter(item=>item&&['start','trigger-schedule'].includes(item.type));
 const terminals=nodes.filter(item=>item&&['end','answer'].includes(item.type));
 const errors=[];
 if(starts.length===1&&byId.has(starts[0].id)){
  const reach=new Set([starts[0].id]),stack=[starts[0].id];
  while(stack.length){const current=stack.pop();for(const next of succ.get(current)||[])if(!reach.has(next)){reach.add(next);stack.push(next)}}
  for(const id of byId.keys())if(!reach.has(id))errors.push('节点不可从 start 到达：'+id);
 }
 const can=new Set(),stack=[];
 for(const item of terminals)if(byId.has(item.id)&&!can.has(item.id)){can.add(item.id);stack.push(item.id)}
 while(stack.length){const current=stack.pop();for(const previous of pred.get(current)||[])if(!can.has(previous)){can.add(previous);stack.push(previous)}}
 for(const id of byId.keys())if(!can.has(id))errors.push('节点存在无法到达终点的死路径：'+id);
 return errors;
}
function analyze(plan,options={}){
 const source=options.source||text(plan);
 const errors=options.errors||backendErrors(typeof plan==='string'?JSON.parse(plan):plan);
 return analyzePlanConnectivity(source,options.appType||'workflow',errors);
}
function nodeById(list,id){return list.find(item=>item.id===id)}
function assertOk(result){
 assert.equal(result.ok,true,'期望可定位，实际失败：'+(result.ok?'':result.reason));
 return result.data;
}
function assertFail(result,reason){
 assert.equal(result.ok,false,'期望不可定位');
 if(reason)assert.equal(result.reason,reason);
}

check(()=>{
 const plan={
  schema_version:1,
  nodes:[start(),end(),code('a1'),code('a2'),code('a3'),code('b1'),code('b2'),code('e1'),code('g1')],
  edges:[
   {source:'start',source_handle:'source',target:'end'},
   {source:'start',source_handle:'source',target:'g1'},
   {source:'a1',source_handle:'source',target:'a2'},
   {source:'a2',source_handle:'source',target:'a3'},
   {source:'b1',source_handle:'source',target:'b2'},
   {source:'e1',source_handle:'source',target:'end'},
  ],
 };
 const data=assertOk(analyze(plan));
 assert.equal(data.entryId,'start');assert.deepEqual(data.terminalIds,['end']);
 assert.equal(data.unreachableCount,6);assert.equal(data.deadEndCount,6);
 assert.equal(data.overlapCount,5);assert.equal(data.totalCount,7);
 assert.deepEqual(new Set(data.unreachable.map(item=>item.id)),new Set(['a1','a2','a3','b1','b2','e1']));
 assert.deepEqual(new Set(data.deadEnds.map(item=>item.id)),new Set(['a1','a2','a3','b1','b2','g1']));
 for(const id of ['a1','a2','a3','b1','b2']){assert.equal(nodeById(data.unreachable,id).both,true);assert.equal(nodeById(data.deadEnds,id).both,true)}
 assert.equal(nodeById(data.unreachable,'e1').both,false);
 assert.equal(nodeById(data.deadEnds,'g1').both,false);
 assert.equal(data.unreachable.findIndex(item=>item.id==='a1')<data.unreachable.findIndex(item=>item.id==='a2'),true);
 assert.equal(data.deadEnds.findIndex(item=>item.id==='a3')<data.deadEnds.findIndex(item=>item.id==='a1'),true);
 assert.equal(nodeById(data.unreachable,'a1').flag,'no_upstream');
 assert.equal(nodeById(data.unreachable,'e1').flag,'no_upstream');
 assert.equal(nodeById(data.unreachable,'a2').flag,'none');
 assert.equal(nodeById(data.deadEnds,'a3').flag,'no_downstream');
 assert.equal(nodeById(data.deadEnds,'g1').flag,'no_downstream');
 assert.equal(nodeById(data.deadEnds,'a1').flag,'none');
 assert.equal(data.unreachable.filter(item=>item.flag==='no_upstream').length,3);
 assert.equal(data.deadEnds.filter(item=>item.flag==='no_downstream').length,3);
});

check(()=>{
 const plan={
  schema_version:1,
  nodes:[start(),code('cond'),end(),code('m1'),code('m2'),code('merge')],
  edges:[
   {source:'start',source_handle:'source',target:'cond'},
   {source:'cond',source_handle:'a',target:'end'},
   {source:'cond',source_handle:'b',target:'m1'},
   {source:'cond',source_handle:'c',target:'m2'},
   {source:'m1',source_handle:'source',target:'merge'},
   {source:'m2',source_handle:'source',target:'merge'},
  ],
 };
 const data=assertOk(analyze(plan));
 assert.equal(data.unreachableCount,0);assert.equal(data.deadEndCount,3);assert.equal(data.overlapCount,0);assert.equal(data.totalCount,3);
 assert.deepEqual(new Set(data.deadEnds.map(item=>item.id)),new Set(['m1','m2','merge']));
 const merge=nodeById(data.deadEnds,'merge');
 assert.equal(merge.incoming,2);assert.equal(merge.outgoing,0);assert.equal(merge.flag,'no_downstream');
 assert.deepEqual(merge.upstreamSample,['m1','m2']);
 assert.equal(nodeById(data.deadEnds,'m1').flag,'none');
});

check(()=>{
 const plan={
  schema_version:1,
  nodes:[start(),end(),code('o1'),code('x'),code('y'),code('join')],
  edges:[
   {source:'start',source_handle:'source',target:'end'},
   {source:'o1',source_handle:'a',target:'x'},
   {source:'o1',source_handle:'b',target:'y'},
   {source:'x',source_handle:'source',target:'join'},
   {source:'y',source_handle:'source',target:'join'},
  ],
 };
 const data=assertOk(analyze(plan));
 const o1=nodeById(data.unreachable,'o1'),join=nodeById(data.unreachable,'join');
 assert.equal(o1.incoming,0);assert.equal(o1.outgoing,2);assert.equal(o1.flag,'no_upstream');
 assert.deepEqual(new Set(o1.downstreamSample),new Set(['x','y']));
 assert.equal(join.incoming,2);assert.equal(join.outgoing,0);assert.deepEqual(new Set(join.upstreamSample),new Set(['x','y']));
 assert.equal(nodeById(data.deadEnds,'join').flag,'no_downstream');
 assert.equal(nodeById(data.deadEnds,'o1').flag,'none');
});

check(()=>{
 const plan={
  schema_version:1,
  nodes:[start(),end(),code('r'),code('c1'),code('c2'),code('d1'),code('d2')],
  edges:[
   {source:'start',source_handle:'source',target:'end'},
   {source:'r',source_handle:'source',target:'c1'},
   {source:'c1',source_handle:'source',target:'c2'},
   {source:'c2',source_handle:'source',target:'c1'},
   {source:'start',source_handle:'source',target:'d1'},
   {source:'d1',source_handle:'source',target:'d2'},
   {source:'d2',source_handle:'source',target:'d1'},
  ],
 };
 const data=assertOk(analyze(plan));
 assert.equal(data.unreachableCount,3);assert.equal(data.deadEndCount,5);assert.equal(data.overlapCount,3);assert.equal(data.totalCount,5);
 assert.equal(nodeById(data.unreachable,'r').flag,'no_upstream');
 assert.equal(nodeById(data.unreachable,'c1').flag,'cycle');
 assert.equal(nodeById(data.unreachable,'c2').flag,'cycle');
 assert.equal(nodeById(data.deadEnds,'r').flag,'none');
 for(const id of ['c1','c2','d1','d2'])assert.equal(nodeById(data.deadEnds,id).flag,'cycle');
 assert.equal(data.deadEnds.filter(item=>item.flag==='no_downstream').length,0);
});

check(()=>{
 const plan={
  schema_version:1,
  nodes:[start(),code('x'),end()],
  edges:[{source:'start',source_handle:'source',target:'end'}],
 };
 assertFail(analyze(plan,{appType:'agent'}),'app-type');
 const chat={schema_version:1,nodes:[start(),answer(),code('x')],edges:[{source:'start',source_handle:'source',target:'answer'}]};
 const data=assertOk(analyze(chat,{appType:'advanced-chat'}));
 assert.deepEqual(data.terminalIds,['answer']);assert.equal(data.unreachableCount,1);assert.equal(data.deadEndCount,1);
});

check(()=>{
 const special='目标"引号\\反斜杠😀\n换行:冒号';
 const plan={
  schema_version:1,
  nodes:[
   {id:'start',type:'start',config:{note:'😀😀'}},
   {id:special,type:'code',config:{nested:{id:'config-id-decoy'},list:[{id:'other-decoy'}]}},
   end(),
  ],
  edges:[{source:'start',source_handle:'source',target:'end'}],
 };
 const raw=JSON.stringify(plan,null,2);
 const crlf=raw.replace(/\n/g,'\r\n');
 const data=assertOk(analyze(plan,{source:crlf}));
 const item=nodeById(data.unreachable,special);assert.ok(item);
 const normalized=crlf.replace(/\r\n?/g,'\n');
 const located=normalized.slice(item.range.start,item.range.end);
 assert.equal(located,JSON.stringify(special));
 assert.equal(JSON.parse(located),special);
 assert.notEqual(item.range.start,normalized.indexOf(JSON.stringify('config-id-decoy')));
 const loneCr=raw.replace(/\n/g,'\r');
 const lone=nodeById(assertOk(analyze(plan,{source:loneCr})).unreachable,special);
 assert.equal(loneCr.replace(/\r\n?/g,'\n').slice(lone.range.start,lone.range.end),JSON.stringify(special));
});

check(()=>{
 const plan={schema_version:1,nodes:[start(),end(),code('x')],edges:[{source:'start',source_handle:'source',target:'end'}]};
 const raw=JSON.stringify(plan,null,2);
 const duplicateKey=raw.replace('"type": "code"','"type": "code", "type": "code"');
 assertFail(analyze(plan,{source:duplicateKey}),'scan-failed');
 const duplicateId={schema_version:1,nodes:[start(),end(),code('dup'),code('dup')],edges:[{source:'start',source_handle:'source',target:'end'}]};
 assertFail(assertOkOrFail(duplicateId,['节点不可从 start 到达：dup']),'duplicate-node-id');
 const nested={schema_version:1,nodes:[start(),end(),{id:'iter',type:'iteration',config:{nodes:[{id:'inner',type:'code'}]}}],edges:[{source:'start',source_handle:'source',target:'end'}]};
 assertFail(analyze(nested,{errors:['节点不可从 start 到达：iter']}),'nested-container');
 const unknown={schema_version:1,nodes:[start(),end(),code('x')],edges:[{source:'start',source_handle:'source',target:'end'},{source:'ghost',source_handle:'source',target:'end'}]};
 assertFail(analyze(unknown,{errors:['节点不可从 start 到达：x']}),'unknown-endpoint');
 const multiStart={schema_version:1,nodes:[start('s1'),start('s2'),end()],edges:[{source:'s1',source_handle:'source',target:'end'}]};
 assertFail(analyze(multiStart,{errors:['节点不可从 start 到达：s2']}),'no-unique-entry');
 const noTerminal={schema_version:1,nodes:[start(),code('x')],edges:[{source:'start',source_handle:'source',target:'x'}]};
 assertFail(analyze(noTerminal,{errors:['节点存在无法到达终点的死路径：x']}),'no-terminal');
 const duplicateEdge={schema_version:1,nodes:[start(),end(),code('x')],edges:[{source:'start',source_handle:'source',target:'end'},{source:'start',source_handle:'source',target:'end'}]};
 assertFail(analyze(duplicateEdge,{errors:['节点不可从 start 到达：x']}),'duplicate-edge');
 const badHandle={schema_version:1,nodes:[start(),end(),code('x')],edges:[{source:'start',source_handle:'a',sourceHandle:'b',target:'end'}]};
 assertFail(analyze(badHandle,{errors:['节点不可从 start 到达：x']}),'edge-handle-ambiguity');
 const badTargetHandle={schema_version:1,nodes:[start(),end(),code('x')],edges:[{source:'start',source_handle:'source',target:'end',target_handle:'wrong'}]};
 assertFail(analyze(badTargetHandle,{errors:['节点不可从 start 到达：x']}),'edge-handle-ambiguity');
});

function assertOkOrFail(plan,errors){
 return analyzePlanConnectivity(text(plan),'workflow',errors);
}
check(()=>{
 const plan={schema_version:1,nodes:[start(),end(),code('x')],edges:[{source:'start',source_handle:'source',target:'end'}]};
 assertFail(analyze(plan,{errors:['节点不可从 start 到达：ghost']}),'diagnostic-mismatch');
 assertFail(analyze(plan,{errors:['节点不可从 start 到达：x']}),'diagnostic-mismatch');
 assertFail(analyze(plan,{errors:['与连通性无关的错误']}),'no-diagnostics');
 assertFail(analyze(plan,{errors:[]}),'no-diagnostics');
});

check(()=>{
 const orphan200=[];for(let i=0;i<200;i++)orphan200.push(code('o'+i));
 const plan200={schema_version:1,nodes:[start(),end(),...orphan200],edges:[{source:'start',source_handle:'source',target:'end'}]};
 const data=assertOk(analyze(plan200));
 assert.equal(data.unreachableCount,200);assert.equal(data.deadEndCount,200);assert.equal(data.overlapCount,200);assert.equal(data.totalCount,200);
 const orphan201=[];for(let i=0;i<201;i++)orphan201.push(code('o'+i));
 const plan201={schema_version:1,nodes:[start(),end(),...orphan201],edges:[{source:'start',source_handle:'source',target:'end'}]};
 assertFail(analyze(plan201),'problems-limit');
});

check(()=>{
 const buildNodes=count=>{
  const nodes=[start(),end()];
  const aCount=count-2-198;
  for(let i=0;i<aCount;i++)nodes.push(code('a'+i));
  for(let i=0;i<198;i++)nodes.push(code('b'+i));
  const edges=[];
  if(aCount>0){
   edges.push({source:'start',source_handle:'source',target:'a0'});
   for(let i=0;i<aCount-1;i++)edges.push({source:'a'+i,source_handle:'source',target:'a'+(i+1)});
   edges.push({source:'a'+(aCount-1),source_handle:'source',target:'end'});
  }else edges.push({source:'start',source_handle:'source',target:'end'});
  edges.push({source:'start',source_handle:'source',target:'b0'});
  for(let i=0;i<197;i++)edges.push({source:'b'+i,source_handle:'source',target:'b'+(i+1)});
  return {schema_version:1,nodes,edges};
 };
 assert.equal(MAX_CONNECTIVITY_NODES,500);assert.equal(MAX_CONNECTIVITY_EDGES,2000);
 const plan500=buildNodes(500);assert.equal(plan500.nodes.length,500);
 const ok=assertOk(analyze(plan500));assert.equal(ok.deadEndCount,198);
 const plan501=buildNodes(501);assert.equal(plan501.nodes.length,501);
 assertFail(analyze(plan501),'nodes-limit');
});

check(()=>{
 const edgePlan=count=>{
  const edges=[];
  for(let i=0;i<count;i++)edges.push({source:'start',source_handle:'h'+i,target:'end'});
  return {schema_version:1,nodes:[start(),end(),code('x')],edges};
 };
 const okPlan=edgePlan(2000);assert.equal(okPlan.edges.length,2000);
 const ok=assertOk(analyze(okPlan));
 assert.equal(ok.unreachableCount,1);assert.equal(ok.deadEndCount,1);
 assertFail(analyze(edgePlan(2001)),'edges-limit');
 assertFail(analyzePlanConnectivity('x'.repeat(MAX_CONNECTIVITY_TEXT+1),'workflow',['节点不可从 start 到达：x']),'text-too-large');
 assert.equal(analyzePlanConnectivity(' '.repeat(MAX_CONNECTIVITY_TEXT),'workflow',['节点不可从 start 到达：x']).reason,'json-invalid');
});

console.log(`plan-connectivity tests passed: ${passed}`);
