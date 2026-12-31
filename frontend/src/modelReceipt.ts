export type ModelIdentity={provider:string;model:string};
export type ParameterReceiptExpectation={environmentId:string;provider:string;model:string;connectionRevision:string|null};
export type ModelCatalogCheck<T>= {ok:true;connectionRevision:string|null;models:T[]} | {ok:false;error:string};
export type ParameterRulesCheck<T>= {ok:true;rules:T[]} | {ok:false;error:string};
const reRead='请重新读取 Dify 实际模型。';
function isRecord(value:unknown):value is Record<string,unknown>{return typeof value==='object'&&value!==null&&!Array.isArray(value);}
function isLegacyRevision(value:unknown){return value===null||value===undefined;}
function isValidRevision(value:unknown):value is string{return typeof value==='string'&&value.trim().length>0&&value.length<=200;}
export function normalizeConnectionRevision(value:unknown):{ok:true;value:string|null}|{ok:false}{
 if(isLegacyRevision(value))return {ok:true,value:null};
 if(isValidRevision(value))return {ok:true,value};
 return {ok:false};
}
export function sameConnectionRevision(a:unknown,b:unknown):boolean{
 const left=normalizeConnectionRevision(a),right=normalizeConnectionRevision(b);
 return left.ok&&right.ok&&left.value===right.value;
}
export function validateModelCatalog<T>(body:unknown,environmentId:string):ModelCatalogCheck<T>{
 if(!isRecord(body))return {ok:false,error:`模型目录格式不正确；${reRead}`};
 if(body.environment_id!==environmentId)return {ok:false,error:`模型目录回执的环境与当前环境不一致，已拒绝本次结果；${reRead}`};
 if(body.source!=='console')return {ok:false,error:`模型目录回执来源不是 console，已拒绝本次结果；${reRead}`};
 if(body.model_type!=='llm')return {ok:false,error:`模型目录回执不是 llm 模型目录，已拒绝本次结果；${reRead}`};
 const revision=normalizeConnectionRevision(body.connection_revision);
 if(!revision.ok)return {ok:false,error:`模型目录回执缺少有效的连接版本，已拒绝本次结果；${reRead}`};
 if(!Array.isArray(body.data))return {ok:false,error:`模型目录格式不正确；${reRead}`};
 const seen=new Set<string>();
 for(const row of body.data){
  if(!isRecord(row)||typeof row.provider!=='string'||!row.provider||typeof row.model!=='string'||!row.model)return {ok:false,error:`模型目录格式不正确；${reRead}`};
  const identity=JSON.stringify([row.provider,row.model]);
  if(seen.has(identity))return {ok:false,error:`模型目录包含重复的模型身份，已拒绝本次结果；${reRead}`};
  seen.add(identity);
 }
 return {ok:true,connectionRevision:revision.value,models:body.data as T[]};
}
export function validateParameterReceiptAndRules<T>(body:unknown,expected:ParameterReceiptExpectation):ParameterRulesCheck<T>{
 if(!isRecord(body))return {ok:false,error:`模型参数规则格式不正确；${reRead}`};
 if(body.environment_id!==expected.environmentId)return {ok:false,error:`参数规则回执的环境与当前环境不一致，已拒绝本次结果；${reRead}`};
 if(body.source!=='console')return {ok:false,error:`参数规则回执来源不是 console，已拒绝本次结果；${reRead}`};
 if(body.provider!==expected.provider||body.model!==expected.model)return {ok:false,error:`参数规则回执的供应商或模型与当前选择不一致，已拒绝本次结果；${reRead}`};
 if(!sameConnectionRevision(body.connection_revision,expected.connectionRevision))return {ok:false,error:`模型目录与参数规则的连接版本不一致，已拒绝本次结果；${reRead}`};
 if(!Array.isArray(body.data))return {ok:false,error:`模型参数规则格式不正确；${reRead}`};
 const seen=new Set<string>();
 for(const rule of body.data){
  if(!isRecord(rule)||typeof rule.name!=='string'||!rule.name)return {ok:false,error:`模型参数规则格式不正确；${reRead}`};
  if(seen.has(rule.name))return {ok:false,error:`模型参数规则包含重复名称，已拒绝本次结果；${reRead}`};
  seen.add(rule.name);
 }
 return {ok:true,rules:body.data as T[]};
}
