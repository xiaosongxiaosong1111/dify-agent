import {MISSING_BRANCH_MAX_TEXT} from './missingBranch';

const MAX_NUMBER_DEPTH=128,MAX_NUMBER_TOKENS=100000,MAX_EDIT_DEPTH=256,MAX_PATH_COST=1000000;
const LIMITED={limited:true},INVALID={limited:false};

type ArrayContainer={ids:Set<string>;duplicate:boolean};
type PathNode={parent:PathNode|null;kind:'key'|'index'|'id';entry:string;container?:ArrayContainer};
type RawNumberToken={node:PathNode|null;start:number;end:number;lexeme:string;value:number;floatLexeme:boolean;lossy:boolean};

export type PlanNumberToken={
 path:string;start:number;end:number;lexeme:string;value:number;floatLexeme:boolean;lossy:boolean;preservable:boolean;
};
export type PlanNumberScan=
 |{ok:true;tokens:PlanNumberToken[];lossy:boolean}
 |{ok:false;limited:boolean};

function decimalMeaning(text:string):string|null{
 const match=/^(-?)([0-9]+)(?:\.([0-9]+))?(?:[eE]([+-]?[0-9]+))?$/.exec(text);
 if(!match)return null;
 const fraction=match[3]||'',raw=match[2]+fraction;
 let start=0;while(start<raw.length&&raw.charCodeAt(start)===48)start++;
 if(start>=raw.length)return '0';
 const significant=raw.slice(start);
 let end=significant.length;while(end>0&&significant.charCodeAt(end-1)===48)end--;
 const digits=significant.slice(0,end),scale=Number(match[4]||0)-fraction.length+significant.length-digits.length;
 return Number.isSafeInteger(scale)?match[1]+digits+'e'+scale:null;
}

export function lossyPlanNumberLexeme(lexeme:string,value:number):boolean{
 if(!Number.isFinite(value))return false;
 if(Number.isInteger(value)&&!Number.isSafeInteger(value))return false;
 const original=decimalMeaning(lexeme);
 return original===null||original!==decimalMeaning(JSON.stringify(value));
}

