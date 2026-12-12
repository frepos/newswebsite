import {useEffect, useRef, useState, type MouseEventHandler} from 'react';
import {useMutation} from '@tanstack/react-query';
import {api, faNum, Icon} from './sdk';
import {BASE, refreshDeadline, useStatus} from './data';
import ReaderDialog from './ReaderDialog';
import WorkflowGraph from './WorkflowGraph';

type StatusQuery = ReturnType<typeof useStatus>;
const TITLE='دریافت اخبار';
const OUTCOME:Record<string,string>={done:'انجام شد',warn:'با کاستی',error:'ناموفق'};
const RESULT_DURATION=5000;

export function useCollectionAction(status:StatusQuery){
  const locked=useRef(false);
  const [failureUntil,setFailureUntil]=useState(0),[error,setError]=useState(false);
  const request=useMutation({mutationFn:()=>api<{started:boolean}>(BASE+'/refresh',{method:'POST'}),
    onError:()=>{setFailureUntil(Date.now()+RESULT_DURATION);setError(true);},
    onSettled:async()=>{try{await status.refetch();}finally{locked.current=false;}}});
  useEffect(()=>{
    if(!error)return;
    const timer=window.setTimeout(()=>setError(false),Math.max(0,failureUntil-Date.now()));
    return ()=>window.clearTimeout(timer);
  },[error,failureUntil]);
  const busy=!!status.data?.busy||request.isPending;
  const enabled=!status.isError&&!!status.data?.collection_enabled&&!busy;
  function start(){
    if(!enabled||locked.current)return;
    locked.current=true;setError(false);setFailureUntil(0);request.mutate();
  }
  return {start,busy,enabled,error,failureUntil};
}
type CollectionAction=ReturnType<typeof useCollectionAction>;

export function RefreshRing({status,action,onOpen}:{status:StatusQuery;action:CollectionAction;onOpen:MouseEventHandler<HTMLButtonElement>}){
  const data=status.data;
  const busy=action.busy;
  const deadline=status.isError||busy?null:refreshDeadline(data,status.dataUpdatedAt);
  const last=data?.last;
  const resultUntil=busy?null:Math.max(action.failureUntil,data&&last&&Number.isFinite(data.server_time)
    ?status.dataUpdatedAt+(last.ended-data.server_time)*1000+RESULT_DURATION:0)||null;
  const [now,setNow]=useState(Date.now);
  const hasRecentResult=resultUntil!==null&&now<resultUntil;
  useEffect(()=>{
    if(deadline===null&&!hasRecentResult)return;
    setNow(Date.now());
    const timer=window.setInterval(()=>setNow(Date.now()),250);
    return ()=>window.clearInterval(timer);
  },[deadline,hasRecentResult]);
  const left=deadline===null?null:Math.max(0,deadline-now);
  const seconds=left===null?null:Math.ceil(left/1000);
  // A backend started before schedule_interval was added still provides the deadline.
  const interval=(data?.schedule_interval??60)*1000;
  const countdownDuration=deadline===null?0:deadline-Math.max(deadline-interval,resultUntil??0);
  const progress=left===null||left>=countdownDuration?0:1-left/countdownDuration;
  const resultStatus=hasRecentResult?(now<action.failureUntil?'error':last?.status):undefined;
  const result=resultStatus?(resultStatus==='done'?'success':'failure'):null;
  const description=busy?'در حال دریافت':resultStatus?(OUTCOME[resultStatus]??'ناموفق'):
    seconds===null?'':seconds>0?`دریافت بعدی تا ${faNum(seconds)} ثانیه`:'در انتظار دریافت';
  return <button type="button" className={'icon-btn nr-refresh'+(busy?' nr-refresh-busy':'')} aria-haspopup="dialog"
    aria-label={TITLE+(description?'، '+description:'')} title={description||TITLE} onClick={onOpen}>
    <Icon name={result==='success'?'check':result==='failure'?'close':'refresh'} size={20}
      className={'nr-refresh-icon'+(result?' nr-refresh-'+result:'')}/>
    {(busy||hasRecentResult||deadline!==null)&&<svg className="nr-refresh-ring" viewBox="0 0 44 44" aria-hidden="true">
      <circle cx="22" cy="22" r="18" className="nr-refresh-track"/>
      <circle cx="22" cy="22" r="18" className="nr-refresh-arc" pathLength="1" strokeDasharray={`${progress} 1`}
        visibility={progress>0?'visible':'hidden'}/>
    </svg>}
  </button>;
}

export function CollectionDialog({status,action:collection,onClose}:{status:StatusQuery;action:CollectionAction;onClose:()=>void}){
  const data=status.data;
  const busy=collection.busy;
  const action=<button type="button" className="btn nr-fetch-action" disabled={!collection.enabled}
    aria-busy={busy} onClick={collection.start}>دریافت کن<Icon name="refresh" size={16}/></button>;
  return <ReaderDialog title={TITLE} headerAction={action} className="nr-collection-dialog" onClose={onClose}>
    {status.isError?<p role="alert">وضعیت دریافت در دسترس نیست. <button className="btn ghost" onClick={()=>status.refetch()}>تلاش دوباره برای وضعیت</button></p>:
      data?.collection_enabled===false&&<p role="status">دریافت زنده غیرفعال است</p>}
    {collection.error&&<p className="err" role="alert">درخواست دریافت انجام نشد. دوباره تلاش کنید.</p>}
    <WorkflowGraph run={(busy?data?.current:data?.last)??undefined} busy={busy} jobs={data?.enrichment}/>
  </ReaderDialog>;
}
