const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {analyzeMissingBranches,planMissingEdge,MAX_EXTRACTION_WARNINGS,MAX_EXTRACTION_PATH_STEPS}=require('../src/missingBranch.ts');
let passed=0;
function check(fn){fn();passed++}
const text=p=>typeof p==='string'?p:JSON.stringify(p,null,2);
const e=(source,handle,target)=>({source,source_handle:handle,target});
const start={id:'start',type:'start',config:{}};
const answer=id=>({id,type:'answer',config:{answer:'ok'}});
const kb=id=>({id,type:'knowledge-retrieval',config:{}});
const code=id=>({id,type:'code',config:{outputs:{result:{type:'string'}}}});
const extractor=id=>({id,type:'parameter-extractor',config:{}});
const gate=(id,extId)=>({id,type:'if-else',config:{cases:[{case_id:'success',logical_operator:'and',conditions:[{variable_selector:[extId,'__is_success'],varType:'number',comparison_operator:'=',value:'1'}]}]}});
const plan=(nodes,edges)=>({schema_version:1,nodes,edges});
const analyze=(p,appType='advanced-chat')=>analyzeMissingBranches(text(p),appType);

check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','kb'),
 ]);
 const a=analyze(p);
 assert.equal(a.ok,true);assert.equal(a.candidates.length,0);
 assert.equal(a.warnings.length,1);assert.equal(a.warningNote,'');
 const w=a.warnings[0];
 assert.equal(w.extractorId,'ext');assert.equal(w.guardId,'gate');assert.equal(w.successCaseId,'success');
 assert.deepEqual(w.condition,{variable_selector:['ext','__is_success'],varType:'number',comparison_operator:'=',value:'1'});
 assert.deepEqual(w.falseExit,{source:'gate',target:'kb',handle:'false'});
 assert.equal(w.knowledgeNodeId,'kb');
 assert.deepEqual(w.samplePath,[{source:'gate',target:'kb',handle:'false'}]);
 assert.match(w.pathText,/gate.*-\[false\]->.*kb/);
 assert.equal(w.pathTotalSteps,1);assert.equal(w.pathTruncated,false);
 assert.equal(w.reachability,'only_failure_exit');assert.equal(w.reachabilityLabel,'仅经此失败出口可达');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),code('step1'),code('step2'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','step1'),
  e('step1','source','step2'),
  e('step2','source','kb'),
 ]);
 const a=analyze(p);
 assert.equal(a.warnings.length,1);
 const w=a.warnings[0];
 assert.deepEqual(w.samplePath,[
  {source:'gate',target:'step1',handle:'false'},
  {source:'step1',target:'step2',handle:'source'},
  {source:'step2',target:'kb',handle:'source'},
 ]);
 assert.equal(w.samplePath[0].target,'step1');assert.equal(w.samplePath.at(-1).target,'kb');
 assert.equal(w.pathTotalSteps,3);assert.equal(w.pathTruncated,false);
 assert.match(w.pathText,/gate.*-\[false\]->.*step1/);assert.match(w.pathText,/kb/);
 assert.equal(w.reachability,'only_failure_exit');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),code('step1'),code('step2'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','step1'),
  e('step1','source','kb'),
  e('step1','source','step2'),
  e('step2','source','kb'),
 ]);
 const a=analyze(p);
 assert.equal(a.warnings.length,1);
 assert.deepEqual(a.warnings[0].samplePath,[
  {source:'gate',target:'step1',handle:'false'},
  {source:'step1',target:'kb',handle:'source'},
 ]);
 assert.equal(a.warnings[0].reachability,'only_failure_exit');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),code('okpath'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','okpath'),
  e('okpath','source','kb'),
  e('gate','false','kb'),
 ]);
 const a=analyze(p);
 assert.equal(a.warnings.length,1);
 assert.equal(a.warnings[0].reachability,'alternative_path');
 assert.equal(a.warnings[0].reachabilityLabel,'另有路径可达');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','kb'),
  e('gate','false','kb'),
 ]);
 const a=analyze(p);
 assert.equal(a.warnings.length,1);
 assert.equal(a.warnings[0].falseExit.source,'gate');
 assert.equal(a.warnings[0].falseExit.handle,'false');
 assert.equal(a.warnings[0].falseExit.target,'kb');
 assert.equal(a.warnings[0].reachability,'alternative_path');
 assert.equal(a.warnings[0].reachabilityLabel,'另有路径可达');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','answer'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','kb'),
 ]);
 const a=analyze(p);
 assert.equal(a.ok,true);assert.equal(a.warnings.length,0);
 const twoEntries=plan([start,{id:'start2',type:'start',config:{}},extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','kb'),
 ]);
 assert.equal(analyze(twoEntries).warnings.length,0);
});
check(()=>{
 const base=()=>plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','kb'),
 ]);
 const variants=[
  p=>{delete p.nodes[2].config.cases[0].logical_operator},
  p=>{p.nodes[2].config.cases[0].logical_operator='or'},
  p=>{p.nodes[2].config.cases[0].conditions.push({variable_selector:['ext','__is_success'],varType:'number',comparison_operator:'=',value:'1'})},
  p=>{p.nodes[2].config.cases[0].conditions[0].value=1},
  p=>{p.nodes[2].config.cases[0].conditions[0].value='2'},
  p=>{p.nodes[2].config.cases[0].conditions[0].varType='string'},
  p=>{p.nodes[2].config.cases[0].conditions[0].comparison_operator='!='},
  p=>{p.nodes[2].config.cases[0].conditions[0].variable_selector=['other','__is_success']},
  p=>{p.nodes[2].config.cases[0].conditions[0].variable_selector=['ext','__reason']},
  p=>{p.nodes[2].config.cases[0].conditions[0].variable_selector=['ext','__is_success','x']},
  p=>{p.nodes[2].config.cases[0].conditions=[p.nodes[2].config.cases[0].conditions[0],{variable_selector:['ext','__is_success'],varType:'number',comparison_operator:'=',value:'1'}]},
  p=>{p.nodes[2].config.cases.push({case_id:'second',logical_operator:'and',conditions:[{variable_selector:['ext','__is_success'],varType:'number',comparison_operator:'=',value:'1'}]})},
  p=>{p.nodes[2].config.cases[0].conditions[0]=null},
 ];
 for(const mutate of variants){const p=base();mutate(p);assert.equal(analyze(p).warnings.length,0)}
 const nonGuard=plan([start,extractor('ext'),code('step'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','step'),
  e('step','source','kb'),
 ]);
 assert.equal(analyze(nonGuard).warnings.length,0);
 const multiSuccessor=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('ext','source','answer'),
  e('gate','success','answer'),
  e('gate','false','kb'),
 ]);
 assert.equal(analyze(multiSuccessor).warnings.length,0);
 const missingFalse=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
 ]);
 const missingAnalysis=analyze(missingFalse);
 assert.equal(missingAnalysis.ok,true);assert.equal(missingAnalysis.warnings.length,0);
});
check(()=>{
 const dupNodes=plan([start,extractor('ext'),extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),e('ext','source','gate'),e('gate','success','answer'),e('gate','false','kb'),
 ]);
 const dup=analyze(dupNodes);assert.equal(dup.ok,false);assert.equal(dup.warnings.length,0);
 const unknownEdge=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),e('ext','source','gate'),e('gate','success','answer'),e('gate','false','ghost'),
 ]);
 assert.equal(analyze(unknownEdge).ok,false);
 const badGate=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),e('ext','source','gate'),e('gate','success','answer'),e('gate','false','kb'),
 ]);
 badGate.nodes[2].config.cases=[];
 assert.equal(analyze(badGate).ok,false);
 const duplicateEdge=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),e('ext','source','gate'),e('gate','success','answer'),e('gate','false','kb'),e('gate','false','kb'),
 ]);
 assert.equal(analyze(duplicateEdge).ok,false);
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
 ]);
 const raw=text(p);
 const before=analyzeMissingBranches(raw,'advanced-chat');
 assert.equal(before.ok,true);assert.equal(before.warnings.length,0);
 assert.ok(before.candidates.some(c=>c.source==='gate'&&c.handle==='false'));
 const preview=planMissingEdge(raw,{source:'gate',handle:'false',target:'kb',appType:'advanced-chat'});
 assert.equal(preview.ok,true);
 assert.equal(preview.warnings.length,1);
 assert.deepEqual(preview.warnings[0].falseExit,{source:'gate',target:'kb',handle:'false'});
 assert.equal(preview.warnings[0].knowledgeNodeId,'kb');
 assert.equal(preview.warnings[0].reachability,'only_failure_exit');
 assert.equal(analyzeMissingBranches(raw,'advanced-chat').warnings.length,0);
 assert.equal(text(p),raw);
 const after=analyzeMissingBranches(preview.text,'advanced-chat');
 assert.equal(after.ok,true);assert.equal(after.warnings.length,1);
 assert.equal(after.candidates.length,0);
 const missingSuccess=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','false','kb'),
 ]);
 const rawSuccess=text(missingSuccess);
 assert.equal(analyzeMissingBranches(rawSuccess,'advanced-chat').warnings.length,0);
 const sameTarget=planMissingEdge(rawSuccess,{source:'gate',handle:'success',target:'kb',appType:'advanced-chat'});
 assert.equal(sameTarget.ok,true);assert.equal(sameTarget.warnings.length,1);
 assert.equal(sameTarget.warnings[0].reachability,'alternative_path');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','kb'),
 ]);
 p.nodes[2].config.cases[0].conditions[0].variable_selector=['ext','__is_success'];
 const raw=text(p);
 assert.equal(analyzeMissingBranches(raw,'advanced-chat').warnings.length,1);
 assert.equal(analyzeMissingBranches(raw,'workflow').warnings.length,1);
 assert.equal(analyzeMissingBranches(raw,'agent').ok,false);
});
check(()=>{
 const chainNodes=[start,extractor('ext'),gate('gate','ext'),answer('answer')];
 const chainEdges=[e('start','source','ext'),e('ext','source','gate'),e('gate','success','answer'),e('gate','false','n1')];
 for(let i=1;i<=20;i++)chainNodes.push(code('n'+i));
 for(let i=1;i<20;i++)chainEdges.push(e('n'+i,'source','n'+(i+1)));
 chainEdges.push(e('n20','source','kb'));
 chainNodes.push(kb('kb'));
 const long=plan(chainNodes,chainEdges);
 const a=analyze(long);
 assert.equal(a.warnings.length,1);
 const w=a.warnings[0];
 assert.equal(w.pathTotalSteps,21);assert.equal(w.pathTruncated,true);
 assert.equal(w.samplePath.length,MAX_EXTRACTION_PATH_STEPS);
 assert.equal(w.samplePath[0].target,'n1');
 assert.equal(w.samplePath.at(-1).target,'kb');
 assert.match(w.pathText,/省略/);assert.match(w.pathText,/n1/);assert.match(w.pathText,/kb/);
 assert.equal(w.reachability,'only_failure_exit');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),answer('answer'),code('a'),code('b'),kb('kb')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','answer'),
  e('gate','false','a'),
  e('a','source','b'),
  e('b','source','a'),
  e('b','source','kb'),
 ]);
 const a=analyze(p);
 assert.equal(a.warnings.length,1);
 assert.equal(a.warnings[0].pathTotalSteps,3);
 assert.deepEqual(a.warnings[0].samplePath,[
  {source:'gate',target:'a',handle:'false'},
  {source:'a',target:'b',handle:'source'},
  {source:'b',target:'kb',handle:'source'},
 ]);
 assert.equal(a.warnings[0].knowledgeNodeId,'kb');
 assert.equal(a.warnings[0].reachability,'only_failure_exit');
});
check(()=>{
 const p=plan([start,extractor('ext'),gate('gate','ext'),code('after'),code('step'),kb('k1'),kb('k2')],[
  e('start','source','ext'),
  e('ext','source','gate'),
  e('gate','success','after'),
  e('after','source','k1'),
  e('gate','false','step'),
  e('step','source','k1'),
  e('step','source','k2'),
 ]);
 const a=analyze(p);
 assert.equal(a.warnings.length,1);
 assert.equal(a.warnings[0].knowledgeNodeId,'k2');
 assert.equal(a.warnings[0].reachability,'only_failure_exit');
 assert.deepEqual(a.warnings[0].samplePath,[
  {source:'gate',target:'step',handle:'false'},
  {source:'step',target:'k2',handle:'source'},
 ]);
});
check(()=>{
 const nodes=[start],edges=[];
 const count=MAX_EXTRACTION_WARNINGS+1;
 for(let i=0;i<count;i++){
  nodes.push(extractor('ext'+i),gate('g'+i,'ext'+i),answer('ans'+i),kb('kb'+i));
  edges.push(e('start','source','ext'+i),e('ext'+i,'source','g'+i),e('g'+i,'success','ans'+i),e('g'+i,'false','kb'+i));
 }
 const a=analyze(plan(nodes,edges));
 assert.equal(a.ok,true);
 assert.equal(a.warnings.length,MAX_EXTRACTION_WARNINGS);
 assert.ok(a.warningNote.includes(String(MAX_EXTRACTION_WARNINGS)));
 assert.match(a.warningNote,/超过|上限/);
 assert.deepEqual(a.warnings.map(x=>x.extractorId),Array.from({length:MAX_EXTRACTION_WARNINGS},(_,i)=>'ext'+i));
});
console.log(JSON.stringify({passed,failed:0}));
