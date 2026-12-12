import {useEffect, useId, useLayoutEffect, useRef, useState} from 'react';
import {Icon, type IconName} from './sdk';
import type {EnrichmentCounts, RunProgress, StageId, StageState, WorkflowSnapshot, WorkflowStage} from './data';
import {APP_TITLE} from './labels';
import './workflow.css';

type Station = Exclude<StageId,'resume_capture'|'keep_feed'>;
const STEPS = {
  check_capture: {icon:'search', title:'آماده‌سازی', detail:'در آغاز هر نوبت، آرشیو برای یافتن بسته‌های آمادهٔ پردازش بررسی می‌شود.'},
  fetch: {icon:'globe', title:'دریافت از رسانه‌ها', detail:'رسانه‌ها هم‌زمان بررسی می‌شوند. خوراک‌های تازه، خوراک‌های کشف‌شده در سایت و مسیرهای جستجو برای یافتن گزارش‌ها به کار می‌روند.'},
  capture: {icon:'db', title:'ثبت در آرشیو', detail:'پاسخ‌های منابع و بسته‌های گردآوری‌شده برای پردازش ذخیره می‌شوند.'},
  import: {icon:'filter', title:'اعتبارسنجی گزارش‌ها', detail:'بسته‌ها به ترتیب وارد می‌شوند. تاریخ انتشار، نشانی و عنوان بررسی می‌شوند. گزارش تکراری با نسخهٔ موجود ادغام می‌شود و موضوع و ارتباط با ایران تعیین می‌شود.'},
  order: {icon:'clock', title:'مرتب‌سازی', detail:'گزارش‌های بازهٔ اخیر بر اساس زمان انتشار مرتب می‌شوند تا برای گروه‌بندی آماده شوند.'},
  group: {icon:'layers', title:'گروه‌بندی پوشش‌ها', detail:`برنامهٔ ${APP_TITLE} روایت رسانه‌های مختلف از یک رویداد را کنار هم می‌گذارد تا بتوان پوشش آن رویداد را از چند منبع دنبال کرد.`},
  update: {icon:'desk', title:'بروزرسانی دسته های مرتبط خبری', detail:'خلاصه، تصویر و منابع هر دستهٔ خبری به‌روز می‌شوند. تا جای ممکن، هر دسته شناسهٔ قبلی خود را حفظ می‌کند.'},
  commit: {icon:'news', title:'انتشار خبرها', detail:`همهٔ تغییرهای گزارش‌ها و داستان‌ها با هم ثبت می‌شوند. پس از ثبت، گزارش‌های تازه در برنامهٔ ${APP_TITLE} در دسترس قرار می‌گیرند.`},
  enrichment: {icon:'photoArticle', title:'متن و تصویر', detail:`پس از انتشار، متن و تصویر گزارش‌ها در پس‌زمینه تکمیل می‌شود. این کار در صف مشترک ${APP_TITLE} انجام می‌شود.`},
} satisfies Record<Station,{icon:IconName; title:string; detail:string}>;
const NODES = Object.keys(STEPS) as Station[];
const STATE: Record<StageState,string> = {
  pending:'در انتظار', running:'در حال انجام', done:'انجام شد', warn:'با کاستی', error:'ناموفق', skipped:'عبور شد',
};
const CATALOGUE = {icon:'news', title:'گزارش‌های موجود', detail:'نشانی و عنوان خبر با گزارش‌های قبلی همان رسانه تطبیق داده می‌شود. اگر خبر قبلاً رسیده باشد، اطلاعات تازه به همان گزارش افزوده می‌شود.'} as const;
type NodeId = Station|'catalogue';

function stationFor(id:StageId|null):Station|null{
  if(id==='resume_capture')return 'check_capture';
  return id==='keep_feed'?null:id;
}

function legacyStages(run:RunProgress|undefined):WorkflowSnapshot{
  const stages:WorkflowSnapshot['stages']={};
  const entries=Array.isArray(run?.stages)?run.stages:Object.values(run?.stages??{});
  const fetch=entries.find(x=>x.id==='mine');
  const capture=entries.find(x=>x.id==='capture');
  const grouping=entries.find(x=>x.id==='grouping');
  const ready=entries.find(x=>x.id==='ready');
  if(fetch)stages.fetch={...fetch,usable:fetch.ok};
  if(capture)stages.capture=capture;
  if(grouping)stages.group={...grouping,candidates:grouping.articles};
  if(ready)stages.commit=ready;
  const active=NODES.find(id=>stages[id]?.state==='running')??null;
  return {active,stages,edges:[],publishers:{}};
}

