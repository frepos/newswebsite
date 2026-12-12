import {useEffect, useRef, useState} from 'react';
import {useInfiniteQuery, useQuery, useQueryClient} from '@tanstack/react-query';
import {useLocation, useNavigate} from 'react-router-dom';
import {api, fullDate, Icon} from './sdk';
import {BASE, feedParams, resolvedParams, shareReport, useBookmark, type Content, type Related, type Report, type Scope} from './data';
import {ErrorMessage, Rows} from './Feed';

function Image({source}:{source:string}){
  const [bad,setBad]=useState(false);
  return bad?null:<img className="nr-report-image" src={source} alt="" referrerPolicy="no-referrer" onError={()=>setBad(true)}/>;
}
export default function ReportReader({id,onOpen}:{id:string;onOpen:(report:Report,scope:Scope)=>void}){
  const loc=useLocation(),nav=useNavigate(),qc=useQueryClient(),scope=feedParams(loc.search).toString();
  const report=useQuery({queryKey:['newsreader','report',id],queryFn:({signal})=>api<Report>(BASE+'/reports/'+encodeURIComponent(id),{signal})});
  const content=useQuery({queryKey:['newsreader','reader',id],queryFn:({signal})=>api<Content>(BASE+'/reports/'+encodeURIComponent(id)+'/reader',{signal}),refetchInterval:q=>q.state.data?.pending?2000:false,staleTime:q=>q.state.data?.mode==='reader'?Infinity:0});
  const [order,setOrder]=useState<'newest'|'oldest'>('newest'),[note,setNote]=useState(''),[retrying,setRetrying]=useState(false);
  const bookmark=useBookmark(),opened=useRef('');
  const related=useInfiniteQuery({queryKey:['newsreader','related',id,scope,order],initialPageParam:0,
    queryFn:({pageParam,signal})=>api<Related>(BASE+'/reports/'+encodeURIComponent(id)+'/related?'+scope+'&order='+order+'&offset='+pageParam,{signal}),
    getNextPageParam:(last,pages)=>{const loaded=pages.reduce((n,p)=>n+p.items.length,0);return loaded<last.total?loaded:undefined;}});
  const coverage=related.data?.pages[0],art=report.data,body=content.data;
  useEffect(()=>{
    if(!art||opened.current===id)return;opened.current=id;
    void api(BASE+'/reports/'+encodeURIComponent(id)+'/opened',{method:'PUT'}).then(()=>qc.invalidateQueries({queryKey:['newsreader','feed']})).catch(()=>{});
  },[art,id,qc]);
  useEffect(()=>{
    if(!coverage)return;
    const p=new URLSearchParams(loc.search);
    if(p.has('start')&&p.has('end')&&p.has('through')&&p.has('sources'))return;
    nav(loc.pathname+'?'+resolvedParams(coverage),{replace:true,state:loc.state});
  },[coverage,loc.pathname,loc.search,loc.state,nav]);
  const source=body?.publisher_url||art?.url;
  const paragraphs=body?.paragraphs.length?body.paragraphs:art?.snippet?[art.snippet]:[];
  async function retry(){
    setRetrying(true);try{await api(BASE+'/reports/'+encodeURIComponent(id)+'/reader/retry',{method:'POST'});await content.refetch();}catch{setNote('دریافت متن انجام نشد. دوباره تلاش کنید.');}finally{setRetrying(false);}
  }
  return <main className="nr-main nr-reader" key={id}>
    {report.isError?<ErrorMessage retry={()=>report.refetch()}/>:!art?<p role="status" className="nr-empty">در حال باز کردن گزارش…</p>:<>
      <article className="nr-report">
        <div className="nr-meta"><bdi>{art.outlet}</bdi><time>{fullDate(art.published)}</time></div>
        <h1 dir="auto">{art.title}</h1>{body?.byline&&<p className="muted" dir="auto">{body.byline}</p>}
        {(body?.image||art.image)&&<Image key={body?.image||art.image!} source={body?.image||art.image!}/>}
        <div className="nr-report-body">{paragraphs.map((p,i)=><p key={i} dir="auto">{p}</p>)}</div>
        {body?.mode!=='reader'&&<div className="nr-preview">
          {body?.pending||content.isLoading?<p role="status">در حال دریافت متن کامل…</p>:<>
            <strong>پیش‌نمایش گزارش</strong><p>{body?.reason==='restricted'||art.paywall?'متن کامل در سایت رسانه در دسترس است.':'متن کامل دریافت نشد. نسخهٔ رسانه را باز کنید یا دوباره تلاش کنید.'}</p>
            {body?.reason!=='restricted'&&!art.paywall&&<button className="btn ghost" disabled={retrying} onClick={retry}>{retrying?'در حال دریافت…':'تلاش دوباره'}</button>}
          </>}
        </div>}
        <a className="nr-publisher-link" href={source} target="_blank" rel="noopener noreferrer"><Icon name="external" size={18}/>باز کردن در سایت رسانه</a>
        <div className="nr-report-actions">
          <button className="btn ghost" onClick={async()=>{try{if(await shareReport(art,source!)==='copied')setNote('پیوند کپی شد');}catch(e){if((e as Error).name!=='AbortError')setNote('اشتراک‌گذاری انجام نشد.');}}}><Icon name="share" size={19}/>اشتراک‌گذاری</button>
          <button className={'btn ghost'+(art.saved?' nr-saved':'')} aria-pressed={art.saved} disabled={bookmark.isPending} onClick={()=>bookmark.mutate({id,on:!art.saved},{onError:()=>setNote('ذخیره انجام نشد. اتصال را بررسی کنید.')})}><Icon name="bookmark" size={19} fill={art.saved}/>{art.saved?'حذف از ذخیره‌ها':'ذخیره'}</button>
        </div>
        {note&&<p className="nr-note" role="status">{note}</p>}
      </article>
      <section className="nr-related">
        <div className="nr-related-head"><h2>گزارش‌های مرتبط در فیلترهای شما</h2><label>ترتیب<select value={order} onChange={e=>setOrder(e.target.value as typeof order)}><option value="newest">تازه‌ترین</option><option value="oldest">از قدیمی به تازه</option></select></label></div>
        <p className="nr-related-hint">تاریخچهٔ گزارش‌های موجود در همین بازه، منابع و موضوع‌ها؛ ترتیب زمانی نشان‌دهندهٔ منبع اولیه نیست.</p>
        {related.isError?<ErrorMessage retry={()=>related.refetch()}/>:!coverage?<p role="status">در حال دریافت گزارش‌های مرتبط…</p>:coverage.total===0?<p className="nr-empty">در این فیلترها گزارش مرتبط دیگری وجود ندارد.</p>:<>
          <Rows items={related.data!.pages.flatMap(page=>page.items)} onOpen={item=>onOpen(item,coverage)}/>
          {related.hasNextPage&&<button className="btn ghost nr-more" disabled={related.isFetchingNextPage} onClick={()=>related.fetchNextPage()}>گزارش‌های مرتبط بیشتر</button>}
        </>}
      </section>
    </>}
  </main>;
}
