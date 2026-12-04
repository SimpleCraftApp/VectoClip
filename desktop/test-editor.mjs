import assert from 'node:assert/strict'
import { test } from 'node:test'
import { arrange, blank, duplicate, historyOf, mediaToSource, merge, move, record,
  redo, sourceToMedia, split, ticks, undo, validRange } from './src/editor.ts'

const first = {id:'one',start_s:2,end_s:6,category:'aura',selected:true}
const second = {id:'two',start_s:5,end_s:7,category:'aura',selected:true}
test('undo and redo preserve edited intervals, marks and montage order', ()=>{
  const initial=historyOf(blank())
  const state={edits:[first],order:['one'],inPoint:1,outPoint:8}
  const edit=record(initial,state)
  assert.deepEqual(undo(edit).present,initial.present)
  assert.deepEqual(redo(undo(edit)).present,state)
  assert.equal(record(undo(edit),state).future.length,0)
})
test('split and union retain microsecond timing and the original proposal', ()=>{
  const segments=split(first,4.000007,'new')
  assert.equal(segments[0].end_s,4.000007)
  assert.equal(segments[1].origin_id,'one')
  assert.equal(first.end_s,6)
  assert.equal(split(first,6,'new'),null)
  assert.equal(merge([first,second],'other').end_s,7)
  assert.equal(merge([first,{...second,start_s:6}],'other'),null)
  assert.equal(validRange(4.000007,4.000008,5),true)
})
test('montage ordering skips stale and duplicate IDs', ()=>{
  assert.deepEqual(arrange([first,second],['two','two','missing']).map(c=>c.id),['two','one'])
  assert.deepEqual(move(['one','two','three'],'one','three'),['two','three','one'])
  assert.deepEqual(move(['one','two','three'],'three','one'),['three','one','two'])
  assert.equal(duplicate(first,{...first,id:'copy'}),true)
  assert.equal(duplicate(first,second),false)
})
test('time ruler renders the viewport, and proxy maps round trip', ()=>{
  const labels=ticks(13000,14400,600/1400)
  assert(labels.length>1&&labels.length<20)
  assert(labels.every(t=>t>=13000&&t<=14400))
  const mapping={proxy_first_s:.02,source_first_s:3602.17,scale:1}
  assert.equal(mediaToSource(sourceToMedia(3617.25,5,mapping),5,mapping),3617.25)
  assert.equal(sourceToMedia(5,1.25),6.25)
})
