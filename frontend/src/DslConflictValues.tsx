type DiffSide={prefix:string;prefix_omitted:boolean;different:string;middle_length:number;different_omitted:boolean;suffix:string;suffix_omitted:boolean};
type DiffWindow={before_length:number;after_length:number;common_prefix:number;common_suffix:number;first_difference:number;context_limit:number;different_limit:number;before:DiffSide;after:DiffSide;note:string};
type SideKey='base'|'current'|'generated';
type PairKey='base_current'|'base_generated'|'current_generated';
type ValueState={kind:'missing'}|{kind:'exact';text:string;length:number}|{kind:'truncated';length:number;preview?:string};
type Comparison={values:Record<SideKey,ValueState>;windows:Record<PairKey,DiffWindow|null>|null;note:string};
export type ConflictValuesInput={base?:unknown;current?:unknown;generated?:unknown;comparison?:unknown};
const cp=(s:string)=>Array.from(s).length;
const safeInt=(v:unknown):v is number=>typeof v==='number'&&Number.isInteger(v)&&Number.isSafeInteger(v)&&v>=0;
const isRecord=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v);
const exactKeys=(o:Record<string,unknown>,keys:string[])=>Object.keys(o).length===keys.length&&keys.every(k=>Object.prototype.hasOwnProperty.call(o,k));
const sideLabels:Record<SideKey,string>={base:'生成基线',current:'当前草稿',generated:'本次生成'};
const pairLabels:Record<PairKey,string>={base_current:'基线→当前',base_generated:'基线→本次',current_generated:'当前→本次'};
const pairs:[PairKey,SideKey,SideKey][]=[['base_current','base','current'],['base_generated','base','generated'],['current_generated','current','generated']];
const legacyPreview=(legacy:Record<string,unknown>)=>exactKeys(legacy,['preview','truncated'])&&legacy.truncated===true&&typeof legacy.preview==='string'&&cp(legacy.preview)<=3000?legacy.preview:undefined;
const legacyPresent=(legacy:Record<string,unknown>)=>exactKeys(legacy,['value'])||legacyPreview(legacy)!==undefined;
function parseValue(raw:unknown,legacy:unknown):ValueState|null{
 if(!isRecord(raw)||!isRecord(legacy))return null;
 if(Object.prototype.hasOwnProperty.call(raw,'missing')){
  if(!exactKeys(raw,['missing'])||raw.missing!==true||!exactKeys(legacy,['missing'])||legacy.missing!==true)return null;
  return {kind:'missing'};
 }
 if(legacy.missing===true||!legacyPresent(legacy))return null;
 if(raw.truncated===false){
  if(!exactKeys(raw,['text','length','truncated'])||typeof raw.text!=='string'||!safeInt(raw.length)||raw.length===0||raw.length>3000||cp(raw.text)!==raw.length)return null;
  const text=raw.text,length=raw.length;
  return {kind:'exact',text,length};
 }
 if(raw.truncated===true){
  if(!exactKeys(raw,['length','truncated'])||!safeInt(raw.length)||raw.length<=3000)return null;
  const length=raw.length,preview=legacyPreview(legacy);
  return preview!==undefined?{kind:'truncated',length,preview}:{kind:'truncated',length};
 }
 return null;
}
function validSide(s:unknown,length:number,commonPrefix:number,commonSuffix:number,contextLimit:number,differentLimit:number):s is DiffSide{
 if(!isRecord(s)||!exactKeys(s,['prefix','prefix_omitted','different','middle_length','different_omitted','suffix','suffix_omitted']))return false;
 if(typeof s.prefix!=='string'||typeof s.suffix!=='string'||typeof s.different!=='string'||typeof s.prefix_omitted!=='boolean'||typeof s.suffix_omitted!=='boolean'||typeof s.different_omitted!=='boolean'||!safeInt(s.middle_length))return false;
 if(s.middle_length!==length-commonPrefix-commonSuffix)return false;
 if(cp(s.prefix)!==Math.min(commonPrefix,contextLimit)||s.prefix_omitted!==(commonPrefix>contextLimit))return false;
 if(cp(s.suffix)!==Math.min(commonSuffix,contextLimit)||s.suffix_omitted!==(commonSuffix>contextLimit))return false;
 if(s.different_omitted?s.middle_length<=differentLimit||cp(s.different)!==differentLimit:s.middle_length>differentLimit||cp(s.different)!==s.middle_length)return false;
 return true;
}
function parseWindow(raw:unknown,beforeLength:number,afterLength:number):DiffWindow|null{
 if(!isRecord(raw))return null;
 if(!exactKeys(raw,['before_length','after_length','common_prefix','common_suffix','first_difference','context_limit','different_limit','before','after','note']))return null;
 if(!safeInt(raw.before_length)||!safeInt(raw.after_length)||!safeInt(raw.common_prefix)||!safeInt(raw.common_suffix)||!safeInt(raw.first_difference)||!safeInt(raw.context_limit)||!safeInt(raw.different_limit))return null;
 const beforeLengthValue=raw.before_length,afterLengthValue=raw.after_length,commonPrefix=raw.common_prefix,commonSuffix=raw.common_suffix,firstDifference=raw.first_difference,contextLimit=raw.context_limit,differentLimit=raw.different_limit;
 if(beforeLengthValue!==beforeLength||afterLengthValue!==afterLength)return null;
 if(typeof raw.note!=='string'||!raw.note.trim()||raw.note.length>500)return null;
 const note=raw.note;
 if(contextLimit<1||contextLimit>200||differentLimit<1||differentLimit>400)return null;
 if(firstDifference!==commonPrefix||commonPrefix>Math.min(beforeLengthValue,afterLengthValue)||commonPrefix+commonSuffix>Math.min(beforeLengthValue,afterLengthValue))return null;
 if(beforeLengthValue===afterLengthValue&&beforeLengthValue===commonPrefix+commonSuffix)return null;
 const before=raw.before,after=raw.after;
 if(!validSide(before,beforeLengthValue,commonPrefix,commonSuffix,contextLimit,differentLimit)||!validSide(after,afterLengthValue,commonPrefix,commonSuffix,contextLimit,differentLimit))return null;
 if(before.prefix!==after.prefix||before.suffix!==after.suffix)return null;
 return {before_length:beforeLengthValue,after_length:afterLengthValue,common_prefix:commonPrefix,common_suffix:commonSuffix,first_difference:firstDifference,context_limit:contextLimit,different_limit:differentLimit,before,after,note};
}
function parseComparison(raw:unknown,conflict:ConflictValuesInput):Comparison|null{
 if(!isRecord(raw)||!exactKeys(raw,['version','values','windows','note']))return null;
 if(raw.version!==1||typeof raw.note!=='string'||!raw.note.trim()||raw.note.length>500)return null;
 if(!isRecord(raw.values)||!exactKeys(raw.values,['base','current','generated']))return null;
 const base=parseValue(raw.values.base,conflict.base),current=parseValue(raw.values.current,conflict.current),generated=parseValue(raw.values.generated,conflict.generated);
 if(!base||!current||!generated)return null;
 const values={base,current,generated};
 const hasLong=base.kind==='truncated'||current.kind==='truncated'||generated.kind==='truncated';
 if(!hasLong)return raw.windows===null?{values,windows:null,note:raw.note}:null;
 if(!isRecord(raw.windows)||!exactKeys(raw.windows,['base_current','base_generated','current_generated']))return null;
 const windows={} as Record<PairKey,DiffWindow|null>;
 for(const [key,left,right] of pairs){
  const leftValue=values[left],rightValue=values[right];
  if(leftValue.kind==='missing'||rightValue.kind==='missing'){
   if(raw.windows[key]!==null)return null;
   windows[key]=null;
  }else{
   const window=parseWindow(raw.windows[key],leftValue.length,rightValue.length);
   if(!window)return null;
   windows[key]=window;
  }
 }
 return {values,windows,note:raw.note};
}
function DiffSideText({side,emptyLabel}:{side:DiffSide;emptyLabel:string}){
 return <pre>{side.prefix_omitted&&'…（前文相同内容已省略）'}{side.prefix}{side.middle_length===0?<mark>{emptyLabel}</mark>:<mark>{side.different}</mark>}{side.different_omitted&&`…（不同部分中间省略${side.middle_length-cp(side.different)}个字符；差异中间也可能有相同内容）`}{side.suffix}{side.suffix_omitted&&'…（后文相同内容已省略）'}</pre>;
}
export default function DslConflictValues({conflict}:{conflict:ConflictValuesInput}){
 const parsed=parseComparison(conflict.comparison,conflict);
 return <details><summary>对照三份值</summary>{parsed?<>
  <p className="hint">{parsed.note}</p>
  <p className="hint">以下短值直接使用后台按键排序的紧凑 JSON 精确字符串（未经浏览器 JSON.parse/JSON.stringify 重新序列化）；缺失与显式 null 分开显示。</p>
  {(['base','current','generated'] as SideKey[]).map(key=>{const value=parsed.values[key];return <div key={key}><b>{sideLabels[key]}</b>{value.kind==='missing'?<pre>（缺失：该路径在后台值中不存在；缺失不是 null）</pre>:value.kind==='exact'?<><p className="hint">后台精确 JSON（{value.length}个Unicode字符）</p><pre>{value.text}</pre></>:<><p className="hint">长值不返回完整原文：完整后台 JSON 长度为 {value.length} 个Unicode字符{value.preview!==undefined?'；以下为有界截断预览，不是精确原文':''}</p>{value.preview!==undefined&&<pre>{value.preview}</pre>}</>}</div>})}
  {parsed.windows?<div className="candidate-diff-window"><b>首处真实差异窗口（三方两两对照）</b><p className="hint">位置和长度按后台按键排序的紧凑 JSON 文本（数组保持原顺序）的 Unicode 字符计，不是原文件偏移；窗口最多保留相同前文、后文各若干字符及有限差异片段，省略的相同前后文与差异中间可能包含相同内容，空变化段会明确标注；省略处请核对完整原文。窗口上限与长度见各窗口标签。</p>{pairs.map(([key,left,right])=>{const window=parsed.windows?.[key]??null;return <div key={key}><b>{pairLabels[key]}</b>{window?<><p className="hint">首处不同位置：第{window.first_difference+1}个JSON字符（{sideLabels[left]}长度{window.before_length}，{sideLabels[right]}长度{window.after_length}）；相同前文、后文各最多保留{window.context_limit}个字符，差异段最多显示{window.different_limit}个字符。</p><b>{sideLabels[left]}差异窗口</b><DiffSideText side={window.before} emptyLabel={window.before.middle_length===0?(window.after.middle_length>0?`（${sideLabels[left]}此变化段为空：纯新增）`:'（此侧无内容）'):''}/><b>{sideLabels[right]}差异窗口</b><DiffSideText side={window.after} emptyLabel={window.after.middle_length===0?(window.before.middle_length>0?`（${sideLabels[right]}此变化段为空：纯删除）`:'（此侧无内容）'):''}/><p className="hint">{window.note}</p></>:<p className="hint">一方缺失（缺失不是 null），不能按 JSON 文本生成差异窗口。</p>}</div>})}</div>:<p className="hint">三份值均为短值，已完整列出后台精确 JSON 文本；无需首处差异窗口。</p>}
 </>:<>
  <div className="callout amber" role="status">当前返回不含可核对的三方值附加结构（可能是旧响应或结构无效），以下保留旧预览；长值可能已截断，超过浏览器安全整数范围的数字可能被四舍五入，不能作为精确值或差异定位依据。请重新分析或核对完整原文。</div>
  <pre>{JSON.stringify({生成基线:conflict.base,当前草稿:conflict.current,本次生成:conflict.generated},null,2)}</pre>
 </>}</details>;
}
