import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {useInfiniteQuery, useQuery} from '@tanstack/react-query';
import {api, ago, faNum, fullDate, Icon} from './sdk';
import {BASE, feedParams, resolvedParams, type Feed as FeedData, type Report, type Scope} from './data';
import ReaderDialog from './ReaderDialog';
import usePullRefresh from './usePullRefresh';

type Batch = {key:string; after:number; scope:Scope; total:number};
type FailedLoad = {batch?:Batch; report?:Report};

export function ErrorMessage({retry}:{retry:()=>void}) {
  return <div className="nr-empty" role="alert"><p>گزارش‌ها بارگذاری نشد. اتصال را بررسی کنید.</p><button className="btn ghost" onClick={retry}>تلاش دوباره</button></div>;
}
export function Rows({items,onOpen}:{items:Report[];onOpen:(report:Report)=>void}) {
  return <ul className="nr-rows">{items.map(report=><li key={report.id} data-report-id={report.id}>
    <button className="nr-row" onClick={()=>onOpen(report)}>
      <div className="nr-row-copy"><div className="nr-meta"><bdi>{report.outlet}</bdi><time title={fullDate(report.published)}>{ago(report.published)}</time></div>
        <h2 dir="auto">{report.title}</h2>{report.snippet&&<p dir="auto">{report.snippet}</p>}
      </div>
      {report.image&&<Thumbnail key={report.image} source={report.image}/>}
    </button>
  </li>)}</ul>;
}
function Thumbnail({source}:{source:string}){
  const [bad,setBad]=useState(false);
  return bad?null:<img src={source} alt="" loading="lazy" referrerPolicy="no-referrer" onError={()=>setBad(true)}/>;
}

