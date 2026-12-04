import { memo, useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { stamp, ticks, validRange, type Cut } from './editor'

export type PreviewWindow = {
  start: number; end: number; times: number[]; waveform: boolean
}
export type PreviewData = {
  frames: {requested_s: number; actual_s: number; path: string}[]
  envelope?: { start_s: number; end_s: number; peaks: number[] }
  error?: string
}
type Props = {
  source: string; duration: number; position: number; clips: Cut[]; active?: Cut
  selected: ReadonlySet<string>
  inPoint: number | null; outPoint: number | null; busy: boolean; seek: (time:number, final?:boolean)=>void
  select: (clip:Cut)=>void; trim: (clip:Cut, start:number, end:number)=>void
  refresh: (request:PreviewWindow)=>Promise<PreviewData | undefined>; asset: (path:string)=>string | undefined
}

export const Timeline = memo(function Timeline(p: Props) {
  const rail = useRef<HTMLDivElement>(null)
  const dragged = useRef<'playhead'|'start'|'end'|null>(null)
  const request = useRef(p.refresh)
  request.current = p.refresh
  const cache = useRef(new Map<number, string>())
  const [width,setWidth] = useState(580)
  const [scroll,setScroll] = useState(0)
  const [zoom,setZoom] = useState(0)
  const [film,setFilm] = useState(true)
  const [wave,setWave] = useState(false)
  const [ranked,setRanked] = useState(false)
  const [previews,setPreviews] = useState<PreviewData>({frames:[]})
  const [draft,setDraft] = useState<{start:number;end:number}>()
  const total = Math.max(.01,p.duration)
  const content = Math.min(1_000_000,Math.max(width,width*2**zoom))
  const scale = content/total
  const visibleStart = scroll/scale
  const visibleEnd = Math.min(total,(scroll+width)/scale)
  const thumbStep = Math.max(.04,100/scale)
  const firstThumb = Math.floor(visibleStart/thumbStep)
  const lastThumb = Math.min(firstThumb+8,Math.floor((visibleEnd-.001)/thumbStep))
  const slots = Array.from({length:Math.max(0,lastThumb-firstThumb+1)},(_,i)=>
    Math.round((firstThumb+i)*thumbStep*1000)/1000)
  const signature = slots.join(',')
  useLayoutEffect(()=>{
    if(!rail.current)return
    const element=rail.current
    const observer=new ResizeObserver(()=>setWidth(element.clientWidth))
    observer.observe(element)
    return ()=>observer.disconnect()
  },[])
  useEffect(()=>{cache.current.clear();setPreviews({frames:[]})},[p.source])
  useEffect(()=>{
    if(p.busy || !p.duration || (!film&&!wave)) return
    let stale=false
    let timer:number
    async function refresh(attempt=0) {
      if(stale)return
      const missing=film?signature.split(',').filter(Boolean).map(Number).filter(t=>!cache.current.has(t)):[]
      if(!missing.length&&!wave)return
      const loaded=await request.current({start:visibleStart,end:visibleEnd,times:missing,waveform:wave})
      if(stale)return
      if(!loaded){
        if(attempt<3)timer=window.setTimeout(()=>void refresh(attempt+1),300)
        return
      }
      for(const frame of loaded.frames)cache.current.set(frame.requested_s,frame.path)
      while(cache.current.size>160)cache.current.delete(cache.current.keys().next().value!)
      setPreviews(loaded)
    }
    timer=window.setTimeout(()=>void refresh(),240)
    return ()=>{stale=true;clearTimeout(timer)}
  },[p.source,p.busy,p.duration,signature,film,wave,visibleStart,visibleEnd])
  useEffect(()=>{
    if(!rail.current||dragged.current||p.position<0||p.position>total)return
    const x=p.position*scale
    if(x<rail.current.scrollLeft || x>rail.current.scrollLeft+width-8)
      rail.current.scrollLeft=Math.max(0,x-width*.35)
  },[p.position,scale,total,width])
  function resize(next:number) {
    if(!rail.current)return
    const element=rail.current
    const anchor=p.position*scale-scroll
    const within=anchor>=0&&anchor<width
    const center=within?p.position:(visibleStart+visibleEnd)/2
    setZoom(next)
    requestAnimationFrame(()=>{element.scrollLeft=next===0?0:center*Math.min(1_000_000,width*2**next)/total-(within?anchor:width/2)})
  }
  function coordinate(e:PointerEvent<HTMLElement>) {
    const parent=rail.current
    return parent?Math.min(total,Math.max(0,(e.clientX-parent.getBoundingClientRect().left+parent.scrollLeft)/scale)):0
  }
  function handle(e:PointerEvent<HTMLElement>,part:'playhead'|'start'|'end') {
    if(e.button!==0)return
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    dragged.current=part
    if(part==='playhead')p.seek(coordinate(e))
  }
  function drag(e:PointerEvent<HTMLElement>, finish=false) {
    if(!dragged.current)return
    e.stopPropagation()
    const point=coordinate(e)
    if(dragged.current==='playhead')p.seek(point,finish)
    else if(p.active){
      const start=dragged.current==='start'?Math.min(point,p.active.end_s-.001):p.active.start_s
      const end=dragged.current==='end'?Math.max(point,p.active.start_s+.001):p.active.end_s
      if(finish) {if(validRange(start,end,total))p.trim(p.active,start,end);setDraft(undefined)}
      else setDraft({start,end})
    }
    if(finish)dragged.current=null
  }
  const visible=p.clips.filter(c=>c.start_s<visibleEnd+.1&&c.end_s>=visibleStart-.1
    &&(ranked||p.selected.has(c.id)||c.id===p.active?.id))
  const envelope=previews.envelope
  return <section className="source-timeline" aria-label="Source timeline">
    <div className="timeline-tools">
      <strong>Source timeline</strong><button onClick={()=>resize(0)}>Fit</button>
      <label>Zoom <input type="range" aria-label="Timeline zoom" min={0} max={14} value={zoom} onChange={e=>resize(+e.target.value)}/></label>
      <label><input type="checkbox" checked={film} onChange={e=>setFilm(e.target.checked)}/> Filmstrip</label>
      <label title="Uses cached audio summaries from an audio-enabled analysis"><input type="checkbox" checked={wave} onChange={e=>setWave(e.target.checked)}/> Waveform</label>
      <label title="Also show suggestions that are outside the selected sequence"><input type="checkbox" checked={ranked} onChange={e=>setRanked(e.target.checked)}/> Ranked intervals</label>
    </div>
    <div ref={rail} className="timeline-scroll" onScroll={e=>setScroll(e.currentTarget.scrollLeft)}>
      <div className="timeline-body" style={{width:content}} onPointerDown={e=>handle(e,'playhead')}
        onPointerMove={e=>drag(e)} onPointerUp={e=>drag(e,true)} onPointerCancel={()=>{dragged.current=null;setDraft(undefined)}}>
        <div className="time-ruler">{ticks(visibleStart,visibleEnd,scale).map(t=><span key={t}
          style={{left:t*scale}}>{stamp(t)}</span>)}</div>
        {film&&<div className="timeline-film">{slots.map(t=><div key={t} style={{left:t*scale,width:Math.min(100,Math.max(0,(total-t)*scale))}}>
          {cache.current.has(t)?<img src={p.asset(cache.current.get(t)!)} alt="" draggable={false}/>:<span>{stamp(t)}</span>}
        </div>)}</div>}
        {wave&&<div className="timeline-wave">{envelope?.peaks.length?<svg aria-label="Audio envelope" preserveAspectRatio="none"
            viewBox={`0 0 ${envelope.peaks.length} 24`} style={{left:envelope.start_s*scale,width:(envelope.end_s-envelope.start_s)*scale}}>
          {envelope.peaks.map((peak,i)=><line key={i} x1={i+.5} x2={i+.5} y1={12-peak*11} y2={12+peak*11}/>)}
        </svg>:<small style={{left:scroll+8}}>No cached audio in this range</small>}</div>}
        <div className="timeline-clips">{visible.map(c=>{
          const extent=Math.max(5,(c.end_s-c.start_s)*scale)
          const name=c.name||c.category
          return <button key={c.id} title={`${name} · ${stamp(c.start_s)} – ${stamp(c.end_s)}`}
            aria-label={`Seek to ${name} at ${stamp(c.start_s)}`} className={c.id===p.active?.id?'current':''}
            style={{left:c.start_s*scale,width:extent}} onPointerDown={e=>e.stopPropagation()}
            onClick={()=>p.select(c)}>{extent>=72?name:''}</button>
        })}</div>
        {[p.inPoint,p.outPoint].map((mark,i)=>mark!==null&&<span key={i} className="timeline-mark" style={{left:mark*scale}}>{i===0?'IN':'OUT'}</span>)}
        {p.active&&!p.busy&&(['start','end'] as const).map(part=>{
          const t=draft?.[part]??(part==='start'?p.active!.start_s:p.active!.end_s)
          if(t<visibleStart-.1||t>visibleEnd+.1)return null
          return <button key={part} className={`trim-handle ${part}`} aria-label={`Trim ${part}`} title={`Trim ${part}`}
            style={{left:t*scale}} onPointerDown={e=>handle(e,part)}
            onKeyDown={e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
              e.preventDefault();const c=p.active!;const delta=e.key==='ArrowLeft'?-.1:.1
              const start=part==='start'?Math.max(0,c.start_s+delta):c.start_s
              const end=part==='end'?Math.min(p.duration,c.end_s+delta):c.end_s
              if(validRange(start,end,p.duration))p.trim(c,start,end)
            }}}/>
        })}
        <div className="playhead" aria-hidden="true" style={{left:Math.min(content-1,p.position*scale)}}/>
      </div>
    </div>
    <input className="timeline-seek" aria-label="Seek source timeline" type="range" min={0} max={total} step={.001}
      value={Math.min(total,p.position)} onChange={e=>p.seek(+e.target.value)} onPointerUp={e=>p.seek(+e.currentTarget.value,true)}
      onKeyUp={e=>p.seek(+e.currentTarget.value,true)}/>
    {previews.error&&(film||wave)&&<p className="timeline-status" role="status">{previews.error}</p>}
  </section>
})
