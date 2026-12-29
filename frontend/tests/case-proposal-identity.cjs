const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const ts=require('../node_modules/typescript');
require.extensions['.ts']=(module,filename)=>module._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,filename);
const {
 proposalIdentityKey,
 checkProposalState,
 confirmationToken,
 canSubmitAdopt,
 proposalReceiptMatches,
}=require('../src/caseProposalIdentity.ts');

let passed=0;
function check(fn){fn();passed++}
const recordA={id:'proposal-a',task_id:'task-1',origin_revision:3,status:'proposed',proposal_token:'token-a',candidate:{items:[{id:'same',case:{name:'原规则',expectation:{mode:'manual',description:'旧'}}}]}};
const recordB={...recordA,id:'proposal-b',proposal_token:'token-b',candidate:{items:[{id:'same',case:{name:'换规则',expectation:{mode:'manual',description:'新'}}}]}};
const stateOf=(record=recordA,patch={})=>({task_id:'task-1',revision:3,record,can_adopt:true,stale:false,history:[],scope_note:'',blocker:null,...patch});
const expected={task_id:'task-1',revision:3};

check(()=>{
 const a=proposalIdentityKey('task-1',3,recordA);
 const b=proposalIdentityKey('task-1',3,recordB);
 assert.ok(a&&b&&a!==b);
 assert.notEqual(a,proposalIdentityKey('task-2',3,recordA));
 assert.notEqual(a,proposalIdentityKey('task-1',4,recordA));
 assert.equal(proposalIdentityKey('task-1',3,{...recordA,id:''}),null);
 assert.equal(proposalIdentityKey('task-1',3,{...recordA,proposal_token:''}),null);
 assert.equal(proposalIdentityKey('task-1',3,{...recordA,task_id:'task-2'}),null);
 assert.equal(proposalIdentityKey('task-1',3,null),null);
});

check(()=>{
 const ok=checkProposalState(stateOf(),expected);
 assert.equal(ok.ok,true);
 assert.equal(ok.identity,proposalIdentityKey('task-1',3,recordA));
 assert.equal(ok.adoptable,true);
 assert.equal(ok.historical,false);
 assert.equal(ok.readOnly,false);
});

check(()=>{
 assert.equal(checkProposalState(stateOf(),{task_id:'task-2',revision:3}).reason,'task_mismatch');
 assert.equal(checkProposalState(stateOf(),{task_id:'task-1',revision:4}).reason,'revision_mismatch');
 assert.equal(checkProposalState(stateOf(recordA,{task_id:undefined}),expected).reason,'invalid_response');
 assert.equal(checkProposalState(stateOf({...recordA,task_id:'task-2'}),expected).reason,'record_task_mismatch');
 assert.equal(checkProposalState(stateOf({...recordA,id:''}),expected).reason,'record_invalid');
 assert.equal(checkProposalState(stateOf({...recordA,proposal_token:''}),expected).reason,'record_invalid');
 assert.equal(checkProposalState(stateOf({...recordA,origin_revision:undefined}),expected).reason,'source_revision_invalid');
 assert.equal(checkProposalState(stateOf({...recordA,origin_revision:-1}),expected).reason,'source_revision_invalid');
 assert.equal(checkProposalState(null,expected).ok,false);
});

check(()=>{
 const stale=checkProposalState(stateOf(recordA,{stale:true}),expected);
 assert.equal(stale.ok,true);assert.equal(stale.readOnly,true);assert.equal(stale.adoptable,false);
 const blocked=checkProposalState(stateOf(recordA,{can_adopt:false}),expected);
 assert.equal(blocked.ok,true);assert.equal(blocked.readOnly,true);assert.equal(blocked.adoptable,false);
 const adopted=checkProposalState(stateOf({...recordA,status:'adopted'}),expected);
 assert.equal(adopted.ok,true);assert.equal(adopted.adoptable,false);
 const empty=checkProposalState(stateOf(null),expected);
 assert.equal(empty.ok,true);assert.equal(empty.identity,null);assert.equal(empty.adoptable,false);
});

check(()=>{
 const historical=checkProposalState(stateOf({...recordA,origin_revision:2}),expected);
 assert.equal(historical.ok,true);
 assert.equal(historical.historical,true);
 assert.equal(historical.readOnly,true);
 assert.equal(historical.adoptable,false);
 assert.equal(historical.identity,proposalIdentityKey('task-1',3,recordA));
});

check(()=>{
 const idA=proposalIdentityKey('task-1',3,recordA),idB=proposalIdentityKey('task-1',3,recordB);
 const tokenA=confirmationToken(idA,['same']);
 assert.ok(tokenA);
 assert.equal(tokenA,confirmationToken(idA,['same','same']));
 assert.notEqual(tokenA,confirmationToken(idA,['same','other']));
 assert.notEqual(tokenA,confirmationToken(idB,['same']));
 assert.equal(confirmationToken(idA,[]),'');
 assert.equal(confirmationToken(null,['same']),'');
 const submit={identity:idA,selected:['same'],acknowledged:true,confirmed:tokenA,adoptable:true};
 assert.equal(canSubmitAdopt(submit),true);
 assert.equal(canSubmitAdopt({...submit,acknowledged:false}),false);
 assert.equal(canSubmitAdopt({...submit,selected:[]}),false);
 assert.equal(canSubmitAdopt({...submit,selected:['same','other']}),false);
 assert.equal(canSubmitAdopt({...submit,confirmed:confirmationToken(idA,[])}),false);
 assert.equal(canSubmitAdopt({...submit,adoptable:false}),false);
 assert.equal(canSubmitAdopt({...submit,identity:idB}),false);
});

check(()=>{
 const receipt={id:'task-1',revision:3};
 const adopted={id:'task-1',revision:4};
 assert.equal(proposalReceiptMatches('generate',receipt,expected),true);
 assert.equal(proposalReceiptMatches('adopt',adopted,expected),true);
 assert.equal(proposalReceiptMatches('adopt',receipt,expected),false);
 assert.equal(proposalReceiptMatches('generate',adopted,expected),false);
 assert.equal(proposalReceiptMatches('adopt',{id:'task-2',revision:4},expected),false);
 assert.equal(proposalReceiptMatches('adopt',{id:'task-1',revision:'4'},expected),false);
 assert.equal(proposalReceiptMatches('adopt',null,expected),false);
});

check(()=>{
 const source=fs.readFileSync(path.join(__dirname,'..','src','CaseProposalPanel.tsx'),'utf8');
 assert.ok(source.includes('checkProposalState'));
 assert.ok(source.includes('confirmationToken'));
 assert.ok(source.includes('canSubmitAdopt'));
 assert.ok(source.includes('proposalReceiptMatches'));
 assert.ok(source.includes('刷新查看'));
 assert.ok(source.includes("clearChoice({id,rev,epoch})"));
});

console.log(JSON.stringify({passed,failed:0}));