/** Linear scan of JSON number lexemes; quoted strings (including escapes) are skipped and never treated as numbers. */
export function scanPlanNumberTokens(text:unknown):PlanNumberScan{
 if(typeof text!=='string'||text.length>MISSING_BRANCH_MAX_TEXT)return {ok:false,limited:true};
 const source=text,len=source.length,rawTokens:RawNumberToken[]=[];
 const number=/-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/y;
 const isWs=(c:string)=>c===' '||c==='\t'||c==='\n'||c==='\r';
 let pos=0,lossy=false;
 const fail=(limited:boolean):never=>{throw limited?LIMITED:INVALID};
 const skipWs=()=>{while(pos<len&&isWs(source[pos]))pos++};
 const readString=()=>{
  if(source[pos]!=='"')throw INVALID;
  pos++;
  while(pos<len){
   const c=source[pos];
   if(c==='\\'){pos+=2;continue}
   if(c==='"'){pos++;return}
   pos++;
  }
  throw INVALID;
 };
 const readNumber=(node:PathNode|null)=>{
  number.lastIndex=pos;
  const match=number.exec(source);
  if(!match)throw INVALID;
  const lexeme=match[0],start=pos;
  pos=number.lastIndex;
  if(rawTokens.length>=MAX_NUMBER_TOKENS)fail(true);
  const value=Number(lexeme),tokenLossy=lossyPlanNumberLexeme(lexeme,value);
  if(tokenLossy)lossy=true;
  rawTokens.push({node,start,end:pos,lexeme,value,floatLexeme:/[.eE]/.test(lexeme),lossy:tokenLossy});
 };
 function scanValue(depth:number,node:PathNode|null,element?:{node:PathNode;container:ArrayContainer}):void{
  if(depth>MAX_NUMBER_DEPTH)fail(true);
  skipWs();
  if(pos>=len)throw INVALID;
  const c=source[pos];
  if(c==='"'){readString();return}
  if(c==='{'){scanObject(depth,node,element);return}
  if(c==='['){scanArray(depth,node);return}
  if(c==='-'||c>='0'&&c<='9'){readNumber(node);return}
  if(c==='t'){if(source.startsWith('true',pos)){pos+=4;return}throw INVALID}
  if(c==='f'){if(source.startsWith('false',pos)){pos+=5;return}throw INVALID}
  if(c==='n'){if(source.startsWith('null',pos)){pos+=4;return}throw INVALID}
  throw INVALID;
 }
 function scanObject(depth:number,node:PathNode|null,element?:{node:PathNode;container:ArrayContainer}):void{
  pos++;
  skipWs();
  if(source[pos]==='}'){pos++;return}
  let hasId=false,nodeId='';
  while(true){
   skipWs();
   if(source[pos]!=='"')throw INVALID;
   const keyStart=pos;
   readString();
   let parsedKey:unknown=null;
   try{parsedKey=JSON.parse(source.slice(keyStart,pos))}catch(e){if(e===LIMITED||e===INVALID)throw e;throw INVALID}
   if(typeof parsedKey!=='string')throw INVALID;
   skipWs();
   if(source[pos]!==':')throw INVALID;
   pos++;
   skipWs();
   if(element&&!hasId&&parsedKey==='id'&&source[pos]==='"'){
    const valueStart=pos;
    readString();
    let parsedValue:unknown=null;
    try{parsedValue=JSON.parse(source.slice(valueStart,pos))}catch(e){if(e===LIMITED||e===INVALID)throw e;throw INVALID}
    if(typeof parsedValue==='string'){hasId=true;nodeId=parsedValue}
   }else{
    const keyNode:PathNode={parent:node,kind:'key',entry:JSON.stringify(parsedKey) as string};
    scanValue(depth+1,keyNode);
   }
   skipWs();
   if(source[pos]===','){pos++;continue}
   if(source[pos]==='}'){pos++;break}
   throw INVALID;
  }
  if(element&&hasId){
   const container=element.container;
   if(container.ids.has(nodeId))container.duplicate=true;else container.ids.add(nodeId);
   element.node.kind='id';
   element.node.entry=JSON.stringify({node:nodeId}) as string;
   element.node.container=container;
  }
 }
 function scanArray(depth:number,node:PathNode|null):void{
  pos++;
  skipWs();
  if(source[pos]===']'){pos++;return}
  let index=0;
  const container:ArrayContainer={ids:new Set(),duplicate:false};
  while(true){
   const elementNode:PathNode={parent:node,kind:'index',entry:String(index)};
   index++;
   scanValue(depth+1,elementNode,{node:elementNode,container});
   skipWs();
   if(source[pos]===','){pos++;continue}
   if(source[pos]===']'){pos++;return}
   throw INVALID;
  }
 }
 try{
  skipWs();
  if(pos>=len)throw INVALID;
  scanValue(0,null);
  skipWs();
  if(pos!==len)throw INVALID;
  const lengthCache=new Map<PathNode,number>();
  const nodeLength=(node:PathNode):number=>{
   const cached=lengthCache.get(node);
   if(cached!==undefined)return cached;
   const length=node.parent===null?node.entry.length+2:nodeLength(node.parent)+1+node.entry.length;
   lengthCache.set(node,length);
   return length;
  };
  let pathCost=0;
  for(const token of rawTokens){
   pathCost+=token.node===null?2:nodeLength(token.node);
   if(pathCost>MAX_PATH_COST)return {ok:false,limited:true};
  }
  const pathText=(node:PathNode|null)=>{
   if(!node)return '[]';
   const entries:string[]=[];
   for(let item:PathNode|null=node;item;item=item.parent)entries.push(item.entry);
   entries.reverse();
   return '['+entries.join(',')+']';
  };
  const ambiguous=(node:PathNode|null)=>{
   for(let item:PathNode|null=node;item;item=item.parent)if(item.kind==='id'&&item.container?.duplicate)return true;
   return false;
  };
  const tokens:PlanNumberToken[]=rawTokens.map(token=>({
   path:pathText(token.node),start:token.start,end:token.end,lexeme:token.lexeme,
   value:token.value,floatLexeme:token.floatLexeme,lossy:token.lossy,preservable:!ambiguous(token.node),
  }));
  return {ok:true,tokens,lossy};
 }catch(e){
  if(e===LIMITED)return {ok:false,limited:true};
  if(e===INVALID)return {ok:false,limited:false};
  throw e;
 }
}

