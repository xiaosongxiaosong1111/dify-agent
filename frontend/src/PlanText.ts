import {MISSING_BRANCH_MAX_TEXT,scanJsonPaths} from './missingBranch';
export type PlanFieldIssue='duplicate'|'boundary';
export type PlanTextInspection=
 |{kind:'empty'}
 |{kind:'invalid'}
 |{kind:'field_issue';issue:PlanFieldIssue}
 |{kind:'ok';parsed:unknown};
export function planFieldIssueMessage(issue:PlanFieldIssue):string{
 return issue==='duplicate'
  ?'流程计划原文在同一对象内存在重复字段（含转义后同名），无法无损转换为对象；已停用图预览和节点结构编辑，不能直接保存为有效计划。请保留原文在高级 JSON 编辑器或后台只读检查中核对并修正。'
  :'流程计划原文超过可靠扫描边界（文本过大或嵌套过深），无法安全核对字段；已停用图预览和节点结构编辑，不能直接保存为有效计划。请保留原文在高级 JSON 编辑器或后台只读检查中核对并修正。';
}
export function inspectPlanText(text:unknown):PlanTextInspection{
 if(typeof text!=='string'||!text.trim())return {kind:'empty'};
 if(text.length>MISSING_BRANCH_MAX_TEXT)return {kind:'field_issue',issue:'boundary'};
 let parsed:unknown;
 try{parsed=JSON.parse(text)}catch{return {kind:'invalid'}}
 const scanned=scanJsonPaths(text,[]);
 if(!scanned.ok){
  if(scanned.limited||scanned.error==='JSON 嵌套超过限制')return {kind:'field_issue',issue:'boundary'};
  if(scanned.error.startsWith('存在重复键'))return {kind:'field_issue',issue:'duplicate'};
 }
 return {kind:'ok',parsed};
}
export function unsafePlanNumbers(value:unknown):boolean{
 const stack=[value];let count=0;while(stack.length){if(++count>100000)return true;const v=stack.pop();if(typeof v==='number'&&(!Number.isFinite(v)||Number.isInteger(v)&&!Number.isSafeInteger(v)))return true;if(v&&typeof v==='object'){const values=Object.values(v);if(values.length>100000-count-stack.length)return true;for(const item of values)stack.push(item)}}return false;
}
export function exactPlanText(plan:unknown,text:unknown):string|null{
 if(typeof text!=='string')return null;
 try{if(JSON.stringify(JSON.parse(text))===JSON.stringify(plan))return text}catch{}
 throw Error('计划原文与返回结构不一致，未使用可能舍入的对象替代。');
}
