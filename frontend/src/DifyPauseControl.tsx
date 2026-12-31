import {useEffect,useRef,useState} from 'react';

export const DIFY_PAUSE_BUTTON_TEXT='暂停后续请求';
export const DIFY_PAUSE_DELIVERED='暂停请求已送达；请主动刷新原任务并核实在途读取或写入的最终结果（可能成功或未知）；不会自动重试原操作。';
export const DIFY_PAUSE_FAILED='暂停请求失败';

const pausableLabels=new Set([
 '读取 Dify 配置依据',
 '读取 Dify 编辑草稿',
 '请求真实 Dify 导入',
 '读取草稿并准备发布Workflow',
 '读取草稿并准备发布Chatflow',
 '确认发布当前Workflow',
 '确认发布当前Chatflow',
 '确认创建并加密保存运行Key',
]);
export function isPausableDifyActivity(label:string){return pausableLabels.has(label);}

type Props={taskId:string;active:boolean;onPause:(taskId:string)=>Promise<unknown>};

export default function DifyPauseControl({taskId,active,onPause}:Props){
 const [status,setStatus]=useState<'idle'|'sending'|'delivered'|'error'>('idle');
 const [message,setMessage]=useState('');
 const mounted=useRef(true),attempt=useRef(0),busy=useRef(false),taskRef=useRef(taskId),prevActive=useRef(false),prevTask=useRef(taskId);
 taskRef.current=taskId;
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;attempt.current+=1}},[]);
 useEffect(()=>{
  if(prevTask.current!==taskId||(active&&!prevActive.current)){
   attempt.current+=1;
   busy.current=false;
   setStatus('idle');
   setMessage('');
  }
  prevTask.current=taskId;
  prevActive.current=active;
 },[taskId,active]);
 const click=async()=>{
  if(!active||!taskId||busy.current||status!=='idle')return;
  busy.current=true;
  const mine=++attempt.current,expectedTask=taskId;
  setStatus('sending');
  setMessage('');
  try{
   const result=await onPause(expectedTask);
   if(!mounted.current||attempt.current!==mine||taskRef.current!==expectedTask)return;
   if(!result||typeof result!=='object'||(result as {id?:unknown}).id!==expectedTask||(result as {status?:unknown}).status!=='paused')throw Error('暂停响应不属于原任务或未确认已暂停，请核对当前任务。');
   setStatus('delivered');
   setMessage(DIFY_PAUSE_DELIVERED);
  }catch(e){
   if(!mounted.current||attempt.current!==mine||taskRef.current!==expectedTask)return;
   setStatus('error');
   setMessage(`${DIFY_PAUSE_FAILED}：${e instanceof Error?e.message:'请核对后台状态。'} 原操作不会自动重试，在途写入仍可能成功或结果未知，请核对当前任务与 Dify 原始记录。`);
  }finally{
   if(mounted.current&&attempt.current===mine)busy.current=false;
  }
 };
 if(status==='idle'&&!active)return null;
 return <div className="dify-pause-control">
  {active&&status==='idle'&&<button type="button" className="secondary" onClick={()=>void click()}>{DIFY_PAUSE_BUTTON_TEXT}</button>}
  {status==='sending'&&<p role="status" className="hint">正在请求暂停，请等待原回执；不会自动重发。</p>}
  {message&&<p role={status==='error'?'alert':'status'} className={status==='error'?'callout amber':'callout'}>{message}</p>}
 </div>;
}