/** Serializes an edited plan, retaining original float lexemes only at unchanged paths and equal numeric values. */
export function planTextAfterEdit(originalText:string,plan:unknown):string{
 const scanned=scanPlanNumberTokens(originalText);
 if(!scanned.ok||scanned.lossy)throw Error('计划原文含无法精确回读的数字，未覆盖原文；请保留原文在高级 JSON 编辑器修正。');
 for(const token of scanned.tokens)if(!Number.isFinite(token.value)||Number.isInteger(token.value)&&!Number.isSafeInteger(token.value))throw Error('计划原文含超出浏览器安全范围的数字，未覆盖原文；请保留原文在高级 JSON 编辑器修正。');
 const preserved=new Map<string,PlanNumberToken>();
 for(const token of scanned.tokens)if(token.floatLexeme&&token.preservable)preserved.set(token.path,token);
 const parts:string[]=[];
 const entries:string[]=[];let pathLength=2,pathCost=0;
 const pushPath=(entry:string)=>{entries.push(entry);pathLength+=entry.length+(entries.length>1?1:0)};
 const popPath=()=>{const entry=entries.pop() as string;pathLength-=entry.length+(entries.length>0?1:0)};
 const write=(value:unknown,indent:string,depth:number)=>{
  if(depth>MAX_EDIT_DEPTH)throw Error('计划结构嵌套过深，未覆盖原文；请保留原文在高级 JSON 编辑器修正。');
  if(value===null){parts.push('null');return}
  if(typeof value==='string'){parts.push(JSON.stringify(value) as string);return}
  if(typeof value==='number'){
   if(!Number.isFinite(value))throw Error('计划结构包含非有限数字，未覆盖原文；请保留原文在高级 JSON 编辑器修正。');
   pathCost+=pathLength;
   if(pathCost>MAX_PATH_COST)throw Error('计划结构路径过大，未覆盖原文；请保留原文在高级 JSON 编辑器修正。');
   const token=preserved.size?preserved.get('['+entries.join(',')+']'):undefined;
   if(token&&Object.is(value,token.value)){parts.push(token.lexeme);return}
   parts.push(JSON.stringify(value) as string);return;
  }
  if(typeof value==='boolean'){parts.push(value?'true':'false');return}
  if(typeof value==='bigint')throw Error('计划结构包含无法序列化的数值，未覆盖原文；请保留原文在高级 JSON 编辑器修正。');
  if(Array.isArray(value)){
   if(!value.length){parts.push('[]');return}
   let duplicateIds=false;
   const seenIds=new Set<string>();
   for(const item of value){
    if(item&&typeof item==='object'&&!Array.isArray(item)){
     const id=(item as Record<string,unknown>).id;
     if(typeof id==='string'){if(seenIds.has(id)){duplicateIds=true;break}seenIds.add(id)}
    }
   }
   parts.push('[\n');
   const childIndent=indent+'  ';
   for(let i=0;i<value.length;i++){
    if(i)parts.push(',\n');
    parts.push(childIndent);
    const item=value[i];
    if(item===undefined||typeof item==='function'||typeof item==='symbol'){parts.push('null');continue}
    let entry=String(i);
    if(!duplicateIds&&item&&typeof item==='object'&&!Array.isArray(item)){
     const id=(item as Record<string,unknown>).id;
     if(typeof id==='string')entry=JSON.stringify({node:id}) as string;
    }
    pushPath(entry);
    write(item,childIndent,depth+1);
    popPath();
   }
   parts.push('\n'+indent+']');
   return;
  }
  if(typeof value==='object'){
   const record=value as Record<string,unknown>;
   const keys=Object.keys(record).filter(key=>{const item=record[key];return item!==undefined&&typeof item!=='function'&&typeof item!=='symbol'});
   if(!keys.length){parts.push('{}');return}
   parts.push('{\n');
   const childIndent=indent+'  ';
   for(let i=0;i<keys.length;i++){
    const key=keys[i];
    if(i)parts.push(',\n');
    parts.push(childIndent+(JSON.stringify(key) as string)+': ');
    pushPath(JSON.stringify(key) as string);
    write(record[key],childIndent,depth+1);
    popPath();
   }
   parts.push('\n'+indent+'}');
   return;
  }
  throw Error('计划结构无法序列化，未覆盖原文；请保留原文在高级 JSON 编辑器修正。');
 };
 write(plan,'',0);
 return parts.join('');
}
