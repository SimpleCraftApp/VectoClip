import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { Cut } from './editor'

const ROW = 65
export function CandidateList({clips, render}: {clips: Cut[]; render: (clip:Cut)=>ReactNode}) {
  const view = useRef<HTMLDivElement>(null)
  const [scroll, setScroll] = useState(0)
  const [height, setHeight] = useState(390)
  useLayoutEffect(() => {
    if (!view.current) return
    const element = view.current
    const resize = new ResizeObserver(() => setHeight(element.clientHeight))
    resize.observe(element)
    return () => resize.disconnect()
  }, [])
  const first = Math.max(0, Math.min(clips.length - Math.ceil(height / ROW), Math.floor(scroll / ROW) - 3))
  return <div ref={view} className="candidate-scroll" onScroll={event=>setScroll(event.currentTarget.scrollTop)}>
    <div style={{height: clips.length * ROW, position:'relative'}}>
      {clips.slice(first, first + Math.ceil(height / ROW) + 7).map((clip,index)=><div className="candidate-slot"
        key={clip.id} style={{top:(first+index)*ROW,height:ROW}}>{render(clip)}</div>)}
    </div>
  </div>
}
