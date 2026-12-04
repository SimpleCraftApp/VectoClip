import type { ReactNode } from 'react'

const paths: Record<string, ReactNode> = {
  play: <path d="M6 3.5 14 8l-8 4.5Z"/>,
  pause: <path d="M6 4v8m4-8v8"/>,
  previous: <path d="M5 4v8m7-8L6 8l6 4Z"/>,
  next: <path d="M11 4v8M4 4l6 4-6 4Z"/>,
  back: <path d="M10 4 6 8l4 4m3-8v8"/>,
  forward: <path d="m6 4 4 4-4 4M3 4v8"/>,
  volume: <path d="M3 6h3l3-3v10l-3-3H3Zm8-.5a3 3 0 0 1 0 5m2-7a6 6 0 0 1 0 9"/>,
  muted: <path d="M2 6h3l3-3v10l-3-3H2Zm9 0 4 4m0-4-4 4"/>,
  fullscreen: <path d="M3 6V3h3m4 0h3v3m0 4v3h-3m-4 0H3v-3"/>,
  up: <path d="M8 13V3M4 7l4-4 4 4"/>,
  down: <path d="M8 3v10m-4-4 4 4 4-4"/>,
  remove: <path d="m4 4 8 8m0-8-8 8"/>,
  grip: <path d="M6 4h.01M10 4h.01M6 8h.01M10 8h.01M6 12h.01M10 12h.01" strokeWidth="2.4"/>,
}

export function Icon({name}: {name: keyof typeof paths}) {
  return <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor"
    strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>
}