type Port={x:number; y:number; halfWidth:number; halfHeight:number};
function route(a:Port,b:Port,fork:boolean){
  const start=a.y+a.halfHeight+1, end=b.y-b.halfHeight-4;
  const dx=b.x-a.x;
  if(Math.abs(dx)<1)return `M ${a.x} ${start} V ${end}`;
  const mid=(start+end)/2;
  // Use mirrored outlets on the final stage. Both curves land vertically above their captions.
  const from=a.x+Math.sign(dx)*Math.min(a.halfWidth*.4,Math.abs(dx)*.3);
  const to=fork?b.x:b.x-Math.sign(dx)*Math.min(b.halfWidth*.32,Math.abs(dx)*.25);
  return `M ${from} ${start} C ${from} ${mid} ${to} ${mid} ${to} ${end}`;
}

export default function WorkflowGraph({run,busy,jobs}:{run?:RunProgress;busy:boolean;jobs?:EnrichmentCounts}){
  const workflow=run?.pipeline??legacyStages(run);
  const [detail,setDetail]=useState<{id:NodeId; pinned:boolean}>();
  const [layout,setLayout]=useState<Partial<Record<NodeId,Port>>>({});
  const canvas=useRef<HTMLDivElement>(null);
  const markerId=useId();
  const active=stationFor(workflow.active);
  const publishers=Object.entries(workflow.publishers);
  const offline=workflow.edges.some(([a,b])=>a==='check_capture'&&b==='import');
  const nodes=NODES.filter(id=>!(id==='fetch'&&(workflow.stages.resume_capture||offline))&&!(id==='capture'&&offline));
  const remaining=busy&&active==='fetch'?publishers.filter(([,p])=>p.state==='queued'||p.state==='running'):[];
  const layoutKey=nodes.join(' ');

  useLayoutEffect(()=>{
    const root=canvas.current!;
    const anchors=Array.from(root.querySelectorAll<HTMLElement>('[data-port]'));
    const measure=()=>{
      const base=root.getBoundingClientRect();
      const ports:Partial<Record<NodeId,Port>>={};
      for(const el of anchors){
        const r=el.getBoundingClientRect();
        ports[el.dataset.port as NodeId]={x:r.left-base.left-root.clientLeft+r.width/2,
          y:r.top+r.height/2-base.top-root.clientTop,halfWidth:r.width/2,halfHeight:r.height/2};
      }
      setLayout(ports);
    };
    measure();
    const observer=new ResizeObserver(measure);
    observer.observe(root);
    anchors.forEach(node=>observer.observe(node));
    return ()=>observer.disconnect();
  },[layoutKey]);

  const stage=(id:Station):WorkflowStage=>{
    if(id==='enrichment'&&jobs){
      if(jobs.running)return {state:'running'};
      if(jobs.queued)return {state:'pending'};
      if(jobs.failed)return {state:'warn'};
      if(jobs.done)return {state:'done'};
    }
    if(id==='check_capture'&&workflow.stages.resume_capture)return workflow.stages.resume_capture;
    return workflow.stages[id]??{state:'pending'};
  };
  const links=nodes.filter(id=>id!=='enrichment').slice(1).map((to,index)=>{
    const from=nodes[index];
    const taken=workflow.edges.some(([a,b])=>stationFor(a)===from&&stationFor(b)===to);
    const state=taken?(stage(to).state==='error'?'error':busy&&active===to?'running':
      stage(from).state==='warn'?'warn':'done'):'waiting';
    return {from,to,state};
  });

  const openId=detail?.id;
  useEffect(()=>{
    if(!openId)return;
    const dismissOutside=(event:PointerEvent)=>{
      const openNode=canvas.current?.querySelector('[aria-expanded="true"]')?.parentElement;
      if(event.target instanceof Node&&!openNode?.contains(event.target))setDetail(undefined);
    };
    const dismissOnEscape=(event:KeyboardEvent)=>{
      if(event.key!=='Escape')return;
      event.preventDefault();
      event.stopPropagation();
      setDetail(undefined);
    };
    document.addEventListener('pointerdown',dismissOutside,true);
    document.addEventListener('keydown',dismissOnEscape,true);
    return ()=>{
      document.removeEventListener('pointerdown',dismissOutside,true);
      document.removeEventListener('keydown',dismissOnEscape,true);
    };
  },[openId]);

  function preview(id:NodeId){
    setDetail(previous=>previous?.id===id?previous:{id,pinned:false});
  }
  const importEdge=links.find(link=>link.to==='import');
  const catalogueState=workflow.stages.import?.total?importEdge?.state??'waiting':'waiting';
  // The two outputs share a visual parent. Background work becomes eligible only after publication.
  const mediaState=stage('enrichment').state;
  const mediaPath=stage('commit').state==='done'&&mediaState!=='pending'?mediaState:'waiting';
  const paths=[...links,{from:'catalogue' as const,to:'import' as const,state:catalogueState},
    {from:'update' as const,to:'enrichment' as const,state:mediaPath}];

  function focusStation(id:Station){
    const button=canvas.current?.querySelector<HTMLButtonElement>(`[data-flow-node="${id}"] button`);
    button?.scrollIntoView({block:'nearest'});
    button?.focus({preventScroll:true});
  }
  return <section className="nr-workflow" aria-label="نقشهٔ مراحل دریافت">
      <p className="nr-flow-sr" role="status">{busy?(active?`در حال انجام: ${STEPS[active].title}`:workflow.active==='keep_feed'?'انتشار متوقف شد':'در حال آماده‌سازی'):
        run?'آخرین نوبت دریافت':'هنوز نوبت دریافتی ثبت نشده است.'}</p>
      {busy&&active&&<button type="button" className="nr-workflow-jump" onClick={()=>focusStation(active)}>نمایش مرحلهٔ فعال</button>}
      {run&&!run.pipeline&&<p className="nr-flow-sr">فقط وضعیت‌های ثبت‌شده برای این نوبت در دسترس است.</p>}
    <div ref={canvas} className="nr-workflow-canvas">
      <svg className="nr-workflow-edges" aria-hidden="true">
        <defs>{['waiting','running','done','warn','error'].map(state=>
          <marker key={state} id={markerId+state} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">
            <path d="M1 1 L7 4 L1 7 L2.2 4 Z" className={'nr-flow-marker '+state}/>
          </marker>)}</defs>
        {paths.map(({from,to,state})=>{
          const a=layout[from],b=layout[to];
          if(!a||!b)return null;
          const path=route(a,b,from==='update');
          return <g key={from+'-'+to} className={'nr-flow-edge '+state} data-flow-edge={from+'-'+to} data-path-state={state}>
            <path className="nr-flow-line" d={path} markerEnd={`url(#${markerId+state})`}/>
            {state==='running'&&<path className="nr-flow-pulse" d={path}/>}
          </g>;
        })}
      </svg>
      {nodes.flatMap((id):NodeId[]=>id==='import'?['catalogue',id]:[id]).map(id=>{
        const reference=id==='catalogue';
        const info=reference?CATALOGUE:STEPS[id];
        const stopped=!reference&&id!=='enrichment'&&!busy&&workflow.stages.keep_feed&&!workflow.stages[id];
        const state=reference?'reference':stopped?'skipped':stage(id).state;
        const unrecorded=!reference&&run&&!run.pipeline&&!busy&&!workflow.stages[id]&&(id!=='enrichment'||!jobs);
        const status=state==='reference'?'':unrecorded?'ثبت نشده':stopped?'به این مرحله نرسید':STATE[state];
        const isOpen=openId===id;
        const describedBy=[isOpen&&markerId+'-detail',id==='fetch'&&remaining.length>0&&markerId+'-outlets'].filter(Boolean).join(' ');
        return <article key={id} className={'nr-flow-node '+state} data-flow-node={id} data-stage-state={state} style={{gridArea:id}}
          onPointerEnter={e=>{if(e.pointerType==='mouse')preview(id);}}
          onPointerLeave={()=>setDetail(previous=>previous?.id===id&&!previous.pinned?undefined:previous)}>
          <button type="button" className="nr-flow-toggle" data-port={id}
            aria-label={[info.title,status].filter(Boolean).join('، ')} aria-describedby={describedBy||undefined} aria-expanded={isOpen}
            onFocus={e=>{if(e.currentTarget.matches(':focus-visible'))preview(id);}}
            onBlur={()=>setDetail(previous=>previous?.id===id?undefined:previous)}
            onClick={()=>setDetail(previous=>previous?.id===id&&previous.pinned?undefined:{id,pinned:true})}>
            <Icon name={info.icon} size={22}/>
            <strong>{info.title}</strong>
            {id==='fetch'&&remaining.length>0&&<span id={markerId+'-outlets'} className="nr-flow-sources">{remaining.map(([key,p])=><bdi key={key}>{p.name}</bdi>)}</span>}
            {state==='done'&&<i><Icon name="check" size={10}/></i>}
            {(state==='warn'||state==='error')&&<i>{state==='warn'?'!':<Icon name="close" size={10}/>}</i>}
          </button>
          {isOpen&&<aside id={markerId+'-detail'} className="nr-flow-detail" role="tooltip">
            {status&&<strong>{status}</strong>}<p>{info.detail}</p>
          </aside>}
        </article>;
      })}
    </div>
  </section>;
}
