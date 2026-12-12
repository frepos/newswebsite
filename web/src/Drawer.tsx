import {useEffect, useId, useRef, useState, type MouseEventHandler} from 'react';
import {api, faNum, Icon} from './sdk';
import {useQueryClient} from '@tanstack/react-query';
import {BASE, TOPICS, type SourceData} from './data';
import {boundLabel, parseDay, tehranDay, type Calendar} from './calendar';
import DateRange from './DateRange';
import InstallMenuItem from './InstallMenuItem';
import {APP_TITLE,MENU_TITLE} from './labels';

export default function Drawer({search,sources,calendar,onCalendar,onClose,onApply,onSaved,onRefresh,onLogout,signingOut,logoutError}:{
  search:string; sources:SourceData; calendar:Calendar; onCalendar:(value:Calendar)=>void;
  onClose:()=>void; onApply:(search:string)=>void; onSaved:()=>void; onRefresh:MouseEventHandler<HTMLButtonElement>;
  onLogout:()=>void; signingOut:boolean; logoutError:boolean;
}){
  const initial=new URLSearchParams(search),qc=useQueryClient();
  const start=initial.get('start'),end=initial.get('end');
  const [q,setQ]=useState(initial.get('q')||''),[from,setFrom]=useState(initial.get('from')||tehranDay(start)),[to,setTo]=useState(initial.get('to')||tehranDay(end));
  const [datesEdited,setDatesEdited]=useState(false),[dateError,setDateError]=useState('');
  const [mine,setMine]=useState(initial.has('sources')?initial.get('sources')!.split(',').filter(Boolean):sources.mine);
  const [topics,setTopics]=useState(initial.get('topics')?.split(',').filter(Boolean)||[]);
  const [sourcesOpen,setSourcesOpen]=useState(false),[sourceSearch,setSourceSearch]=useState('');
  const sourcePanelId=useId();
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const dialog=useRef<HTMLDialogElement>(null);
  const dateSection=useRef<HTMLElement>(null);
  useEffect(()=>{dialog.current?.showModal();return()=>dialog.current?.close();},[]);
  const flip=(values:string[],id:string)=>values.includes(id)?values.filter(v=>v!==id):[...values,id];
  async function apply(){
    if(datesEdited||(!initial.has('start')&&!initial.has('end'))){
      let message='';
      if(!!from!==!!to)message='هر دو تاریخ آغاز و پایان را انتخاب کنید.';
      else if(from&&(parseDay(from)===undefined||parseDay(to)===undefined||parseDay(from)===0))message='تاریخ آغاز یا پایان معتبر نیست.';
      else if(from&&from>to)message='تاریخ پایان نباید پیش از تاریخ آغاز باشد.';
      if(message){
        setDateError(message);
        dateSection.current?.scrollIntoView({block:'nearest'});
        return;
      }
    }
    setBusy(true);setError('');
    try{
      await api(BASE+'/sources',{method:'PUT',json:{mine}});
      await qc.invalidateQueries({queryKey:['newsreader','sources']});
      const p=new URLSearchParams();
      if(q.trim())p.set('q',q.trim());p.set('sources',mine.join(','));
      if(topics.length)p.set('topics',topics.join(','));
      if(!datesEdited){
        // Keep the exact deep-linked interval when only the calendar or other filters change.
        for(const key of ['from','to','start','end'])if(initial.has(key))p.set(key,initial.get(key)!);
      }else if(from){
        p.set('from',from);p.set('to',to);
      }
      onApply(p.toString());
    }catch{setError('ذخیرهٔ فیلترها انجام نشد. اتصال را بررسی کنید.');}finally{setBusy(false);}
  }
  function reset(){setQ('');setFrom('');setTo('');setMine(sources.outlets.filter(o=>o.default).map(o=>o.id));setTopics([]);setSourceSearch('');setDatesEdited(true);setDateError('');setError('');}
  const selectedSources=sources.outlets.filter(outlet=>mine.includes(outlet.id));
  const visibleSources=sources.outlets.filter(outlet=>outlet.name.toLocaleLowerCase().includes(sourceSearch.trim().toLocaleLowerCase()));
  const sourceSummary=!selectedSources.length?'هیچ منبعی انتخاب نشده':
    selectedSources.length===sources.outlets.length?'همهٔ منابع':
    selectedSources.slice(0,2).map(outlet=>outlet.name).join('، ')+(selectedSources.length>2?'…':'');
  const currentBounds=!datesEdited&&[
    start!==null&&!initial.has('from')&&boundLabel(start,calendar),
    end!==null&&!initial.has('to')&&boundLabel(end,calendar),
  ].filter(Boolean).join(' تا ');
  return <dialog ref={dialog} className="nr-drawer" aria-label={MENU_TITLE} onCancel={e=>{e.preventDefault();onClose();}} onClick={e=>{
    if(e.target===dialog.current){const r=dialog.current.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right)onClose();}
  }}>
    <header><h2>{APP_TITLE}</h2><button className="icon-btn" aria-label="بستن منو" onClick={onClose}><Icon name="close"/></button></header>
    <div className="nr-drawer-body">
      <section><h3>جستجو</h3><label className="field">در عنوان و خلاصهٔ گزارش‌ها<input value={q} onChange={e=>setQ(e.target.value)} maxLength={200} dir="auto" type="search"/></label></section>
      <section ref={dateSection}>
        <DateRange calendar={calendar} onCalendar={onCalendar} from={from} to={to} onDate={(field,value)=>{
          if(value===(field==='from'?from:to))return;
          if(field==='from')setFrom(value);else setTo(value);
          setDatesEdited(true);setDateError('');
        }}/>
        {dateError&&<p className="err" role="alert">{dateError}</p>}
        {currentBounds&&<small className="muted nr-current-bounds">بازهٔ فعلی: {currentBounds}</small>}
      </section>
      <section className="nr-sources">
        <h3><button type="button" className="nr-source-toggle" aria-expanded={sourcesOpen} aria-controls={sourcePanelId} onClick={()=>setSourcesOpen(!sourcesOpen)}>
          <span>منابع <small>{faNum(selectedSources.length)} / {faNum(sources.outlets.length)}</small></span>
          <Icon name="chevron" size={18}/>
          <small className="nr-source-summary" dir="auto">{sourceSummary}</small>
        </button></h3>
        <div id={sourcePanelId} hidden={!sourcesOpen} className="nr-source-panel">
          <label className="field"><span className="sr">جستجو در منابع</span>
            <input type="search" dir="auto" placeholder="جستجو در منابع" value={sourceSearch} onChange={event=>setSourceSearch(event.target.value)}/>
          </label>
          <div className="nr-source-actions">
            <button type="button" className="link" onClick={()=>setMine(sources.outlets.map(o=>o.id))}>انتخاب همه</button>
            <button type="button" className="link" onClick={()=>setMine([])}>پاک کردن انتخاب</button>
          </div>
          <div className="nr-source-list">{visibleSources.map(o=><label key={o.id}>
            <input type="checkbox" checked={mine.includes(o.id)} onChange={()=>setMine(flip(mine,o.id))}/>
            <bdi>{o.name}</bdi>{o.paywall&&<Icon name="lock" size={14}/>}
          </label>)}</div>
          {!visibleSources.length&&<p className="muted" role="status">منبعی با این نام پیدا نشد.</p>}
        </div>
      </section>
      <section><h3 id={sourcePanelId+'-topics'}>موضوع‌ها</h3>
        <div className="nr-topics" role="group" aria-labelledby={sourcePanelId+'-topics'}>
          <button type="button" className="nr-topic-pill" aria-pressed={!topics.length} onClick={()=>setTopics([])}>
            {!topics.length&&<Icon name="check" size={14}/>}همهٔ موضوع‌ها
          </button>
          {sources.topics.map(t=><button type="button" key={t} className="nr-topic-pill" aria-pressed={topics.includes(t)} onClick={()=>setTopics(flip(topics,t))}>
            {topics.includes(t)&&<Icon name="check" size={14}/>} {TOPICS[t]||t}
          </button>)}
        </div>
      </section>
      <div className="nr-menu-actions">
        <section><button type="button" className="nr-menu-destination" onClick={onSaved}><Icon name="bookmark"/>ذخیره‌ها</button></section>
        <section><button type="button" className="nr-menu-destination" aria-haspopup="dialog" onClick={onRefresh}><Icon name="refresh"/>دریافت تازه</button></section>
        <InstallMenuItem/>
        <section><button type="button" className="nr-menu-destination" disabled={signingOut} onClick={onLogout}><Icon name="logout"/>خروج</button>
          {logoutError&&<p className="err" role="alert">خروج انجام نشد. دوباره تلاش کنید.</p>}</section>
      </div>
      {error&&<p className="err" role="alert">{error}</p>}
    </div>
    <footer><button type="button" className="link" disabled={busy} onClick={reset}>بازنشانی</button><button type="button" className="link" disabled={busy} onClick={onClose}>انصراف</button><button type="button" className="btn" disabled={busy} onClick={apply}>{busy?'در حال ذخیره…':'اعمال فیلترها'}</button></footer>
  </dialog>;
}
