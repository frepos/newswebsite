import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {api} from './sdk';

export const BASE = '/api/newsreader';
export type Report = {id:string; title:string; snippet:string; outlet:string; outlet_id:string; url:string; published:number; image:string|null; paywall:boolean; story_id:string|null; saved:boolean; opened?:boolean};
export type Scope = {start:number; end:number; through:number; sources:string[]; topics:string[]; q:string};
export type Feed = Scope & {items:Report[]; total:number; content_version:number};
export type Related = Scope & {items:Report[]; total:number};
export type SourceData = {mine:string[]; outlets:{id:string; name:string; paywall:boolean; default:boolean}[]; topics:string[]};
export type Content = {mode:'reader'|'excerpt'; paragraphs:string[]; image?:string; publisher_url?:string; byline?:string; reason?:string; pending?:boolean};
export type RunSummary = {id:number; ended:number; status:string; new:number};
export type StageId = 'check_capture'|'resume_capture'|'fetch'|'capture'|'import'|'order'|'group'|'update'|'commit'|'keep_feed'|'enrichment';
export type StageState = 'pending'|'running'|'done'|'warn'|'error'|'skipped';
export type WorkflowStage = {
  state:StageState; started?:number; ended?:number; done?:number; total?:number; usable?:number;
  count?:number; batches?:number; partial?:boolean; resumed?:boolean; outlet?:string|null;
  invalid?:number; matched?:number; new?:number; candidates?:number; groups?:number; stories?:number; multi?:number;
};
export type PublisherProgress = {name:string; state:'queued'|'running'|'done'|'empty'|'error'; items?:number|null};
export type WorkflowSnapshot = {
  active:StageId|null; stages:Partial<Record<StageId,WorkflowStage>>;
  edges:[StageId,StageId][]; publishers:Record<string,PublisherProgress>;
};
type CollectionStage = WorkflowStage & {id:string; ok?:number; articles?:number};
export type RunProgress = {pipeline?:WorkflowSnapshot; stages?:Record<string,CollectionStage>|CollectionStage[]};
export type EnrichmentCounts = {queued:number; running:number; done:number; failed:number};
export type Status = {
  busy:boolean; collection_enabled:boolean; watermark:number; content_version:number;
  server_time:number; next_refresh_at:number|null; schedule_interval?:number|null;
  current:RunProgress|null; last:(RunSummary & RunProgress)|null; enrichment?:EnrichmentCounts;
};
export const TOPICS:Record<string,string> = {world:'جهان', politics:'سیاست', conflict:'جنگ و امنیت', business:'اقتصاد و بازار', tech:'فناوری', science:'علم و محیط‌زیست', health:'سلامت', sports:'ورزش'};

export function feedParams(search:string) {
  const input=new URLSearchParams(search), output=new URLSearchParams();
  for(const key of ['q','sources','topics','start','end','through']) if(input.has(key)) output.set(key,input.get(key)!);
  const from=input.get('from'),to=input.get('to');
  // Date inputs are Gregorian dates, interpreted at Tehran midnight rather than the device timezone.
  if(from) output.set('start',String(Date.parse(from+'T00:00:00+03:30')/1000));
  if(to) output.set('end',String(Date.parse(to+'T23:59:59.999+03:30')/1000));
  return output;
}
export function resolvedParams(scope:Scope) {
  return new URLSearchParams({start:String(scope.start),end:String(scope.end),through:String(scope.through),sources:scope.sources.join(','),topics:scope.topics.join(','),q:scope.q});
}
export const useSources=()=>useQuery({queryKey:['newsreader','sources'],queryFn:()=>api<SourceData>(BASE+'/sources')});
export function refreshDeadline(status:Status|undefined, updatedAt:number){
  if(!status?.collection_enabled||status.next_refresh_at==null||!Number.isFinite(status.server_time))return null;
  return updatedAt+(status.next_refresh_at-status.server_time)*1000;
}
export const useStatus=(showWorkflow=false)=>useQuery({queryKey:['newsreader','refresh'],queryFn:()=>api<Status>(BASE+'/refresh'),refetchInterval:q=>{
  if(q.state.data?.busy)return showWorkflow?500:1500;
  const deadline=refreshDeadline(q.state.data,q.state.dataUpdatedAt);
  return deadline===null?20000:Math.min(20000,Math.max(1000,deadline-Date.now()));
}});
export function useBookmark() {
  const qc=useQueryClient();
  return useMutation({mutationFn:({id,on}:{id:string;on:boolean})=>api(BASE+`/reports/${encodeURIComponent(id)}/bookmark`,{method:'PUT',json:{on}}),
    onSuccess:()=>qc.invalidateQueries({queryKey:['newsreader']})});
}
export async function shareReport(report:Report,url:string) {
  if(navigator.share){await navigator.share({title:report.title,url});return 'shared';}
  await navigator.clipboard.writeText(url);return 'copied';
}
