import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { convertFileSrc, invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import { getCurrentWebview } from '@tauri-apps/api/webview'
import { open, save } from '@tauri-apps/plugin-dialog'
import './style.css'

type Cut = { id: string; start_s: number; end_s: number; category: string; relevance?: number; selected?: boolean }
type Project = { path: string; source: string; missing: boolean; analysis_id?: string; thumbnail?: string; context_warning?:string; probe: {duration_s: number; video_stream: number; container_origin_s: number; decode:{origin_s:number}; streams: {index:number;codec_type:string;codec_name:string;width?:number;height?:number;tags?:{language?:string}}[]}; edits: Cut[]; options: Partial<Options>; discovery?: {ranked: Cut[]; editable?: Cut[]; candidates: Cut[]} }
type Options = { category: string; prompt: string; backend: string; audio: boolean; context: boolean; sensitivity: string; limit: number; minimum: number; maximum: number; budget: number }
type Settings = Record<string, string>
type Progress = { stage: string; processed_s: number; total_s: number | null; job_id?: string }
type Job = {id:string;state:string;error?:string;items?:{output:string;state:string;done_s:number}[]}
type Encoder = {provider:string;codec:string;state:string}
type Proxy = {path:string;mapping:{source_first_s:number;proxy_first_s:number;scale:number}}
const channels: [string,string][] = [['auto','Automatic'],['aura','Aura / badass'],['action','Fighting / action'],['emotional','Emotional'],['cinematic','Epic / cinematic'],['custom','Custom search']]
const defaults: Options = {category:'auto', prompt:'', backend:'auto', audio:false,context:false,sensitivity:'medium', limit:12, minimum:2, maximum:12,budget:0}
const leaf = (value: string) => value.split(/[\\/]/).pop() || value
const stamp = (s: number) => Number.isFinite(s) ? `${Math.floor(s/60)}:${(s%60).toFixed(2).padStart(5,'0')}` : '0:00.00'
const call = <T,>(operation: string, values: object = {}) => invoke<T>('worker',{request:{operation,...values}})
const media = (path?: string) => path ? convertFileSrc(path) : undefined

function Field({label, children}: {label:string;children:ReactNode}) {
  return <label className="field"><span>{label}</span>{children}</label>
}
function App() {
  const [page,setPage] = useState('Home')
  const [settings,setSettings] = useState<Settings>({})
  const [projects,setProjects] = useState<{path:string;source:string;thumbnail:string}[]>([])
  const [project,setProject] = useState<Project>()
  const [options,setOptions] = useState<Options>(defaults)
  const [edits,setEdits] = useState<Cut[]>([])
  const [active,setActive] = useState('')
  const [lane,setLane] = useState('Selected')
  const [offset,setOffset] = useState(0)
  const [position,setPosition] = useState(0)
  const [proxy,setProxy] = useState<Proxy>()
  const [playerError,setPlayerError] = useState(false)
  const [previewEnd,setPreviewEnd] = useState<number>()
  const [thumbs,setThumbs] = useState<Record<string,string>>({})
  const [busy,setBusy] = useState('')
  const [progress,setProgress] = useState<Progress>()
  const [elapsed,setElapsed] = useState(0)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState('')
  const [diagnostic,setDiagnostic] = useState<object>()
  const [encoders,setEncoders] = useState<Encoder[]>([])
  const [jobs,setJobs] = useState<Job[]>([])
  const [destination,setDestination] = useState('')
  const [container,setContainer] = useState('.mp4')
  const [montage,setMontage] = useState(false)
  const [order,setOrder] = useState<string[]>([])
  const [rankLimit,setRankLimit] = useState(30)
  const [mode,setMode] = useState('precise')
  const [provider,setProvider] = useState('cpu')
  const [codec,setCodec] = useState('h264')
  const [quality,setQuality] = useState(20)
  const [edge,setEdge] = useState(0)
  const [audio,setAudio] = useState('default')
  const [fallback,setFallback] = useState(false)
  const [pane,setPane] = useState(270)
  const video = useRef<HTMLVideoElement>(null)
  const running = useRef(false)

  async function work<T>(label:string, action:()=>Promise<T>): Promise<T|undefined> {
    if (running.current) return
    running.current = true
    setBusy(label);setError('');setNotice('');setElapsed(0);setProgress(undefined)
    const start=Date.now()
    const timer=setInterval(()=>setElapsed((Date.now()-start)/1000),400)
    try { return await action() }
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
    setProject(p);setEdits(p.edits);setActive('');setOffset(0);setProxy(undefined);setPosition(0)
    setPlayerError(false);setThumbs({});setJobs([]);setOrder([]);setRankLimit(30);setOptions({...defaults,backend:settings.backend||'auto',...p.options})
    setPage('Workspace')
  }
  async function chooseProject(path?:string) {
    const picked=path||await open({multiple:false,filters:[{name:'VectoClip project',extensions:['json']}]})
    if (typeof picked!=='string') return
    const result=await work('Opening project',()=>call<Project>('open',{project:picked}))
    if(result) load(result)
  }
  async function importVideo(path?:string) {
    if(running.current) return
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
      if(!initial.python){setPage('Settings');setError('Choose your Python 3.12 environment.');return}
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
      if(payload.type==='drop' && payload.paths[0]){
        const first=payload.paths[0]
        if(first.toLowerCase().endsWith('.vclip.json')) void chooseProject(first)
        else void importVideo(first)
      }
    })
    return ()=>{void detach.then(fn=>fn())}
  },[settings.project_home])
  useEffect(()=>{document.documentElement.dataset.theme=settings.theme||'system'},[settings.theme])

  const ranked=project?.discovery?.ranked||[]
  const chosen=project?.discovery?.candidates||[]
  const original=new Map(ranked.map(c=>[c.id,c]))
  const refined=new Map([...(project?.discovery?.editable||[]),...chosen].map(c=>[c.id,c]))
  const edited=new Map(edits.map(c=>[c.id,c]))
  const selected=[...chosen.map(c=>edited.get(c.id)||{...c,selected:true}),...edits.filter(c=>!chosen.some(x=>x.id===c.id))]
    .filter(c=>c.selected)
  const ordered=[...order.map(id=>selected.find(c=>c.id===id)).filter((c):c is Cut=>!!c),...selected.filter(c=>!order.includes(c.id))]
  const list=lane==='Ranked'?ranked.map(c=>edited.get(c.id)||refined.get(c.id)||c):selected
  const clip=edited.get(active)||refined.get(active)||original.get(active)
  const duration=project?.probe.duration_s||video.current?.duration||0
  const sourceOffset=project ? project.probe.decode.origin_s-project.probe.container_origin_s : 0
  const toMedia=(value:number)=>proxy?proxy.mapping.proxy_first_s+(value-proxy.mapping.source_first_s)/proxy.mapping.scale:value+sourceOffset
  const toSource=(value:number)=>proxy?proxy.mapping.source_first_s+(value-proxy.mapping.proxy_first_s)*proxy.mapping.scale:value-sourceOffset
  const seek=(value:number)=>{if(video.current && Number.isFinite(value)){video.current.currentTime=Math.max(0,toMedia(value));setPosition(value)}}
  const play=(cut?:Cut)=>{if(cut){seek(cut.start_s);setPreviewEnd(cut.end_s)}else setPreviewEnd(undefined);void video.current?.play().catch(()=>{})}
  function persist(next:Cut[]) {
    setEdits(next)
    if(project) void work('Saving edits',()=>call('save_edits',{project:project.path,edits:next}))
  }
  function change(cut:Cut, patch:Partial<Cut>) {
    persist([...edits.filter(e=>e.id!==cut.id),{...cut,selected:selected.some(s=>s.id===cut.id),...patch}])
  }
  async function analyze(search:boolean) {
    if(!project)return
    const result=await work(search?'Searching cached analysis':'Analyzing source',()=>call<Project>(search?'search':'analyze',{project:project.path,options}))
    if(result){setProject(result);setNotice(`${result.discovery?.candidates.length||0} selected highlights · ${result.discovery?.ranked.length||0} ranked candidates`);if(result.context_warning)setError('Qwen review was unavailable. CLIP results are ready. '+result.context_warning)}
    else if(!running.current){const refreshed=await call<Project>('open',{project:project.path}).catch(()=>undefined);if(refreshed)setProject(refreshed)}
  }
  async function proxyFor(cut?:Cut) {
    if(!project)return
    const start=cut?.start_s??Math.min(position,Math.max(0,duration-1))
    const end=cut?.end_s??Math.min(duration,start+90)
    const result=await work('Preparing playback proxy',()=>call<Proxy>('proxy',{project:project.path,start,end}))
    if(result){setProxy(result);setPlayerError(false);setPosition(start);setPreviewEnd(cut?.end_s)}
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
      montage,clips:ordered,profile:{mode,provider,codec,quality,max_edge:mode==='precise'&&edge?edge:null,audio:audio.includes(',')?audio.split(',').map(Number):/^\d+$/.test(audio)?[Number(audio)]:audio,
        fallback_cpu:mode==='precise'&&fallback,fallback_precise:mode==='quick'&&fallback}}))
    if(result){setJobs(old=>[...old.filter(j=>j.id!==result.id),result]);setNotice('Export validated and saved.')}
    else {const restored=await call<{jobs:Job[]}>('export_status',{project:project.path}).catch(()=>undefined);if(restored)setJobs(restored.jobs)}
  }
  function renderClip(cut:Cut) {
    return <div className={'clip-row '+(cut.id===active?'active':'')} key={cut.id}>
      <button className="clip-pick" onClick={()=>{setActive(cut.id);seek(cut.start_s)}} title="Open clip">
        {thumbs[cut.id]?<img alt="" src={media(thumbs[cut.id])}/>:<span className="clip-placeholder">▱</span>}
        <span><strong>{channels.find(c=>c[0]===cut.category)?.[1]||'Manual clip'}</strong><small>{stamp(cut.start_s)} – {stamp(cut.end_s)}</small></span>
      </button>
      <input aria-label="Include clip in export" type="checkbox" checked={selected.some(c=>c.id===cut.id)} disabled={!!busy} onChange={e=>change(cut,{selected:e.target.checked})}/>
    </div>
  }

  return <div className="app">
    <header><div className="wordmark"><span className="mark">▶</span>VectoClip</div><nav aria-label="Main">
      {['Home','Workspace','Export','Settings'].map(name=><button key={name} aria-current={page===name?'page':undefined} disabled={!!busy||!project&&['Workspace','Export'].includes(name)} onClick={()=>name==='Export'?void showExport():name==='Home'?void work('Loading projects',async()=>{await recents();setPage('Home')}):setPage(name)}>{name}</button>)}
    </nav><span className="header-source">{project?leaf(project.source):'Windows development build'}</span></header>
    {(busy||error||notice)&&<div className={'status '+(error?'error':'')} role={error?'alert':'status'}>
      <span title={progress?.job_id}>{error||notice||`${busy} · ${progress?.stage.replaceAll('_',' ')||'starting'} · ${Math.floor(elapsed)} s`}</span>
      {busy&&<><progress aria-label="Worker progress" max={progress?.total_s||1} value={progress?.total_s?Math.min(progress.processed_s,progress.total_s):undefined}/><button onClick={()=>void invoke('cancel_worker')}>Cancel</button></>}
      {!busy&&<button onClick={()=>{setError('');setNotice('')}}>Dismiss</button>}
    </div>}
    {page==='Home'&&<main className="home"><div className="section-title"><div><h1>Projects</h1><p>Import a video to find, edit and export highlights.</p></div><button disabled={!!busy} onClick={()=>void chooseProject()}>Open project</button></div>
      <div className="drop"><span className="drop-icon">＋</span><h2>Drop a video here</h2><button className="primary" disabled={!!busy} onClick={()=>void importVideo()}>New project</button></div>
      <h2>Recent projects</h2>{!projects.length&&<p>No recent projects.</p>}
      <div className="recents">{projects.map(p=><section key={p.path}><button className="recent" disabled={!!busy} onClick={()=>void chooseProject(p.path)}>{p.thumbnail&&<img src={media(p.thumbnail)} alt=""/>}<strong>{leaf(p.path).replace(/\.vclip\.json$/,'')}</strong><small>{leaf(p.source)}</small></button><button disabled={!!busy} onClick={()=>void work('Removing recent entry',async()=>{await call('forget',{project:p.path});await recents()})}>Remove from recent</button></section>)}</div>
    </main>}
    {page==='Workspace'&&project&&<main className="workspace" style={{gridTemplateColumns:`${pane}px minmax(300px,1fr) 285px`}}>
      <aside><h2>Discovery</h2>
        <Field label="Highlight category"><select value={options.category} onChange={e=>updateOptions('category',e.target.value)}>{channels.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field>
        {options.category==='custom'&&<Field label="Describe the moment"><textarea value={options.prompt} maxLength={500} onChange={e=>updateOptions('prompt',e.target.value)}/></Field>}
        <Field label="Analysis backend"><select value={options.backend} onChange={e=>updateOptions('backend',e.target.value)}><option value="auto">Automatic</option><option value="cpu">CPU</option><option value="hip">AMD HIP</option></select></Field>
        <Field label="Sensitivity"><select value={options.sensitivity} onChange={e=>updateOptions('sensitivity',e.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></Field>
        <Field label="Maximum clips"><input type="number" min={1} max={120} value={options.limit} onChange={e=>updateOptions('limit',+e.target.value)}/></Field>
        <div className="two"><Field label="Min. seconds"><input type="number" min={.25} step={.25} value={options.minimum} onChange={e=>updateOptions('minimum',+e.target.value)}/></Field><Field label="Max. seconds"><input type="number" min={.25} step={.25} value={options.maximum} onChange={e=>updateOptions('maximum',+e.target.value)}/></Field></div>
        <Field label="Output limit (0 = unlimited)"><input type="number" min={0} value={options.budget} onChange={e=>updateOptions('budget',+e.target.value)}/></Field>
        <label className="check"><input type="checkbox" checked={options.audio} onChange={e=>updateOptions('audio',e.target.checked)}/> Experimental audio cues</label>
        <label className="check" title="Requires the optional cached Qwen checkpoint"><input type="checkbox" checked={options.context} disabled={options.category!=='auto'} onChange={e=>updateOptions('context',e.target.checked)}/> Experimental Qwen review</label>
        <button className="primary wide" disabled={!!busy||project.missing} onClick={()=>void analyze(false)}>{project.analysis_id&&!project.discovery?'Resume analysis':'Analyze source'}</button>
        <button className="wide" disabled={!!busy||!project.analysis_id} onClick={()=>void analyze(true)}>Search cached analysis</button>
        <Field label="Left panel width"><input type="range" min={210} max={340} value={pane} onChange={e=>setPane(+e.target.value)}/></Field>
      </aside>
      <section className="viewer">
        <div className="viewer-top"><div><h2>{leaf(project.source)}</h2><small>{project.probe.streams.find(s=>s.index===project.probe.video_stream)?.codec_name.toUpperCase()} · {stamp(duration)} {proxy?'· Proxy':''}</small></div><button disabled={!!busy||project.missing} onClick={()=>proxy?(setProxy(undefined),setPlayerError(false)):void proxyFor(clip)}>{proxy?'Use original':'Prepare proxy'}</button></div>
        <div className="monitor">{project.missing?<div><p>Source is missing.</p><button onClick={async()=>{const source=await open();if(typeof source==='string'){const result=await work('Relinking video',()=>call<Project>('relink',{project:project.path,source}));if(result)load(result)}}}>Relink source</button></div>:playerError?<div><p>This source cannot play in this WebView.</p><button disabled={!!busy} onClick={()=>void proxyFor(clip)}>Prepare playback proxy</button></div>:<video ref={video} key={proxy?.path||project.source} src={media(proxy?.path||project.source)} controls preload="metadata" onError={()=>setPlayerError(true)} onTimeUpdate={()=>{if(video.current){const t=toSource(video.current.currentTime);setPosition(Math.max(0,t));if(previewEnd!==undefined&&t>=previewEnd){video.current.pause();setPreviewEnd(undefined)}}}}/>}</div>
        <div className="transport"><button onClick={()=>video.current?.paused?play():video.current?.pause()}>Play / pause</button><span>{stamp(position)} / {stamp(duration)}</span><Field label="Speed"><select defaultValue="1" onChange={e=>{if(video.current)video.current.playbackRate=+e.target.value}}>{[.5,1,1.5,2].map(rate=><option key={rate} value={rate}>{rate}×</option>)}</select></Field><button disabled={!!busy||duration<=0} onClick={()=>{const id=crypto.randomUUID();const start=Math.min(position,Math.max(0,duration-.1));persist([...edits,{id,start_s:start,end_s:Math.min(duration,start+3),category:'cinematic',selected:true}]);setActive(id)}}>Add manual clip</button></div>
        <div className="timeline" aria-label="Timeline">{selected.map(c=><button key={c.id} title={`${stamp(c.start_s)} – ${stamp(c.end_s)}`} aria-label={`Seek to clip at ${stamp(c.start_s)}`} style={{left:`${c.start_s/Math.max(duration,1)*100}%`,width:`${Math.max(.8,(c.end_s-c.start_s)/Math.max(duration,1)*100)}%`}} onClick={()=>{setActive(c.id);seek(c.start_s)}}/>)}</div>
        <input aria-label="Seek source timeline" type="range" min={0} max={duration||1} step={.01} value={offset||Math.min(duration,position)} onChange={e=>{setOffset(+e.target.value);seek(+e.target.value)}} onPointerUp={()=>setOffset(0)} onBlur={()=>setOffset(0)}/>
        {clip&&<section className="edit"><h3>Clip boundaries</h3><form key={`${clip.id}-${clip.start_s}-${clip.end_s}`} onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget);const start=+String(data.get('start')),end=+String(data.get('end'));if(!(start>=0&&start<end&&end<=duration)){setError('Choose a start and end within the source.');return}change(clip,{start_s:start,end_s:end,category:String(data.get('category'))})}}>
          <Field label="Start (seconds)"><input name="start" type="number" min={0} step={.001} defaultValue={clip.start_s.toFixed(3)}/></Field><Field label="End (seconds)"><input name="end" type="number" min={0} step={.001} defaultValue={clip.end_s.toFixed(3)}/></Field>
          <Field label="Category"><select name="category" defaultValue={clip.category}>{channels.slice(1,5).map(([id,label])=><option key={id} value={id}>{label}</option>)}{!channels.slice(1,5).some(c=>c[0]===clip.category)&&<option value={clip.category}>{clip.category}</option>}</select></Field><button disabled={!!busy}>Save edit</button>
        </form><div className="actions"><button onClick={()=>play(clip)}>Preview edit</button><button disabled={!original.has(clip.id)} onClick={()=>play(original.get(clip.id))}>Original</button><button disabled={!refined.has(clip.id)} onClick={()=>play(refined.get(clip.id))}>Refined</button><button disabled={!!busy} onClick={async()=>{const result=await work('Generating thumbnail',()=>call<{path:string}>('thumbnail',{project:project.path,time:clip.start_s}));if(result)setThumbs(prev=>({...prev,[clip.id]:result.path}))}}>Thumbnail</button></div></section>}
      </section>
      <aside className="results"><div className="section-title"><h2>Highlights</h2><span>{selected.length}</span></div><div className="tabs">{['Selected','Ranked'].map(t=><button aria-pressed={lane===t} key={t} onClick={()=>setLane(t)}>{t}</button>)}</div>
        {lane==='Ranked'&&<small>Ordered by relative relevance</small>}{list.length?list.slice(0,lane==='Ranked'?rankLimit:list.length).map(renderClip):<p>{project.discovery?'No clips in this view.':'Analyze the source to find highlights.'}</p>}
        {lane==='Ranked'&&list.length>rankLimit&&<button className="wide" onClick={()=>setRankLimit(rankLimit+30)}>Show more</button>}
      </aside>
    </main>}
    {page==='Export'&&project&&<main className="settings"><h1>Export</h1><p>{selected.length} clips selected. Outputs are published after validation.</p><div className="settings-grid"><section><h2>Output</h2>
      <Field label="Output folder"><button onClick={async()=>{const path=await open({directory:true});if(typeof path==='string')setDestination(path)}}>{destination||settings.exports||'Choose folder'}</button></Field>
      <Field label="File layout"><select value={montage?'montage':'separate'} onChange={e=>setMontage(e.target.value==='montage')}><option value="separate">Separate clips</option><option value="montage">Ordered montage</option></select></Field>
      {montage&&ordered.length>1&&<ol>{ordered.map((c,i)=><li key={c.id}>{stamp(c.start_s)} <button disabled={i===0||!!busy} onClick={()=>{const sorted=ordered.map(item=>item.id);[sorted[i-1],sorted[i]]=[sorted[i],sorted[i-1]];setOrder(sorted)}}>Move up</button></li>)}</ol>}
      <Field label="Export mode"><select value={mode} onChange={e=>setMode(e.target.value)}><option value="precise">Precise re-encode</option><option value="quick">Quick stream copy</option></select></Field><small>{mode==='quick'?'Copies compressed streams. Boundaries can move to keyframes.':'Trims at source timestamps and encodes new streams.'}</small>
      <div className="two"><Field label="Container"><select value={container} onChange={e=>setContainer(e.target.value)}>{['.mp4','.mkv','.mov','.webm','.avi','.ts'].map(x=><option key={x}>{x}</option>)}</select></Field>
      <Field label="Audio track"><select value={audio} onChange={e=>setAudio(e.target.value)}><option value="default">Default</option><option value="none">None</option><option value="all">All tracks</option>{project.probe.streams.filter(s=>s.codec_type==='audio').map(s=><option key={s.index} value={s.index}>{s.tags?.language||s.codec_name} · {s.index}</option>)}</select></Field></div>
      <fieldset disabled={mode==='quick'}><legend>Encoding</legend><div className="two"><Field label="Encoder"><select value={provider} onChange={e=>setProvider(e.target.value)}>{['cpu','amf','nvenc','qsv'].map(p=><option key={p} value={p}>{p.toUpperCase()}{p!=='cpu'?' · '+(encoders.find(e=>e.provider===p&&e.codec===codec)?.state||'untested'):''}</option>)}</select></Field><Field label="Codec"><select value={codec} onChange={e=>setCodec(e.target.value)}>{['h264','hevc','av1'].map(c=><option key={c}>{c}</option>)}</select></Field></div>
      <div className="two"><Field label="Quality"><input type="number" min={1} max={51} value={quality} onChange={e=>setQuality(+e.target.value)}/></Field><Field label="Resolution edge"><select value={edge} onChange={e=>setEdge(+e.target.value)}>{[0,720,1080,1440,2160,3840].map(n=><option key={n} value={n}>{n||'Original'}</option>)}</select></Field></div></fieldset>
      <label className="check"><input type="checkbox" checked={fallback} onChange={e=>setFallback(e.target.checked)}/> {mode==='quick'?'Allow precise fallback':'Allow CPU fallback'}</label>
      <button className="primary" disabled={!!busy||!selected.length||project.missing} onClick={()=>void submitExport()}>Export selected clips</button></section>
      <section><h2>Export queue</h2>{!jobs.length&&<p>No exports for this project.</p>}{jobs.map(j=><div className="job" key={j.id}><strong>{j.state}</strong> <small>{j.id.slice(0,8)}</small>{j.error&&<p>{j.error}</p>}{j.items?.map(item=><p key={item.output}>{leaf(item.output)} · {item.state}</p>)}<div className="actions"><button disabled={!!busy} onClick={async()=>{const result=await work('Loading export',()=>call<Job>('export_status',{project:project.path,job:j.id}));if(result)setJobs(old=>old.map(x=>x.id===j.id?result:x))}}>Details</button>{j.state==='complete'?<button disabled={!!busy} onClick={()=>void work('Opening output folder',()=>call('open_folder',{project:project.path,job:j.id}))}>Open folder</button>:<button disabled={!!busy} onClick={async()=>{const result=await work('Resuming export',()=>call<Job>('export_resume',{project:project.path,job:j.id}));if(result)setJobs(old=>old.map(x=>x.id===j.id?result:x))}}>Resume</button>}</div></div>)}</section>
    </div></main>}
    {page==='Settings'&&<main className="settings"><h1>Settings</h1><div className="settings-grid"><section><h2>General</h2><Field label="Appearance"><select value={settings.theme||'system'} onChange={e=>setSettings({...settings,theme:e.target.value})}><option value="system">System</option><option value="dark">Dark</option><option value="light">Light</option></select></Field>
      <Field label="Startup"><select value={settings.startup||'home'} onChange={e=>setSettings({...settings,startup:e.target.value})}><option value="home">Projects</option><option value="recent">Last project</option></select></Field><Field label="Language"><select value={settings.language||'en'} onChange={e=>setSettings({...settings,language:e.target.value})}><option value="en">English</option></select></Field>
      <h2>Runtime and performance</h2>{[['python','Python 3.12'],['ffmpeg','FFmpeg'],['ffprobe','FFprobe']].map(([key,label])=><Field key={key} label={label}><span className="path-field"><input value={settings[key]||''} placeholder="Detect automatically" onChange={e=>setSettings({...settings,[key]:e.target.value})}/><button onClick={async()=>{const path=await open({filters:[{name:'Executable',extensions:['exe']}]});if(typeof path==='string')setSettings({...settings,[key]:path})}}>Browse</button></span></Field>)}
      <Field label="Default analysis backend"><select value={settings.backend||'auto'} onChange={e=>setSettings({...settings,backend:e.target.value})}><option value="auto">Automatic</option><option value="cpu">CPU</option><option value="hip">AMD HIP</option></select></Field><p>Fast CLIP and optional Qwen review use locally installed model weights.</p>
      <div className="actions"><button className="primary" disabled={!!busy} onClick={async()=>{const result=await work('Saving settings',()=>call('save_settings',{settings}));if(result)setNotice('Settings saved.')}}>Save settings</button><button disabled={!!busy} onClick={async()=>{const result=await work('Checking runtime',()=>call<object>('diagnostics'));if(result)setDiagnostic(result)}}>Check runtime</button><button disabled={!!busy} onClick={async()=>{const result=await work('Testing encoders',()=>call<{encoders:Encoder[]}>('capabilities'));if(result){setEncoders(result.encoders);setDiagnostic(result.encoders.map(({provider,codec,state})=>({provider,codec,state})))}}}>Test encoders</button></div></section>
      <section><h2>Storage</h2>{[['project_home','Projects'],['model_cache','AI model cache'],['runtime_cache','Runtime downloads'],['temporary','Temporary files'],['thumbnails','Thumbnails'],['proxies','Preview proxies'],['exports','Export destinations']].map(([key,label])=><Field key={key} label={label}><span className="path-field"><input value={settings[key]||''} placeholder="Use worker default" onChange={e=>setSettings({...settings,[key]:e.target.value})}/><button onClick={async()=>{const path=await open({directory:true});if(typeof path==='string')setSettings({...settings,[key]:path})}}>Browse</button></span></Field>)}
      <div className="actions"><button disabled={!!busy} onClick={async()=>{const result=await work('Reading storage',()=>call<object>('storage',{project:project?.path}));if(result)setDiagnostic(result)}}>Show disk usage</button><button disabled={!!busy||!project} onClick={async()=>{const result=await work('Cleaning project staging',()=>call<object>('clean',{project:project?.path}));if(result)setDiagnostic(result)}}>Clean project staging</button></div>
      <h2>About</h2><p>VectoClip 0.3.0 · Internal development build</p><p>Made with ❤️ by SimpleCraft</p><p>Third-party notices are in the repository license audit.</p></section></div>{diagnostic&&<pre>{JSON.stringify(diagnostic,null,2)}</pre>}</main>}
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
