import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { convertFileSrc, invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import { getCurrentWebview } from '@tauri-apps/api/webview'
import { open, save } from '@tauri-apps/plugin-dialog'
import { Timeline, type PreviewWindow, type PreviewData } from './timeline'
import { CandidateList } from './candidates'
import { PanelDivider } from './panel-divider'
import { Icon } from './icons'
import appIcon from '../src-tauri/icons/icon.png?no-inline'
import { arrange, blank, duplicate, historyOf, length, mediaToSource, merge, move, record, redo, sourceToMedia,
  split, stamp, time, undo, update, validRange, type Cut, type EditState, type History } from './editor'
import './style.css'

type Project = { path: string; source: string; missing: boolean; analysis_id?: string; thumbnail?: string; context_warning?:string; probe: {duration_s: number; video_stream: number; container_origin_s: number; container?:{bit_rate?:string}; decode:{origin_s:number}; streams: {index:number;codec_type:string;codec_name:string;width?:number;height?:number;tags?:{language?:string}}[]}; edits: Cut[]; editor?: EditState; options: Partial<Options>; discovery?: {ranked: Cut[]; editable?: Cut[]; candidates: Cut[]} }
type Options = { category: string; prompt: string; backend: string; audio: boolean; context: boolean; sensitivity: string; limit: number; minimum: number; maximum: number; budget: number }
type Settings = Record<string, string>
type RecentProject = {path:string;source:string;thumbnail?:string;duration_s?:number;missing?:boolean}
type Progress = { stage: string; processed_s: number; total_s: number | null; job_id?: string; item?: number }
type Job = {id:string;state:string;error?:string;items?:{output:string;state:string;done_s:number}[]}
type Encoder = {provider:string;codec:string;state:string}
type Proxy = {path:string;mapping:{source_first_s:number;proxy_first_s:number;scale:number}}
const channels: [string,string][] = [['auto','Automatic'],['aura','Aura / badass'],['action','Fighting / action'],['emotional','Emotional'],['cinematic','Epic / cinematic'],['custom','Custom search']]
const settingsSections = ['General','Appearance','AI and performance','Playback','Export','Storage','Diagnostics','About']
const defaults: Options = {category:'auto', prompt:'', backend:'auto', audio:false,context:false,sensitivity:'medium', limit:12, minimum:2, maximum:12,budget:0}
const leaf = (value: string) => value.split(/[\\/]/).pop() || value
const call = <T,>(operation: string, values: object = {}) => invoke<T>('worker',{request:{operation,...values}})
const media = (path?: string) => path ? convertFileSrc(path) : undefined

function Field({label, children}: {label:string;children:ReactNode}) {
  return <label className="field"><span>{label}</span>{children}</label>
}
function App() {
  const [page,setPage] = useState('Home')
  const [settings,setSettings] = useState<Settings>({})
  const [projects,setProjects] = useState<RecentProject[]>([])
  const [project,setProject] = useState<Project>()
  const [options,setOptions] = useState<Options>(defaults)
  const [history,setHistory] = useState<History>(()=>historyOf(blank()))
  const {edits,order,inPoint,outPoint}=history.present
  const [active,setActive] = useState('')
  const [lane,setLane] = useState('Selected')
  const [position,setPosition] = useState(0)
  const [proxy,setProxy] = useState<Proxy>()
  const [playerError,setPlayerError] = useState(false)
  const [loop,setLoop] = useState(false)
  const [speed,setSpeed] = useState(1)
  const [tracks,setTracks] = useState<{label:string;enabled:boolean}[]>([])
  const [thumbs,setThumbs] = useState<Record<string,string>>({})
  const [busy,setBusy] = useState('')
  const [progress,setProgress] = useState<Progress>()
  const [elapsed,setElapsed] = useState(0)
  const [error,setError] = useState('')
  const [clipError,setClipError] = useState<{id:string;message:string}>()
  const [notice,setNotice] = useState('')
  const [diagnostic,setDiagnostic] = useState<object>()
  const [encoders,setEncoders] = useState<Encoder[]>([])
  const [jobs,setJobs] = useState<Job[]>([])
  const [destination,setDestination] = useState('')
  const [container,setContainer] = useState('.mp4')
  const [montage,setMontage] = useState(false)
  const [sort,setSort] = useState('relevance')
  const [filter,setFilter] = useState('all')
  const [hideDuplicates,setHideDuplicates] = useState(false)
  const [marked,setMarked] = useState<string[]>([])
  const [template,setTemplate] = useState('')
  const [bitrate,setBitrate] = useState(0)
  const [recovery,setRecovery] = useState('')
  const [mode,setMode] = useState('precise')
  const [provider,setProvider] = useState('cpu')
  const [codec,setCodec] = useState('h264')
  const [quality,setQuality] = useState(20)
  const [edge,setEdge] = useState(0)
  const [audio,setAudio] = useState('default')
  const [fallback,setFallback] = useState(false)
  const [pane,setPane] = useState(242)
  const [inspectorWidth,setInspectorWidth] = useState(285)
  const [viewportWidth,setViewportWidth] = useState(() => window.innerWidth)
  const [rightTab,setRightTab] = useState('Highlights')
  const [preferenceTab,setPreferenceTab] = useState('General')
  const [dropActive,setDropActive] = useState(false)
  const [playing,setPlaying] = useState(false)
  const [volume,setVolume] = useState(1)
  const [muted,setMuted] = useState(false)
  const video = useRef<HTMLVideoElement>(null)
  const running = useRef(false)
  const currentProject = useRef('')
  const pendingSeek = useRef<number | null>(null)
  const requestedSeek = useRef<number | null>(null)
  const seekFrame = useRef(0)
  const scrubUntil = useRef(0)
  const decoderSeek = useRef(0)
  const playback = useRef<{cuts:Cut[];index:number}|null>(null)
  const previewTask = useRef<Promise<PreviewData|undefined> | null>(null)
  const previewRevision = useRef(0)
  const motion = useRef(0)
  const draggingClip = useRef('')
  const [dropClip,setDropClip] = useState('')

  async function work<T>(label:string, action:()=>Promise<T>): Promise<T|undefined> {
    if (running.current) return
    running.current = true
    setBusy(label);setError('');setNotice('');setElapsed(0);setProgress(undefined)
    const start=Date.now()
    const timer=setInterval(()=>setElapsed((Date.now()-start)/1000),400)
    try {
      if(previewTask.current){
        await invoke('cancel_worker').catch(()=>{})
        await previewTask.current
      }
      return await action()
    }
    catch(e) {setError(String(e));return undefined}
    finally {clearInterval(timer);setBusy('');running.current=false}
  }
  const updateOptions = <K extends keyof Options>(key:K,value:Options[K]) => setOptions(prev=>({...prev,[key]:value}))
  async function recents() {
    const result=await call<{projects:typeof projects}>('recent')
    setProjects(result.projects)
    return result.projects
  }
  function load(p:Project) {
    currentProject.current=p.path
    cancelAnimationFrame(seekFrame.current);seekFrame.current=0;requestedSeek.current=null
    previewRevision.current++
    video.current?.pause()
    playback.current=null;pendingSeek.current=null;motion.current++
    setProject(p);setHistory(historyOf(p.editor||{...blank(),edits:p.edits}));setActive('');setProxy(undefined);setPosition(0);setClipError(undefined)
    setPlayerError(false);setThumbs({});setJobs([]);setMarked([]);setRecovery('');setOptions({...defaults,backend:settings.backend||'auto',...p.options})
    setRightTab('Highlights');setPage('Workspace')
  }
  async function chooseProject(path?:string) {
    if(running.current){setNotice('Cancel the current task before opening another project.');return}
    const picked=path||await open({multiple:false,filters:[{name:'VectoClip project',extensions:['json']}]})
    if (typeof picked!=='string') return
    const result=await work('Opening project',()=>call<Project>('open',{project:picked}))
    if(result) load(result)
  }
  async function importVideo(path?:string) {
    if(running.current){setNotice('Cancel the current task before importing another source.');return}
    const source=path||await open({multiple:false,filters:[{name:'Video',extensions:['mp4','mkv','mov','webm','avi','ts','ogv','m4v']}]})
    if(typeof source!=='string') return
    const file=leaf(source).replace(/\.[^.]+$/,'')
    const target=await save({defaultPath:`${settings.project_home ? settings.project_home+'/' : ''}${file}.vclip.json`,filters:[{name:'VectoClip project',extensions:['json']}]})
    if(!target) return
    const result=await work('Importing video',()=>call<Project>('new',{source,project:target}))
    if(result) load(result)
  }
  useEffect(()=>{
    let mounted=true
    const detach=listen<Progress>('worker-progress',({payload})=>{if(mounted)setProgress(payload)})
    void (async()=>{
      const initial=await invoke<{python?:string}>('first_use')
      if(!initial.python){setPage('Settings');setPreferenceTab('AI and performance');setError('Choose your Python 3.12 environment.');return}
      await work('Opening VectoClip',async()=>{
        const result=await call<{settings:Settings}>('settings')
        setSettings({...result.settings,python:result.settings.python||initial.python||''})
        const entries=await recents()
        if(result.settings.startup==='recent' && entries[0]){
          const p=await call<Project>('open',{project:entries[0].path});load(p)
        }
      })
    })()
    return ()=>{mounted=false;void detach.then(fn=>fn())}
  },[])
  useEffect(()=>{
    const detach=getCurrentWebview().onDragDropEvent(({payload})=>{
      if(payload.type==='enter') setDropActive(true)
      if(payload.type==='leave'||payload.type==='drop') setDropActive(false)
      if(payload.type==='drop' && payload.paths[0]){
        const first=payload.paths[0]
        if(first.toLowerCase().endsWith('.vclip.json')) void chooseProject(first)
        else void importVideo(first)
      }
    })
    return ()=>{void detach.then(fn=>fn())}
  },[settings.project_home])
  useEffect(()=>{document.documentElement.dataset.theme=settings.theme||'system'},[settings.theme])
  useEffect(()=>{
    const resize=()=>setViewportWidth(window.innerWidth)
    window.addEventListener('resize',resize)
    return ()=>window.removeEventListener('resize',resize)
  },[])

  const compact=viewportWidth>780&&viewportWidth<=980
  const discoveryMin=compact?184:202
  const discoveryMax=compact?Math.floor(viewportWidth*.25):326
  const inspectorMin=compact?208:236
  const inspectorMax=compact?Math.floor(viewportWidth*.28):360
  const discoveryWidth=Math.max(discoveryMin,Math.min(discoveryMax,pane))
  const clipPanelWidth=Math.max(inspectorMin,Math.min(inspectorMax,inspectorWidth))

  const {original,refined,edited,candidates,selected,selectedIds,ordered}=useMemo(()=>{
    const ranked=project?.discovery?.ranked||[]
    const chosen=project?.discovery?.candidates||[]
    const original=new Map(ranked.map(c=>[c.id,c]))
    const refined=new Map([...(project?.discovery?.editable||[]),...chosen].map(c=>[c.id,c]))
    const edited=new Map(edits.map(c=>[c.id,c]))
    const candidates=[...ranked.map(c=>edited.get(c.id)||refined.get(c.id)||c),...edits.filter(c=>!original.has(c.id))].filter(c=>!c.deleted)
    const selected=[...chosen.map(c=>edited.get(c.id)||{...c,selected:true}),...edits.filter(c=>!chosen.some(x=>x.id===c.id))]
      .filter(c=>c.selected&&!c.deleted&&c.decision!=='irrelevant')
    return {original,refined,edited,candidates,selected,selectedIds:new Set(selected.map(c=>c.id)),ordered:arrange(selected,order)}
  },[project?.discovery,edits,order])
  const list=useMemo(()=>(lane==='Ranked'?candidates:lane==='Rejected'?candidates.filter(c=>c.decision==='irrelevant'):selected)
    .filter(c=>filter==='all'||c.category===filter)
    .filter((c,i,rows)=>!hideDuplicates||!rows.slice(0,i).some(other=>duplicate(c,other)))
    .sort((a,b)=>sort==='timestamp'?a.start_s-b.start_s:sort==='duration'?length(b)-length(a):(b.relevance??-100)-(a.relevance??-100)),
    [lane,candidates,selected,filter,hideDuplicates,sort])
  const timelineClips=useMemo(()=>candidates.filter(c=>c.decision!=='irrelevant'),[candidates])
  const clip=edited.get(active)||refined.get(active)||original.get(active)
  const duration=project?.probe.duration_s||video.current?.duration||0
  const sourceVideo=project?.probe.streams.find(stream=>stream.index===project.probe.video_stream)
  const sourceOffset=project ? project.probe.decode.origin_s-project.probe.container_origin_s : 0
  const toMedia=(value:number)=>sourceToMedia(value,sourceOffset,proxy?.mapping)
  const toSource=(value:number)=>mediaToSource(value,sourceOffset,proxy?.mapping)
  function seek(value:number,final=false) {
    if(!Number.isFinite(value))return
    const target=Math.min(duration,Math.max(0,value))
    if(requestedSeek.current===null)motion.current++
    requestedSeek.current=target
    scrubUntil.current=performance.now()+160
    function flush(){
      seekFrame.current=0
      const source=requestedSeek.current
      requestedSeek.current=null
      if(source===null)return
      setPosition(source)
      if(video.current&&video.current.readyState>0&&(final||performance.now()-decoderSeek.current>=42)){
        decoderSeek.current=performance.now()
        const timestamp=toMedia(source)
        if(!proxy||(timestamp>=-.05&&timestamp<=(video.current.duration||0)+.05))video.current.currentTime=Math.max(0,timestamp)
        else {
          video.current.pause()
          if(final)setNotice('This time is outside the current proxy. Prepare another proxy to continue playback.')
        }
      }
    }
    if(final){cancelAnimationFrame(seekFrame.current);flush()}
    else if(!seekFrame.current)seekFrame.current=requestAnimationFrame(flush)
  }
  function play(cut?:Cut, sequence?:Cut[]) {
    const cuts=sequence|| (cut?[cut]:[])
    playback.current=cuts.length?{cuts,index:0}:null
    if(cuts.length){
      const end=cuts.at(-1)!.end_s
      const width=video.current?.duration||0
      if(proxy&&cuts.some(item=>toMedia(item.start_s)<-.05||toMedia(item.end_s)>width+.06)){
        setNotice(`Proxy does not cover this sequence through ${stamp(end)}. Prepare a proxy for the desired clip or use the original.`)
        return
      }
      seek(cuts[0].start_s,true)
    }
    void video.current?.play().catch(()=>setNotice('Playback could not start. Try preparing a proxy.'))
  }
  function timeUpdate() {
    const element=video.current
    if(!element||performance.now()<scrubUntil.current)return
    const t=Math.max(0,toSource(element.currentTime))
    setPosition(previous=>Math.abs(previous-t)<.015?previous:t)
    const sequence=playback.current
    const current=sequence?.cuts[sequence.index]
    if(!current||!sequence||t<current.end_s-.016)return
    if(sequence.index+1<sequence.cuts.length || loop){
      sequence.index=(sequence.index+1)%sequence.cuts.length
      seek(sequence.cuts[sequence.index].start_s,true)
      return
    }
    element.pause()
    playback.current=null
  }
  async function saveHistory(next:History) {
    if(!project||running.current||next===history)return
    setHistory(next)
    const saved=await work('Saving edits',()=>call('save_edits',{project:project.path,editor:next.present}))
    if(!saved&&currentProject.current===project.path)setHistory(history)
  }
  function persist(next:Cut[], revisedOrder=order) {
    void saveHistory(record(history,{...history.present,edits:next,order:revisedOrder}))
  }
  function change(cut:Cut, patch:Partial<Cut>) {
    persist(update(edits,cut,{selected:selectedIds.has(cut.id),...patch}))
  }
  function selectClip(next:Cut) {
    playback.current=null;setActive(next.id);seek(next.start_s,true)
  }
  function manual() {
    const start=inPoint??Math.min(position,Math.max(0,duration-.1))
    const end=outPoint??Math.min(duration,start+3)
    if(!validRange(start,end,duration)){setError('Set an In point before the Out point.');return}
    const id=crypto.randomUUID()
    persist([...edits,{id,start_s:time(start),end_s:time(end),category:'cinematic',selected:true,name:'Manual clip',decision:'missed'}])
    setActive(id)
  }
  function splitActive() {
    if(!clip||clip.deleted)return
    const parts=split({...clip,selected:selectedIds.has(clip.id)},position,crypto.randomUUID())
    if(!parts){setError('Move the playhead inside the clip before splitting.');return}
    const ids=ordered.map(c=>c.id)
    if(ids.includes(clip.id))ids.splice(ids.indexOf(clip.id)+1,0,parts[1].id)
    persist([...update(edits,parts[0]),parts[1]],ids)
    setActive(parts[1].id)
  }
  function mergeMarked() {
    const group=candidates.filter(c=>marked.includes(c.id))
    const merged=merge(group,crypto.randomUUID())
    if(!merged){setError('Mark two or more overlapping clips in the same category.');return}
    persist([...group.reduce((next,cut)=>update(next,cut,{deleted:true,selected:false}),edits),merged])
    setActive(merged.id);setMarked([])
  }
  function markPoint(key:'inPoint'|'outPoint') {
    void saveHistory(record(history,{...history.present,[key]:time(position)}))
  }
  async function refreshTimeline(window:PreviewWindow) {
    if(!project||project.missing||running.current)return
    const key=project.path
    const revision=++previewRevision.current
    if(previewTask.current){
      const obsolete=previewTask.current
      await invoke('cancel_worker').catch(()=>{})
      await obsolete
    }
    if(running.current||previewRevision.current!==revision||currentProject.current!==key)return
    const task=call<PreviewData>('timeline_preview',{project:key,...window}).catch(error=>{
      const message=String(error)
      return message.includes('Canceled')||message.includes('already running')?undefined:{frames:[],error:message}
    })
    previewTask.current=task
    try {const result=await task;return currentProject.current===key&&previewRevision.current===revision?result:undefined}
    finally {if(previewTask.current===task)previewTask.current=null}
  }
  async function frameStep(backward:boolean) {
    if(!project||project.missing||running.current)return
    const current=motion.current
    video.current?.pause()
    playback.current=null
    const result=await work('Locating source frame',()=>call<{position:number}>('frame_step',{project:project.path,position,backward}))
    if(result&&currentProject.current===project.path&&motion.current===current)seek(result.position,true)
  }
  function adjacent(direction:number) {
    const sorted=candidates.filter(c=>c.decision!=='irrelevant').sort((a,b)=>a.start_s-b.start_s)
    const next=direction>0?sorted.find(c=>c.start_s>position+.02):sorted.reverse().find(c=>c.start_s<position-.02)
    if(next)selectClip(next)
  }
  async function analyze(search:boolean) {
    if(!project)return
    const result=await work(search?'Searching cached analysis':'Analyzing source',()=>call<Project>(search?'search':'analyze',{project:project.path,options}))
    if(result){setProject(result);setNotice(`${result.discovery?.candidates.length||0} selected highlights · ${result.discovery?.ranked.length||0} ranked candidates`);if(result.context_warning)setError('Qwen review was unavailable. CLIP results are ready. '+result.context_warning)}
    else if(!running.current){const refreshed=await call<Project>('open',{project:project.path}).catch(()=>undefined);if(refreshed)setProject(refreshed)}
  }
  async function proxyFor(cut?:Cut) {
    if(!project)return
    const revision=++motion.current
    const start=cut?.start_s??Math.min(position,Math.max(0,duration-1))
    const end=cut?.end_s??Math.min(duration,start+90)
    const result=await work('Preparing playback proxy',()=>call<Proxy>('proxy',{project:project.path,start,end}))
    if(result&&currentProject.current===project.path&&motion.current===revision){
      pendingSeek.current=start;setProxy(result);setPlayerError(false);setPosition(start)
    } else if(result&&currentProject.current===project.path) setNotice('The proxy is cached. The playhead moved while it was being prepared.')
  }
  async function feedback() {
    if(!project)return
    const output=await save({defaultPath:'vectoclip-feedback.json',filters:[{name:'Editorial feedback',extensions:['json']}]})
    if(!output)return
    const result=await work('Saving feedback',()=>call<{count:number}>('feedback',{project:project.path,output}))
    if(result)setNotice(`Saved ${result.count} editorial records locally.`)
  }
  async function recoveryStatus() {
    if(!project)return
    const result=await work('Checking project status',()=>call<{jobs:{id:string;state:string;error?:string}[]}>('analysis_status',{project:project.path}))
    if(result){
      const job=result.jobs.find(item=>item.id===project.analysis_id)||result.jobs[0]
      setRecovery(job?`${job.state} · ${job.id.slice(0,8)}${job.error?' · '+job.error:''}`:'Analysis has not started.')
    }
  }
  async function showExport() {
    setPage('Export')
    if(project){const result=await work('Reading export queue',()=>call<{jobs:Job[]}>('export_status',{project:project.path}));if(result)setJobs(result.jobs)}
  }
  async function submitExport() {
    if(!project||!selected.length)return
    const folder=destination||settings.exports||await open({directory:true,multiple:false})
    if(typeof folder!=='string')return
    const result=await work('Exporting clips',()=>call<Job>('export',{project:project.path,destination:folder,extension:container,
      montage,clips:ordered,template,profile:{mode,provider,codec,quality,bitrate_kbps:mode==='precise'&&bitrate?bitrate:null,max_edge:mode==='precise'&&edge?edge:null,audio:audio.includes(',')?audio.split(',').map(Number):/^\d+$/.test(audio)?[Number(audio)]:audio,
        fallback_cpu:mode==='precise'&&fallback,fallback_precise:mode==='quick'&&fallback}}))
    if(result){setJobs(old=>[...old.filter(j=>j.id!==result.id),result]);setNotice('Export validated and saved.')}
    else {const restored=await call<{jobs:Job[]}>('export_status',{project:project.path}).catch(()=>undefined);if(restored)setJobs(restored.jobs)}
  }
  function renderClip(cut:Cut) {
    return <div className={'clip-row '+(cut.id===active?'active':'')} key={cut.id}>
      <button className="clip-pick" onClick={()=>{setActive(cut.id);seek(cut.start_s)}} title="Open clip">
        {thumbs[cut.id]?<img alt="" src={media(thumbs[cut.id])}/>:<span className="clip-placeholder">▱</span>}
        <span><strong>{cut.name||channels.find(c=>c[0]===cut.category)?.[1]||'Manual clip'}</strong><small>{stamp(cut.start_s)} – {stamp(cut.end_s)}{cut.decision? ' · '+cut.decision:''}</small></span>
      </button>
      <input aria-label="Mark clip for batch editing" title="Mark for batch editing" type="checkbox" checked={marked.includes(cut.id)} onChange={e=>setMarked(e.target.checked?[...marked,cut.id]:marked.filter(id=>id!==cut.id))}/>
      <input aria-label="Include clip in export" title="Include in export" type="checkbox" checked={selectedIds.has(cut.id)} disabled={!!busy} onChange={e=>change(cut,{selected:e.target.checked,decision:cut.decision==='irrelevant'&&e.target.checked?undefined:cut.decision})}/>
    </div>
  }
  const playbackTracks=()=> (video.current as (HTMLVideoElement&{audioTracks?:ArrayLike<{label:string;enabled:boolean}>})|null)?.audioTracks
  const totalOutput=ordered.reduce((sum,item)=>sum+length(item),0)
  const audioCount=project?.probe.streams.filter(track=>track.codec_type==='audio').length||0
  const encodedAudio=audio==='none'?0:audio==='all'?audioCount:Math.min(audioCount,1)
  const estimatedBits=mode==='quick'?Number(project?.probe.container?.bit_rate??0):bitrate?(bitrate+192*encodedAudio)*1000:0
  useEffect(()=>{
    function key(event:KeyboardEvent) {
      if(page!=='Workspace'||!project||/^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test((event.target as HTMLElement)?.tagName))return
      const commands:Record<string,()=>void>={
        ' ':()=>video.current?.paused?play():video.current?.pause(),
        i:()=>markPoint('inPoint'),o:()=>markPoint('outPoint'), s:splitActive,
        '[':()=>adjacent(-1),']':()=>adjacent(1),
        ArrowLeft:()=>void frameStep(true),ArrowRight:()=>void frameStep(false),
      }
      if(event.ctrlKey&&event.key.toLowerCase()==='z'){
        event.preventDefault();void saveHistory(event.shiftKey?redo(history):undo(history))
      }else if(!event.ctrlKey&&!event.altKey&&commands[event.key]){
        event.preventDefault();commands[event.key]()
      }
    }
    window.addEventListener('keydown',key)
    return ()=>window.removeEventListener('keydown',key)
  })

  return <div className={dropActive?'app drop-active':'app'}>
    <header><div className="wordmark"><img src={appIcon} width="25" height="25" alt=""/>VectoClip</div><nav aria-label="Main">
      {['Home','Workspace','Export','Settings'].map(name=><button key={name} aria-current={page===name?'page':undefined} disabled={!!busy||!project&&['Workspace','Export'].includes(name)} onClick={()=>name==='Export'?void showExport():name==='Home'?void work('Loading projects',async()=>{await recents();setPage('Home')}):setPage(name)}>{name}</button>)}
    </nav><span className="header-source">{project?leaf(project.source):'Windows development build'}</span></header>
    {dropActive&&<div role="status" className="drop-overlay">Drop a video or VectoClip project to open it</div>}
    {(busy||error||notice)&&<div className={'status '+(error?'error':'')} role={error?'alert':'status'}>
      <span title={progress?.job_id}>{error||notice||`${busy} · ${progress?.stage.replaceAll('_',' ')||'starting'} · ${Math.floor(elapsed)} s`}</span>
      {busy&&<><progress aria-label="Worker progress" max={progress?.total_s||1} value={progress?.total_s?Math.min(progress.processed_s,progress.total_s):undefined}/><button onClick={()=>void invoke('cancel_worker')}>Cancel</button></>}
      {!busy&&<button onClick={()=>{setError('');setNotice('')}}>Dismiss</button>}
    </div>}
    {page==='Home'&&<main className="home"><div className="section-title"><div><h1>Projects</h1><p>Import a video to find, edit and export highlights.</p></div><button disabled={!!busy} onClick={()=>void chooseProject()}>Open project</button></div>
      <div className="drop"><div><h2>Start with a video</h2><p>Drop a video anywhere in this window or choose a file.</p></div><button className="primary" disabled={!!busy} onClick={()=>void importVideo()}>New project</button></div>
      <h2>Recent projects</h2>{!projects.length&&<p className="empty">Projects you open or create appear here.</p>}
      <div className="recents">{projects.map(p=><section key={p.path}><button className="recent" disabled={!!busy} onClick={()=>void chooseProject(p.path)}><span className="project-thumb">{p.thumbnail&&<img loading="lazy" src={media(p.thumbnail)} alt=""/>}</span><span className="project-identity"><strong>{leaf(p.path).replace(/\.vclip\.json$/,'')}</strong><small>{leaf(p.source)}{p.duration_s? ` · ${stamp(p.duration_s)}`:''}</small></span>{p.missing&&<small className="missing-source">Source missing</small>}</button><button disabled={!!busy} onClick={()=>void work('Removing recent entry',async()=>{await call('forget',{project:p.path});await recents()})}>Remove from recent</button></section>)}</div>
    </main>}
    {page==='Workspace'&&project&&<main className="workspace" style={{'--discovery-width': `${discoveryWidth}px`, '--inspector-width': `${clipPanelWidth}px`} as CSSProperties}>
      <aside className="discovery"><h2>Discovery</h2>
        <Field label="Highlight category"><select value={options.category} onChange={e=>updateOptions('category',e.target.value)}>{channels.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field>
        <Field label="Describe the moment"><textarea value={options.prompt} maxLength={500} placeholder="e.g. A quiet moment before the action" onChange={e=>setOptions(prev=>({...prev,category:'custom',prompt:e.target.value}))}/></Field>
        <div className="discovery-actions">
          <button className="primary wide" disabled={!!busy||project.missing} onClick={()=>void analyze(false)}>{project.analysis_id&&!project.discovery?'Resume analysis':'Analyze source'}</button>
          <button className="wide" disabled={!!busy||!project.analysis_id} onClick={()=>void analyze(true)}>Search cached analysis</button>
        </div>
        <details className="disclosure"><summary>Analysis settings</summary>
        <Field label="Analysis backend"><select value={options.backend} onChange={e=>updateOptions('backend',e.target.value)}><option value="auto">Automatic</option><option value="cpu">CPU</option><option value="hip">AMD HIP</option></select></Field>
        <Field label="Sensitivity"><select value={options.sensitivity} onChange={e=>updateOptions('sensitivity',e.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></Field>
        <Field label="Maximum clips"><input type="number" min={1} max={120} value={options.limit} onChange={e=>updateOptions('limit',+e.target.value)}/></Field>
        <div className="two"><Field label="Min. seconds"><input type="number" min={.25} step={.25} value={options.minimum} onChange={e=>updateOptions('minimum',+e.target.value)}/></Field><Field label="Max. seconds"><input type="number" min={.25} step={.25} value={options.maximum} onChange={e=>updateOptions('maximum',+e.target.value)}/></Field></div>
        <Field label="Output limit (0 = unlimited)"><input type="number" min={0} value={options.budget} onChange={e=>updateOptions('budget',+e.target.value)}/></Field>
        <label className="check"><input type="checkbox" checked={options.audio} onChange={e=>updateOptions('audio',e.target.checked)}/> Experimental audio cues</label>
        <label className="check" title="Requires the optional cached Qwen checkpoint"><input type="checkbox" checked={options.context} disabled={options.category!=='auto'} onChange={e=>updateOptions('context',e.target.checked)}/> Experimental Qwen review</label>
        <button disabled={!!busy} onClick={()=>void recoveryStatus()}>Analysis status</button>{recovery&&<p>{recovery}</p>}
        </details>
      </aside>
      <PanelDivider label="Resize discovery panel" value={discoveryWidth} min={discoveryMin} max={discoveryMax} direction={1} resize={setPane}/>
      <section className="viewer">
        <div className="viewer-top"><div><h2 title={project.source}>{leaf(project.source)}</h2><small>{sourceVideo?.codec_name.toUpperCase()}{sourceVideo?.width&&sourceVideo.height?` · ${sourceVideo.width} × ${sourceVideo.height}`:''} {proxy?'· Proxy':''}</small></div><div className="actions">
          {proxy&&<button disabled={!!busy||project.missing} onClick={()=>void proxyFor()}>Proxy at playhead</button>}
          <button disabled={!!busy||project.missing} onClick={()=>{if(proxy){pendingSeek.current=position;setProxy(undefined);setPlayerError(false)}else void proxyFor(clip)}}>{proxy?'Use original':'Prepare proxy'}</button>
        </div></div>
        <div className="monitor">{project.missing?<div><p>Source is missing. Relink the original or a byte-identical copy to keep edits and analysis.</p><button onClick={async()=>{const source=await open();if(typeof source==='string'){const result=await work('Relinking video',()=>call<Project>('relink',{project:project.path,source}));if(result)load(result)}}}>Relink source</button></div>:playerError?<div><p>This source cannot play in this WebView.</p><button disabled={!!busy} onClick={()=>void proxyFor(clip)}>Prepare playback proxy</button></div>:<video ref={video} key={proxy?.path||project.source} src={media(proxy?.path||project.source)} preload="metadata" onPlay={()=>setPlaying(true)} onPause={()=>setPlaying(false)} onEnded={()=>setPlaying(false)} onError={()=>setPlayerError(true)} onLoadedMetadata={()=>{setTracks(Array.from(playbackTracks()||[]));if(video.current){video.current.playbackRate=speed;video.current.volume=volume;video.current.muted=muted;setPlaying(!video.current.paused)}if(pendingSeek.current!==null){seek(pendingSeek.current,true);pendingSeek.current=null}}} onTimeUpdate={timeUpdate}/>}</div>
        <div className="transport"><button className="icon-button play-toggle" aria-label={playing?'Pause':'Play'} title={playing?'Pause (Space)':'Play (Space)'} disabled={project.missing||playerError} onClick={()=>video.current?.paused?play():video.current?.pause()}><Icon name={playing?'pause':'play'}/></button>
          <output className="source-clock" aria-label="Source position" aria-live="off">{stamp(position)} <span>/ {stamp(duration)}</span></output>
          <button className="icon-button" aria-label="Previous highlight" title="Previous highlight ([)" onClick={()=>adjacent(-1)}><Icon name="previous"/></button><button className="icon-button" aria-label="Next highlight" title="Next highlight (])" onClick={()=>adjacent(1)}><Icon name="next"/></button>
          <button className="icon-button" aria-label="Previous source frame" title="Previous source frame (Left Arrow)" disabled={!!busy} onClick={()=>void frameStep(true)}><Icon name="back"/></button><button className="icon-button" aria-label="Next source frame" title="Next source frame (Right Arrow)" disabled={!!busy} onClick={()=>void frameStep(false)}><Icon name="forward"/></button>
          <button className="icon-button" aria-label={muted?'Unmute':'Mute'} title={muted?'Unmute':'Mute'} disabled={project.missing||playerError} onClick={()=>{setMuted(!muted);if(video.current)video.current.muted=!muted}}><Icon name={muted?'muted':'volume'}/></button>
          <input type="range" className="volume" aria-label="Playback volume" title="Playback volume" min={0} max={1} step={.05} value={volume} onChange={e=>{const level=+e.target.value;setVolume(level);if(video.current)video.current.volume=level}}/>
          <button className="icon-button" aria-label="Fullscreen" title="Fullscreen" onClick={()=>void video.current?.requestFullscreen().catch(()=>{})}><Icon name="fullscreen"/></button>
          <Field label="Speed"><select value={speed} onChange={e=>{setSpeed(+e.target.value);if(video.current)video.current.playbackRate=+e.target.value}}>{[.5,1,1.5,2].map(rate=><option key={rate} value={rate}>{rate}×</option>)}</select></Field>
          <label><input type="checkbox" checked={loop} onChange={e=>setLoop(e.target.checked)}/> Loop clip</label>
          {tracks.length>1&&<Field label="Playback audio"><select defaultValue={tracks.findIndex(t=>t.enabled)} onChange={e=>{Array.from(playbackTracks()||[]).forEach((track,i)=>{track.enabled=i===+e.target.value})}}>{tracks.map((t,i)=><option key={i} value={i}>{t.label||`Track ${i+1}`}</option>)}</select></Field>}
        </div>
      </section>
      <PanelDivider label="Resize inspector panel" value={clipPanelWidth} min={inspectorMin} max={inspectorMax} direction={-1} resize={setInspectorWidth}/>
      <aside className="results">
        <div className="inspector-tabs" aria-label="Right panel">{['Highlights','Clip','Montage'].map(name=>
          <button key={name} aria-pressed={rightTab===name} onClick={()=>setRightTab(name)}>{name}</button>)}</div>
      <div className="inspector-panel" hidden={rightTab!=='Highlights'}><div className="section-title"><h2>Highlights</h2><span>{selected.length} selected</span></div><div className="tabs">{['Selected','Ranked','Rejected'].map(t=><button aria-pressed={lane===t} key={t} onClick={()=>setLane(t)}>{t}</button>)}</div>
        <details className="disclosure"><summary>Filters and batch actions</summary><div className="two"><Field label="Filter"><select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All categories</option>{channels.slice(1).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></Field><Field label="Sort"><select value={sort} onChange={e=>setSort(e.target.value)}><option value="relevance">Relevance</option><option value="timestamp">Timestamp</option><option value="duration">Duration</option></select></Field></div>
        <label className="check"><input type="checkbox" checked={hideDuplicates} onChange={e=>setHideDuplicates(e.target.checked)}/> Hide near-duplicates</label>
        <div className="actions"><button disabled={!!busy||!marked.length} onClick={()=>persist(candidates.filter(c=>marked.includes(c.id)).reduce((next,c)=>update(next,c,{selected:true,decision:c.decision==='irrelevant'?undefined:c.decision}),edits))}>Include marked</button><button disabled={!!busy||marked.length<2} onClick={mergeMarked}>Merge marked</button></div>
        </details>
        {list.length?<CandidateList clips={list} render={renderClip}/>:<p className="empty">{busy==='Analyzing source'||progress?.stage==='analyze'&&busy?'Analysis is running. Highlights appear here when it finishes.':project.discovery?'No clips in this view.':'Analyze the source to find highlights.'}</p>}
        </div>
        <div className="inspector-panel" hidden={rightTab!=='Clip'}>
        {clip&&!clip.deleted&&<section className="edit"><div className="section-title"><h3>Clip boundaries</h3><span>{edited.has(clip.id)?original.has(clip.id)?'Edited':'Manual':refined.has(clip.id)?'Refined':'Original'}</span></div><form key={`${clip.id}-${clip.start_s}-${clip.end_s}-${clip.category}-${clip.name}-${clip.notes}`} onSubmit={e=>{
          e.preventDefault()
          const data=new FormData(e.currentTarget)
          const start=+String(data.get('start')),end=+String(data.get('end'))
          if(!validRange(start,end,duration)){
            setClipError({id:clip.id,message:end<=start?'Out must be later than In.':'Keep In and Out within the source duration.'})
            return
          }
          setClipError(undefined)
          change(clip,{start_s:time(start),end_s:time(end),category:String(data.get('category')),name:String(data.get('name')).trim(),notes:String(data.get('notes')).trim()})
        }}>
          <Field label="In (seconds)"><input name="start" type="number" min={0} step={.000001} required aria-invalid={clipError?.id===clip.id} aria-describedby={clipError?.id===clip.id?'clip-boundary-error':undefined} defaultValue={clip.start_s.toFixed(6)}/></Field>
          <Field label="Out (seconds)"><input name="end" type="number" min={0} step={.000001} required aria-invalid={clipError?.id===clip.id} aria-describedby={clipError?.id===clip.id?'clip-boundary-error':undefined} defaultValue={clip.end_s.toFixed(6)}/></Field>
          {clipError?.id===clip.id&&<p className="field-error" id="clip-boundary-error" role="alert">{clipError.message}</p>}
          <button className="primary" disabled={!!busy}>Save edit</button>
          <Field label="Category"><select name="category" defaultValue={clip.category}>{channels.slice(1,5).map(([id,label])=><option key={id} value={id}>{label}</option>)}{!channels.slice(1,5).some(c=>c[0]===clip.category)&&<option value={clip.category}>{clip.category}</option>}</select></Field>
          <Field label="Clip name"><input name="name" maxLength={120} defaultValue={clip.name||''}/></Field><Field label="Feedback notes"><input name="notes" maxLength={4000} defaultValue={clip.notes||''}/></Field>
        </form><div className="actions">
          <button onClick={()=>play(clip)}>Preview edit</button><button disabled={!original.has(clip.id)} onClick={()=>play(original.get(clip.id))}>Original</button><button disabled={!refined.has(clip.id)} onClick={()=>play(refined.get(clip.id))}>Refined</button>
          </div><details className="disclosure clip-actions"><summary>Clip actions</summary><div className="actions"><button disabled={!!busy||!original.has(clip.id)} onClick={()=>{const bounds=original.get(clip.id)!;change(clip,{start_s:bounds.start_s,end_s:bounds.end_s})}}>Restore original</button>
          <button disabled={!!busy} title="Split at playhead (S)" onClick={splitActive}>Split</button>
          <button disabled={!!busy} onClick={()=>{const id=crypto.randomUUID();persist([...edits,{...clip,id,origin_id:clip.origin_id||clip.id,name:`${clip.name||'Clip'} copy`,decision:undefined,selected:true}]);setActive(id)}}>Duplicate</button>
          <button disabled={!!busy} onClick={()=>{change(clip,{deleted:true,selected:false});setActive('')}}>Delete clip</button>
          <button disabled={!!busy} onClick={async()=>{const result=await work('Generating thumbnail',()=>call<{path:string}>('thumbnail',{project:project.path,time:clip.start_s}));if(result)setThumbs(prev=>({...prev,[clip.id]:result.path}))}}>Thumbnail</button>
        </div><div className="actions feedback">
          <button disabled={!!busy} aria-pressed={clip.decision==='useful'} onClick={()=>change(clip,{decision:'useful'})}>Useful</button><button disabled={!!busy} aria-pressed={clip.decision==='irrelevant'} onClick={()=>change(clip,{decision:'irrelevant',selected:false})}>Irrelevant</button>
          <button disabled={!!busy} onClick={()=>void feedback()}>Export feedback</button>
        </div></details></section>}
        {!clip&&<p className="empty">Select a highlight or add a manual clip to edit its boundaries.</p>}
        </div>
        <div className="inspector-panel" hidden={rightTab!=='Montage'}>
        <section className="sequence"><div className="section-title"><h3>Montage sequence</h3><span>{ordered.length} clips · {stamp(totalOutput)}</span></div>
          <div className="actions"><button disabled={!ordered.length} onClick={()=>play(undefined,ordered)}>Preview sequence</button><button disabled={!!busy||!ordered.length} onClick={()=>persist(edits,[...selected].sort((a,b)=>a.start_s-b.start_s).map(c=>c.id))}>Chronological order</button></div>
          {ordered.length?<ol>{ordered.map((c,i)=><li key={c.id} data-clip={c.id} className={dropClip===c.id?'drop-target':''}>
            <button className="icon-button drag-clip" title="Drag to reorder" aria-label="Drag clip to reorder" disabled={!!busy} onPointerDown={e=>{
              if(e.button!==0)return
              draggingClip.current=c.id;e.currentTarget.setPointerCapture(e.pointerId)
            }} onPointerMove={e=>{if(draggingClip.current)setDropClip((document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-clip]') as HTMLElement|null)?.dataset.clip||'')}}
              onPointerUp={e=>{const from=draggingClip.current;draggingClip.current='';setDropClip('')
                const to=(document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-clip]') as HTMLElement|null)?.dataset.clip
                if(from&&to&&from!==to)persist(edits,move(ordered.map(x=>x.id),from,to))
              }} onPointerCancel={()=>{draggingClip.current='';setDropClip('')}}><Icon name="grip"/></button>
            <button className="sequence-clip" title={c.name||c.category} onClick={()=>selectClip(c)}><span>{c.name||c.category}</span><small>{stamp(length(c))}</small></button>
            <button className="icon-button" disabled={!!busy||i===0} title="Move clip up" aria-label="Move clip up" onClick={()=>persist(edits,move(ordered.map(x=>x.id),c.id,ordered[i-1].id))}><Icon name="up"/></button>
            <button className="icon-button" disabled={!!busy||i===ordered.length-1} title="Move clip down" aria-label="Move clip down" onClick={()=>persist(edits,move(ordered.map(x=>x.id),c.id,ordered[i+1].id))}><Icon name="down"/></button>
            <button className="icon-button" disabled={!!busy} title="Remove from montage" aria-label="Remove from montage" onClick={()=>change(c,{selected:false})}><Icon name="remove"/></button>
          </li>)}</ol>:<p>Select highlights or add a manual clip.</p>}
        </section>
        </div>
      </aside>
      <div className="timeline-dock">
        <Timeline source={project.path} duration={duration} position={position} clips={timelineClips} selected={selectedIds} active={clip?.deleted?undefined:clip} inPoint={inPoint} outPoint={outPoint}
          busy={!!busy} seek={seek} select={selectClip} trim={(cut,start,end)=>change(cut,{start_s:time(start),end_s:time(end)})} refresh={refreshTimeline} asset={media}/>
        <div className="actions editing-tools">
          <button title="Set In (I)" disabled={!!busy} onClick={()=>markPoint('inPoint')}>Set In</button><button title="Set Out (O)" disabled={!!busy} onClick={()=>markPoint('outPoint')}>Set Out</button>
          <button disabled={!!busy||(inPoint===null&&outPoint===null)} onClick={()=>void saveHistory(record(history,{...history.present,inPoint:null,outPoint:null}))}>Clear marks</button>
          <button disabled={!!busy||duration<=0||project.missing} onClick={()=>{manual();setRightTab('Clip')}}>Add manual clip</button>
          <button title="Ctrl+Z" disabled={!!busy||!history.past.length} onClick={()=>void saveHistory(undo(history))}>Undo</button><button title="Ctrl+Shift+Z" disabled={!!busy||!history.future.length} onClick={()=>void saveHistory(redo(history))}>Redo</button>
        </div>
      </div>
    </main>}
    {page==='Export'&&project&&<main className="settings export-page"><h1>Export</h1><p>{selected.length} clips selected · {stamp(totalOutput)} source duration {estimatedBits>0?`· about ${(estimatedBits*totalOutput/8_000_000).toFixed(1)} MB`:''}. Outputs are published after validation.</p><div className="settings-grid"><section><h2>Output</h2>
      <Field label="Output folder"><button onClick={async()=>{const path=await open({directory:true});if(typeof path==='string')setDestination(path)}}>{destination||settings.exports||'Choose folder'}</button></Field>
      <Field label="File layout"><select value={montage?'montage':'separate'} onChange={e=>setMontage(e.target.value==='montage')}><option value="separate">Separate clips</option><option value="montage">Ordered montage</option></select></Field>
      {montage&&ordered.length>1&&<ol>{ordered.map((c,i)=><li key={c.id}>{c.name||stamp(c.start_s)} <button disabled={i===0||!!busy} onClick={()=>persist(edits,move(ordered.map(item=>item.id),c.id,ordered[i-1].id))}>Move up</button></li>)}</ol>}
      <Field label="Output naming template"><input maxLength={120} value={template} placeholder="{project}-{index}-{clip}" onChange={e=>setTemplate(e.target.value)}/></Field>
      <small title="Optional tokens: {project}, {clip}, {index}, {id}">Use project, clip, index or ID tokens. Empty uses unique names.</small>
      <Field label="Export mode"><select value={mode} onChange={e=>setMode(e.target.value)}><option value="precise">Precise re-encode</option><option value="quick">Quick stream copy</option></select></Field><small>{mode==='quick'?'Copies compressed streams. Boundaries can move to keyframes.':'Trims at source timestamps and encodes new streams.'}</small>
      <div className="two"><Field label="Container"><select value={container} onChange={e=>setContainer(e.target.value)}>{['.mp4','.mkv','.mov','.webm','.avi','.ts'].map(x=><option key={x}>{x}</option>)}</select></Field>
      <Field label="Audio track"><select value={audio} onChange={e=>setAudio(e.target.value)}><option value="default">Default</option><option value="none">None</option><option value="all">All tracks</option>{project.probe.streams.filter(s=>s.codec_type==='audio').map(s=><option key={s.index} value={s.index}>{s.tags?.language||s.codec_name} · {s.index}</option>)}</select></Field></div>
      <fieldset disabled={mode==='quick'}><legend>Encoding</legend><div className="two"><Field label="Encoder"><select value={provider} onChange={e=>setProvider(e.target.value)}>{['cpu','amf','nvenc','qsv'].map(p=><option key={p} value={p}>{p.toUpperCase()}{p!=='cpu'?' · '+(encoders.find(e=>e.provider===p&&e.codec===codec)?.state||'untested'):''}</option>)}</select></Field><Field label="Codec"><select value={codec} onChange={e=>setCodec(e.target.value)}>{['h264','hevc','av1'].map(c=><option key={c}>{c}</option>)}</select></Field></div>
      <div className="two"><Field label={provider==='cpu'?'Quality (CRF)':provider==='amf'?'Quality (QP)':'Encoder quality'}><input disabled={bitrate>0} type="number" min={1} max={51} value={quality} onChange={e=>setQuality(+e.target.value)}/></Field><Field label="Resolution edge"><select value={edge} onChange={e=>setEdge(+e.target.value)}>{[0,720,1080,1440,2160,3840].map(n=><option key={n} value={n}>{n||'Original'}</option>)}</select></Field></div>
      <Field label="Target bitrate (kb/s, 0 uses quality)"><input type="number" min={0} max={200000} step={100} value={bitrate} onChange={e=>setBitrate(+e.target.value)}/></Field></fieldset>
      <label className="check"><input type="checkbox" checked={fallback} onChange={e=>setFallback(e.target.checked)}/> {mode==='quick'?'Allow precise fallback':'Allow CPU fallback'}</label>
      <button className="primary" disabled={!!busy||!selected.length||project.missing} onClick={()=>void submitExport()}>Export selected clips</button></section>
      <section><h2>Export queue</h2>{progress?.stage==='export'&&busy&&<div className="job"><strong>Encoding item {(progress.item??0)+1}</strong><p>{stamp(progress.processed_s)} / {stamp(progress.total_s||0)}</p></div>}{!jobs.length&&!busy&&<p>No exports for this project.</p>}{jobs.map(j=><div className="job" key={j.id}><strong className="job-state" data-state={j.state}>{j.state==='complete'?'Validated':j.state}</strong> <small>{j.id.slice(0,8)}</small>{j.error&&<p>{j.error}</p>}{j.items?.map(item=><p key={item.output}>{leaf(item.output)} · {item.state}{item.state==='complete'? ' · validated':''}</p>)}<div className="actions"><button disabled={!!busy} onClick={async()=>{const result=await work('Loading export',()=>call<Job>('export_status',{project:project.path,job:j.id}));if(result)setJobs(old=>old.map(x=>x.id===j.id?result:x))}}>Details</button>{j.state==='complete'?<button disabled={!!busy} onClick={()=>void work('Opening output folder',()=>call('open_folder',{project:project.path,job:j.id}))}>Open folder</button>:<button disabled={!!busy} onClick={async()=>{const result=await work('Resuming export',()=>call<Job>('export_resume',{project:project.path,job:j.id}));if(result)setJobs(old=>old.map(x=>x.id===j.id?result:x))}}>Resume</button>}</div></div>)}</section>
    </div></main>}
    {page==='Settings'&&<main className="settings preferences">
      <div className="section-title page-heading"><h1>Settings</h1><button className="primary" disabled={!!busy} onClick={async()=>{const result=await work('Saving settings',()=>call('save_settings',{settings}));if(result)setNotice('Settings saved.')}}>Save settings</button></div>
      <div className="preferences-layout">
        <nav aria-label="Settings sections">{settingsSections.map(name=><button key={name} aria-current={preferenceTab===name?'page':undefined} onClick={()=>setPreferenceTab(name)}>{name}</button>)}</nav>
        <div className="preferences-content">
          <section hidden={preferenceTab!=='General'}><h2>General</h2><Field label="Startup"><select value={settings.startup||'home'} onChange={e=>setSettings({...settings,startup:e.target.value})}><option value="home">Projects</option><option value="recent">Last project</option></select></Field><Field label="Language"><select value={settings.language||'en'} onChange={e=>setSettings({...settings,language:e.target.value})}><option value="en">English</option></select></Field>
      </section>
          <section hidden={preferenceTab!=='Appearance'}><h2>Appearance</h2><Field label="Appearance"><select value={settings.theme||'system'} onChange={e=>setSettings({...settings,theme:e.target.value})}><option value="system">System</option><option value="dark">Dark</option><option value="light">Light</option></select></Field>
      </section>
          <section hidden={preferenceTab!=='AI and performance'}><h2>AI and performance</h2>{[['python','Python 3.12'],['ffmpeg','FFmpeg'],['ffprobe','FFprobe']].map(([key,label])=><Field key={key} label={label}><span className="path-field"><input value={settings[key]||''} placeholder="Detect automatically" onChange={e=>setSettings({...settings,[key]:e.target.value})}/><button onClick={async()=>{const path=await open({filters:[{name:'Executable',extensions:['exe']}]});if(typeof path==='string')setSettings({...settings,[key]:path})}}>Browse</button></span></Field>)}
      <Field label="Default analysis backend"><select value={settings.backend||'auto'} onChange={e=>setSettings({...settings,backend:e.target.value})}><option value="auto">Automatic</option><option value="cpu">CPU</option><option value="hip">AMD HIP</option></select></Field><p>Fast CLIP and optional Qwen review use locally installed model weights.</p></section>
          <section hidden={preferenceTab!=='Playback'}><h2>Playback</h2><p>Prepare a proxy in the workspace when the original cannot play. Export uses the original source.</p><button onClick={()=>setPreferenceTab('Storage')}>Preview proxy location</button></section>
          <section hidden={preferenceTab!=='Export'}><h2>Export</h2><p>Test encoders on this computer before choosing a hardware encoder.</p><button onClick={()=>setPreferenceTab('Diagnostics')}>Encoder diagnostics</button></section>
          <section hidden={preferenceTab!=='Storage'}><h2>Storage</h2>{[['project_home','Projects'],['model_cache','AI model cache'],['runtime_cache','Runtime downloads'],['temporary','Temporary files'],['thumbnails','Thumbnails'],['proxies','Preview proxies'],['exports','Export destinations']].map(([key,label])=><Field key={key} label={label}><span className="path-field"><input value={settings[key]||''} placeholder="Use worker default" onChange={e=>setSettings({...settings,[key]:e.target.value})}/><button onClick={async()=>{const path=await open({directory:true});if(typeof path==='string')setSettings({...settings,[key]:path})}}>Browse</button></span></Field>)}
      <div className="actions"><button disabled={!!busy} onClick={async()=>{const result=await work('Reading storage',()=>call<object>('storage',{project:project?.path}));if(result)setDiagnostic(result)}}>Show disk usage</button><button disabled={!!busy||!project} onClick={async()=>{const result=await work('Cleaning project staging',()=>call<object>('clean',{project:project?.path}));if(result)setDiagnostic(result)}}>Clean project staging</button></div></section>
          <section hidden={preferenceTab!=='Diagnostics'}><h2>Diagnostics</h2><div className="actions"><button disabled={!!busy} onClick={async()=>{const result=await work('Checking runtime',()=>call<object>('diagnostics'));if(result)setDiagnostic(result)}}>Check runtime</button><button disabled={!!busy} onClick={async()=>{const result=await work('Testing encoders',()=>call<{encoders:Encoder[]}>('capabilities'));if(result){setEncoders(result.encoders);setDiagnostic(result.encoders.map(({provider,codec,state})=>({provider,codec,state})))}}}>Test encoders</button></div></section>
          <section hidden={preferenceTab!=='About'}><h2>About</h2><p>VectoClip 0.3.0 · Internal development build</p><p>Made with ❤️ by SimpleCraft</p><p>Third-party notices are in the repository license audit.</p></section>
          {diagnostic&&(preferenceTab==='Diagnostics'||preferenceTab==='Storage')&&<pre>{JSON.stringify(diagnostic,null,2)}</pre>}
        </div>
      </div>
    </main>}

  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
