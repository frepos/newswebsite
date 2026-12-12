import {useCallback, useEffect, useRef, useState, type MouseEvent} from 'react';
import {useInfiniteQuery, useQueryClient} from '@tanstack/react-query';
import {useLocation, useNavigate} from 'react-router-dom';
import {api, Icon} from './sdk';
import {BASE, feedParams, resolvedParams, useSources, useStatus, type Report, type Scope} from './data';
import Feed, {ErrorMessage, Rows} from './Feed';
import Drawer from './Drawer';
import InstallMenuItem from './InstallMenuItem';
import ReportReader from './ReportReader';
import ReaderDialog from './ReaderDialog';
import {CollectionDialog, RefreshRing, useCollectionAction} from './Collection';
import type {Calendar} from './calendar';
import {APP_TITLE,MENU_TITLE} from './labels';
import './reader.css';

function Saved({onOpen}:{onOpen:(report:Report)=>void}){
  const q=useInfiniteQuery({queryKey:['newsreader','saved'],initialPageParam:0,
    queryFn:({pageParam,signal})=>api<{items:Report[];total:number}>(BASE+'/saved?offset='+pageParam,{signal}),
    getNextPageParam:(last,pages)=>{const loaded=pages.reduce((n,p)=>n+p.items.length,0);return loaded<last.total?loaded:undefined;}});
  return <main className="nr-main">{q.isError?<ErrorMessage retry={()=>q.refetch()}/>:!q.data?<p className="nr-empty" role="status">در حال دریافت ذخیره‌ها…</p>:!q.data.pages[0].total?<div className="nr-empty"><h2>هنوز گزارشی ذخیره نکرده‌اید</h2><p>از نشانک زیر هر گزارش استفاده کنید.</p></div>:<>
    <p className="nr-saved-hint">گزارش‌های ذخیره‌شده، مستقل از فیلترهای صفحهٔ اصلی</p><Rows items={q.data.pages.flatMap(p=>p.items)} onOpen={onOpen}/>
    {q.hasNextPage&&<button className="btn ghost nr-more" disabled={q.isFetchingNextPage} onClick={()=>q.fetchNextPage()}>ذخیره‌های بیشتر</button>}
  </>}</main>;
}

export default function ReaderApp({onLogout,signingOut,logoutError}:{
  onLogout:()=>void; signingOut:boolean; logoutError:boolean;
}){
  const loc=useLocation(),nav=useNavigate(),qc=useQueryClient(),sources=useSources();
  const [drawer,setDrawer]=useState<'filters'|'loading'|null>(null),[scope,setScope]=useState<Scope>();
  const [collection,setCollection]=useState(false);
  const [calendar,setCalendar]=useState<Calendar>('persian');
  const status=useStatus(collection);
  const collectionAction=useCollectionAction(status);
  const isFeed=loc.pathname==='/newsreader'||loc.pathname==='/newsreader/',isSaved=loc.pathname==='/newsreader/saved';
  const match=loc.pathname.match(/^\/newsreader\/read\/([^/]+)$/), id=match?decodeURIComponent(match[1]):null;
  const lastFeed=useRef('');if(isFeed)lastFeed.current=loc.search;
  const remember=useCallback((value:Scope)=>setScope(value),[]);
  const previous=useRef<string>();
  useEffect(()=>{
    const version=status.data?`${status.data.watermark}:${status.data.content_version}`:undefined;
    if(previous.current&&version&&previous.current!==version)void qc.invalidateQueries({predicate:q=>q.queryKey[0]==='newsreader'&&['feed','report','reader','related'].includes(String(q.queryKey[1]))});
    previous.current=version;
  },[status.data?.watermark,status.data?.content_version,qc]);
  useEffect(()=>{if(!isFeed&&!isSaved&&!id)nav('/newsreader',{replace:true});},[isFeed,isSaved,id,nav]);
  useEffect(()=>{
    const close=()=>{setDrawer(null);setCollection(false);};
    window.addEventListener('popstate',close);
    return ()=>window.removeEventListener('popstate',close);
  },[]);
  useEffect(()=>{
    if(drawer==='loading'&&sources.data&&!collection)setDrawer('filters');
  },[drawer,sources.data,collection]);
  function showCollection(event:MouseEvent<HTMLButtonElement>){
    event.currentTarget.focus({preventScroll:true});
    setCollection(true);
    void status.refetch();
  }
  function open(report:Report,resolved?:Scope){
    const params=resolved?resolvedParams(resolved):scope?resolvedParams(scope):feedParams(lastFeed.current);
    nav('/newsreader/read/'+encodeURIComponent(report.id)+'?'+params,{state:{from:loc.pathname+loc.search,feed:'/newsreader'+lastFeed.current}});
  }
  function back(){
    const from=loc.state?.from;
    if(typeof from==='string'&&from.startsWith('/newsreader')&&from!==loc.pathname+loc.search){nav(-1);return;}
    nav('/newsreader'+(lastFeed.current||loc.search),{replace:true});
  }
  return <div className="nr-app" dir="rtl">
    <header className="nr-header"><div className="nr-header-actions">
      {!isFeed&&<button className="icon-btn nr-back" aria-label="بازگشت" onClick={back}><Icon name="back"/></button>}
      <RefreshRing status={status} action={collectionAction} onOpen={showCollection}/>
    </div>
      <div className="nr-title">
        <h1>{isSaved?'ذخیره‌ها':id?'گزارش':APP_TITLE}</h1>
      </div>
      <button className="icon-btn" aria-label={MENU_TITLE} onClick={()=>setDrawer(sources.data?'filters':'loading')}><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg></button>
    </header>
    {collectionAction.error&&!collection&&<p className="nr-fetch-error" role="alert">درخواست دریافت انجام نشد. دوباره تلاش کنید.</p>}
    <Feed search={lastFeed.current} active={isFeed} onOpen={open} onScope={remember}
      pullEnabled={collectionAction.enabled&&!drawer&&!collection} onRefresh={collectionAction.start}/>
    {isSaved&&<Saved onOpen={report=>open(report)}/>}
    {id&&<ReportReader key={id} id={id} onOpen={open}/>}
    {drawer&&(drawer==='filters'&&sources.data?<Drawer search={isFeed?loc.search:lastFeed.current||loc.search} sources={sources.data}
      calendar={calendar} onCalendar={setCalendar}
      onClose={()=>setDrawer(null)} onApply={search=>{setDrawer(null);nav('/newsreader?'+search);}}
      onSaved={()=>{setDrawer(null);nav('/newsreader/saved',{state:{from:loc.pathname+loc.search}});}}
      onRefresh={showCollection} onLogout={onLogout} signingOut={signingOut} logoutError={logoutError}/>
      :<ReaderDialog title={MENU_TITLE} onClose={()=>setDrawer(null)}>
        {sources.isError?<ErrorMessage retry={()=>sources.refetch()}/>:<p role="status">در حال دریافت منابع…</p>}
        <button className="nr-menu-destination" aria-haspopup="dialog" onClick={showCollection}><Icon name="refresh"/>دریافت تازه</button>
        <InstallMenuItem/>
        <button className="nr-menu-destination" disabled={signingOut} onClick={onLogout}><Icon name="logout"/>خروج</button>
        {logoutError&&<p className="err" role="alert">خروج انجام نشد. دوباره تلاش کنید.</p>}
      </ReaderDialog>)}
    {collection&&<CollectionDialog status={status} action={collectionAction} onClose={()=>setCollection(false)}/>}
  </div>;
}