export default function Feed({search,active,onOpen,onScope,pullEnabled,onRefresh}:{search:string;active:boolean;onOpen:(report:Report,scope:Scope)=>void;onScope:(scope:Scope)=>void;pullEnabled:boolean;onRefresh:()=>void}) {
  const params=feedParams(search), key=params.toString();
  const live=useQuery({queryKey:['newsreader','feed',key],queryFn:({signal})=>api<FeedData>(BASE+'/reports?'+params,{signal}),enabled:active,refetchInterval:active?20000:false});
  const [view,setView]=useState<{key:string;data:FeedData}>();
  const shown=view?.key===key?view.data:undefined;
  const [busy,setBusy]=useState(false),[failed,setFailed]=useState<FailedLoad>();
  const [batch,setBatch]=useState<Batch>();
  const main=useRef<HTMLElement>(null),anchor=useRef<{id:string;top:number}>();
  const pull=usePullRefresh(main,active&&pullEnabled&&!batch,onRefresh);
  const acknowledged=useRef(-1);
  const feedActive=useRef(active);feedActive.current=active;
  const requestKey=useRef(key);requestKey.current=key;
  useEffect(()=>{if(!shown&&live.data){setView({key,data:live.data});setFailed(undefined);}},[key,shown,live.data]);
  useEffect(()=>{if(shown)onScope(shown);},[shown,onScope]);
  useEffect(()=>{
    if(!active||!shown||shown.through<=acknowledged.current)return;
    const through=shown.through;acknowledged.current=through;
    void api(BASE+'/reading/visit',{method:'PUT',json:{through}}).catch(()=>{if(acknowledged.current===through)acknowledged.current=-1;});
  },[active,shown]);
  useEffect(()=>{
    setBatch(undefined);anchor.current=undefined;
    if(main.current)main.current.scrollTop=0;
  },[key]);
  useEffect(()=>{
    const close=()=>setBatch(undefined);
    window.addEventListener('popstate',close);
    return ()=>window.removeEventListener('popstate',close);
  },[]);
  useLayoutEffect(()=>{
    if(!active||!anchor.current||!main.current)return;
    const target=Array.from(main.current.querySelectorAll<HTMLElement>('[data-report-id]')).find(el=>el.dataset.reportId===anchor.current!.id);
    if(target)main.current.scrollTop+=target.getBoundingClientRect().top-anchor.current.top;
    anchor.current=undefined;
  },[shown,active]);
  const updates=useQuery<FeedData>({queryKey:['newsreader','incoming',key,shown?.through,live.data?.through],
    enabled:active&&!params.has('through')&&!!shown&&!!live.data&&live.data.through>shown.through,
    placeholderData:(previous,query)=>query?.queryKey[2]===key&&query.queryKey[3]===shown?.through?previous:undefined,
    queryFn:({signal})=>api<FeedData>(BASE+'/reports?'+new URLSearchParams({...Object.fromEntries(resolvedParams(live.data!)),after:String(shown!.through),limit:'1'}),{signal})});
  const batchParams=batch?resolvedParams(batch.scope):new URLSearchParams();
  if(batch)batchParams.set('after',String(batch.after));
  const pending=useInfiniteQuery({queryKey:['newsreader','batch',batchParams.toString()],enabled:active&&batch?.key===key,initialPageParam:0,
    queryFn:({pageParam,signal})=>api<FeedData>(BASE+'/reports?'+batchParams+'&offset='+pageParam,{signal}),
    getNextPageParam:(last,pages)=>{const loaded=pages.reduce((n,page)=>n+page.items.length,0);return loaded<last.total&&last.items.length?loaded:undefined;}});
  async function load(apply?:Batch,report?:Report){
    if(!shown||busy)return;
    setBusy(true);setFailed(undefined);
    try{
      let next:FeedData;
      if(apply){
        const fresh=await api<FeedData>(BASE+'/reports?'+resolvedParams(apply.scope));
        const wanted=Math.max(40,shown.items.length+apply.total);
        const items=[...fresh.items];
        while(items.length<Math.min(wanted,fresh.total)){
          const page=await api<FeedData>(BASE+'/reports?'+resolvedParams(fresh)+'&offset='+items.length);
          if(!page.items.length)break;items.push(...page.items);
        }
        next={...fresh,items};
      }else{
        const page=await api<FeedData>(BASE+'/reports?'+resolvedParams(shown)+'&offset='+shown.items.length);
        next={...shown,items:[...shown.items,...page.items],total:page.total};
      }
      if(requestKey.current!==key)return;
      if(apply&&main.current){
        const top=main.current.getBoundingClientRect().top;
        const first=Array.from(main.current.querySelectorAll<HTMLElement>('[data-report-id]')).find(el=>el.getBoundingClientRect().bottom>top);
        if(first)anchor.current={id:first.dataset.reportId!,top:first.getBoundingClientRect().top};
      }
      setView({key,data:next});
      if(apply&&document.activeElement?.closest('.nr-incoming'))main.current?.focus({preventScroll:true});
      if(report&&apply&&feedActive.current)onOpen(report,apply.scope);
    }catch{if(requestKey.current===key)setFailed({batch:apply,report});}finally{setBusy(false);}
  }
  function closeBatch(report?:Report){
    setBatch(undefined);
    if(batch&&pending.data)void load(batch,report);
  }
  const incoming=updates.data&&shown&&updates.data.through>shown.through?updates.data:undefined;
  const newCount=params.has('through')?0:incoming?.total??0;
  const enriched=new Map(live.data?.items.map(item=>[item.id,item]));
  const rows=shown?.items.map(item=>enriched.get(item.id)||item)||[];
  return <><main className="nr-main" ref={main} tabIndex={-1} hidden={!active}>
    <div className="nr-pull" aria-hidden="true" data-ready={pull>=80} style={{height:Math.min(pull/2,56),opacity:Math.min(pull/24,1)}}>
      <Icon name="refresh" size={22} style={{transform:`rotate(${Math.min(pull/80,1)*180}deg)`}}/>
    </div>
    {active&&(newCount>0||failed?.batch)&&<div className="nr-incoming">
      {failed?.batch?<button type="button" className="btn" onClick={()=>load(failed.batch,failed.report)}>تلاش دوباره برای افزودن گزارش‌ها</button>:
        <button type="button" className="btn nr-incoming-count" aria-haspopup="dialog" aria-label={`${faNum(newCount)} گزارش جدید`}
          aria-disabled={busy} onClick={event=>{
            if(!busy&&shown&&incoming){
              event.currentTarget.focus({preventScroll:true});
              setBatch({key,after:shown.through,scope:incoming,total:newCount});
            }
          }}><strong aria-live="polite">{faNum(newCount)}</strong><span>گزارش جدید</span></button>}
    </div>}
    {!shown?live.isError?<ErrorMessage retry={()=>live.refetch()}/>:<p className="nr-empty" role="status">در حال دریافت گزارش‌ها…</p>
      :!shown.items.length?<div className="nr-empty"><h2>گزارشی برای این فیلتر پیدا نشد</h2><p>بازه، منابع یا موضوع‌ها را در منو تغییر دهید.</p></div>
      :<Rows items={rows} onOpen={report=>onOpen(report,shown)}/>}
    {failed&&!failed.batch&&<ErrorMessage retry={()=>load()}/>}
    {shown&&shown.items.length<shown.total&&<button className="btn ghost nr-more" disabled={busy} onClick={()=>load()}>{busy?'در حال دریافت…':'گزارش‌های بیشتر'}</button>}
  </main>
  {active&&batch?.key===key&&<ReaderDialog title="گزارش‌های تازه" className="nr-incoming-dialog" onClose={()=>closeBatch()}>
    {pending.isError?<ErrorMessage retry={()=>pending.isFetchNextPageError?pending.fetchNextPage():pending.refetch()}/>:
      pending.isPending?<p role="status">در حال دریافت گزارش‌های تازه…</p>:
      !pending.data?.pages[0].total?<p>گزارش تازه‌ای در این فیلتر نیست.</p>:null}
    {!!pending.data?.pages[0].total&&<Rows items={pending.data.pages.flatMap(page=>page.items)} onOpen={report=>closeBatch(report)}/>}
    {pending.hasNextPage&&!pending.isError&&<button className="btn ghost nr-more" disabled={pending.isFetchingNextPage} onClick={()=>pending.fetchNextPage()}>گزارش‌های تازهٔ بیشتر</button>}
  </ReaderDialog>}
  </>;
}
