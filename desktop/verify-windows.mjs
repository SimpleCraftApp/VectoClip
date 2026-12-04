// Exercise the installed engine in the actual Tauri WebView2, using an isolated app profile.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdir, readdir, readFile, stat, writeFile } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { setTimeout as wait } from 'node:timers/promises'
import { performance } from 'node:perf_hooks'

const [fixture, ffmpeg, ffprobe, python, workspace = 'runs/stage3-ui'] = process.argv.slice(2)
if (!python) throw new Error('Pass a fixture, FFmpeg, FFprobe and Python 3.12 executable.')
const directory = resolve(workspace, Date.now().toString())
await mkdir(directory, {recursive:true})
const settings = {python:resolve(python),ffmpeg:resolve(ffmpeg),ffprobe:resolve(ffprobe),theme:'dark',
  exports:join(directory,'exports'),temporary:join(directory,'temp'),proxies:join(directory,'proxies'),
  thumbnails:join(directory,'thumbs')}
await writeFile(join(directory,'settings.json'), JSON.stringify(settings))
const project = join(directory, 'Demo.vclip.json')
const port = 18800 + process.pid % 9000
const binary = resolve('desktop/src-tauri/target/debug/vectoclip.exe')
const editing = !!process.env.VECTOCLIP_VERIFY_EDITOR
const design = !!process.env.VECTOCLIP_VERIFY_DESIGN
const started = performance.now()
const app = spawn(binary, [], {env:{...process.env,VECTOCLIP_DESKTOP_DATA:directory,
  WEBVIEW2_USER_DATA_FOLDER:join(directory,'webview'),WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS:`--remote-debugging-port=${port} --autoplay-policy=no-user-gesture-required`},windowsHide:true})
const sampler = editing ? spawn(resolve(python),[resolve('desktop/measure-windows.py'),String(app.pid),directory],
  {windowsHide:true,stdio:'ignore'}) : undefined
const phase=name=>writeFile(join(directory,'phase.txt'),name)
let socket
try {
  for (let i=0;i<160 && !socket;i++){
    try {
      const pages=await fetch(`http://127.0.0.1:${port}/json/list`).then(r=>r.json())
      const page=pages.find(p=>p.type==='page'&&p.webSocketDebuggerUrl)
      if(page){socket=new WebSocket(page.webSocketDebuggerUrl);break}
    } catch {}
    await wait(150)
  }
  assert(socket, 'No WebView2 debugger was available')
  await new Promise((ok, fail)=>{socket.onopen=ok;socket.onerror=fail})
  let id=0
  const pending=new Map()
  socket.onmessage=({data})=>{const result=JSON.parse(data);if(pending.has(result.id)){pending.get(result.id)(result);pending.delete(result.id)}}
  const command=(method,params={})=>new Promise((ok,fail)=>{
    const current=++id
    pending.set(current,result=>result.error?fail(new Error(JSON.stringify(result.error))):ok(result.result))
    socket.send(JSON.stringify({id:current,method,params}))
  })
  async function js(expression) {
    const r=await command('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true})
    if(r.exceptionDetails)throw new Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
    return r.result.value
  }
  async function until(expression) {
    for (let i=0;i<400;i++){if(await js(`Boolean(${expression})`))return;await wait(150)}
    throw new Error(`Timed out: ${expression}\n${await js('document.body.innerText')}`)
  }
  const click=(text)=>js(`[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===${JSON.stringify(text)})?.click()`)
  async function worker(operation,data={}) {
    for(let i=0;i<20;i++){
      try {return await js(`window.__TAURI_INTERNALS__.invoke('worker',{request:${JSON.stringify({operation,...data})}})`)}
      catch(error){if(!String(error).includes('already running'))throw error;await wait(150)}
    }
    throw new Error('Desktop worker remained busy')
  }
  const screenshot=async(name)=>writeFile(join(directory,name),Buffer.from((await command('Page.captureScreenshot',{format:'png'})).data,'base64'))
  const theme=async(value)=>{
    await js(`document.documentElement.dataset.theme=${JSON.stringify(value)}`)
    await wait(180)
  }
  await until("document.querySelector('h1')?.textContent==='Projects' && !document.querySelector('progress')")
  const startupMs=performance.now()-started
  if(design)await screenshot('projects-empty-dark.png')
  if(editing){await phase('idle');await wait(650);await phase('import')}
  const created=await worker('new',{project,source:resolve(fixture)})
  assert.equal(created.schema_version,1)
  await click('Settings')
  if(design){
    await click('Appearance')
    await screenshot('settings-dark.png')
    await js("(()=>{const s=document.querySelector('select:has(option[value=system])');s.value='light';s.dispatchEvent(new Event('change',{bubbles:true}))})()")
    await wait(180)
    await screenshot('settings-light.png')
    await js("(()=>{const s=document.querySelector('select:has(option[value=system])');s.value='dark';s.dispatchEvent(new Event('change',{bubbles:true}))})()")
  }
  await click('Home')
  await until("document.querySelector('.recent')")
  if(design){
    await screenshot('projects-dark.png')
    await theme('light')
    await screenshot('projects-light.png')
    await theme('dark')
  }
  await js("document.querySelector('.recent').click()")
  await until("document.querySelector('.workspace') && !document.querySelector('progress')")
  await until("document.querySelector('video')?.readyState>=1 || document.body.innerText.includes('This source cannot play')")
  const usedProxy=await js("document.body.innerText.includes('This source cannot play')")
  if(usedProxy){await click('Prepare playback proxy');await until("document.querySelector('video')?.readyState>=1")}
  if(editing){await wait(500);await phase('playback')}
  const nativePlayback=await js("(async()=>{const v=document.querySelector('video'); await v.play(); await new Promise(r=>setTimeout(r,650)); v.pause(); return v.currentTime})()")
  assert(nativePlayback>0)
  const select = (label,value) => js(`(()=>{const element=[...document.querySelectorAll('label')].find(l=>l.firstElementChild?.textContent===${JSON.stringify(label)})?.querySelector('select');if(element){element.value=${JSON.stringify(value)};element.dispatchEvent(new Event('change',{bubbles:true}))}})()`)
  if(process.env.VECTOCLIP_VERIFY_BACKEND) await select('Analysis backend',process.env.VECTOCLIP_VERIFY_BACKEND)
  if(editing){
    await js("document.querySelector('.discovery details').open=true")
    await js("[...document.querySelectorAll('label')].find(e=>e.textContent.includes('Experimental audio cues')).querySelector('input').click()")
    await js("document.querySelector('.discovery details').open=false")
    await phase('analysis')
  }
  if(design){
    await screenshot('discovery-dark.png')
    await theme('light')
    await screenshot('discovery-light.png')
    await theme('dark')
  }
  await click('Analyze source')
  if(design){
    await until("document.querySelector('progress')")
    await screenshot('analysis-dark.png')
    await theme('light')
    await screenshot('analysis-light.png')
    await theme('dark')
  }
  await until("document.body.innerText.includes('ranked candidates') && !document.querySelector('progress')")
  const analyzed=await worker('open',{project})
  const visual=JSON.parse(await readFile(join(dirname(project),'Demo.vclip.data','visual.json'),'utf8'))
  if(design && analyzed.discovery.ranked.length){
    await click('Ranked')
    await until("document.querySelector('.clip-pick')")
    await js("document.querySelector('.clip-pick').click()")
    await until("document.querySelector('.timeline-film img')?.complete")
    await screenshot('ranked-dark.png')
    const markers=await js("document.querySelector('.timeline-clips').childElementCount")
    const rankedIntervals=()=>js("[...document.querySelectorAll('.timeline-tools label')].find(e=>e.textContent.trim()==='Ranked intervals').querySelector('input').click()")
    await rankedIntervals()
    assert(await js("document.querySelector('.timeline-clips').childElementCount")>markers)
    await rankedIntervals()
    await js("document.querySelector('.discovery textarea').focus()")
    await command('Input.insertText',{text:'An animal pauses before attempting to cross a fence'})
    await until("document.querySelector('.discovery select').value==='custom'")
    await click('Search cached analysis')
    await until("document.body.innerText.includes('ranked candidates') && !document.querySelector('progress')")
    assert.equal((await worker('open',{project})).analysis_id,analyzed.analysis_id)
    await screenshot('cached-search-dark.png')
    await select('Highlight category','auto')
    await click('Search cached analysis')
    await until("document.body.innerText.includes('ranked candidates') && !document.querySelector('progress')")
  }
  await click('Add manual clip')
  await until("document.querySelector('input[name=start]') && !document.querySelector('progress')")
  if(design){
    await js("document.querySelector('input[name=end]').value='0'")
    await click('Save edit')
    await until("document.querySelector('[role=alert]')")
    await screenshot('trim-error-dark.png')
  }
  await js("document.querySelector('input[name=start]').value='0.500';document.querySelector('input[name=end]').value='2.500'")
  await click('Save edit')
  await until("!document.querySelector('progress')")
  assert((await worker('open',{project})).edits.some(c=>c.start_s===.5 && c.end_s===2.5))
  await js("document.querySelector('.clip-actions').open=true")
  await click('Thumbnail')
  await until("!document.querySelector('progress')")
  let scrub
  if(editing){
    await phase('scrubbing')
    await js("document.querySelector('.source-timeline').scrollIntoView({block:'center'})")
    await js("window.scrubCheck={active:true, frames:[]};requestAnimationFrame(function track(t){if(window.scrubCheck.active){window.scrubCheck.frames.push(t);requestAnimationFrame(track)}});true")
    const box=await js("(()=>{const r=document.querySelector('.timeline-scroll').getBoundingClientRect();return {x:r.x,y:r.y,w:r.width}})()")
    const x=box.x+box.w*.1,y=box.y+10
    await command('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',buttons:1,clickCount:1})
    for(let i=1;i<=20;i++){
      await command('Input.dispatchMouseEvent',{type:'mouseMoved',x:x+i*box.w*.023,y,button:'left',buttons:1})
      await wait(18)
    }
    await command('Input.dispatchMouseEvent',{type:'mouseReleased',x:x+20*box.w*.023,y,button:'left',buttons:0,clickCount:1})
    assert(await js("document.querySelector('.playhead').offsetLeft")>40)
    const frames=await js("window.scrubCheck.active=false;window.scrubCheck.frames")
    const gaps=frames.slice(1).map((time,index)=>time-frames[index]).sort((a,b)=>a-b)
    scrub={frames:frames.length,p95FrameGapMs:gaps[Math.floor(gaps.length*.95)]??null}
    await wait(240)
    await click('Set In');await until("!document.querySelector('progress')")
    await click('Clear marks');await until("!document.querySelector('progress')")
    await click('Duplicate');await until("!document.querySelector('progress')")
    const before=await worker('open',{project})
    assert.equal(before.editor.edits.length,2)
    await click('Undo');await until("!document.querySelector('progress')")
    assert.equal((await worker('open',{project})).editor.edits.length,1)
    await click('Redo');await until("!document.querySelector('progress')")
    assert.equal((await worker('open',{project})).editor.edits.length,2)
    await click('Useful');await until("!document.querySelector('progress')")
    const feedback=await worker('feedback',{project,output:join(directory,'editorial-feedback.json')})
    assert.equal(feedback.count,2)
    assert((await worker('frame_step',{project,position:.51,backward:false})).position>.51)
    await click('Montage');await click('Chronological order');await until("!document.querySelector('progress')")
    const sequence=(await worker('open',{project})).editor.order
    await js("document.querySelector('.sequence').closest('.inspector-panel').scrollTo(0,0)")
    const handles=await js("[...document.querySelectorAll('.drag-clip')].slice(0,2).map(el=>{const r=el.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})")
    if(handles.length>1){
      const [sx,sy]=handles[1],[tx,ty]=handles[0]
      assert(await js(`document.elementFromPoint(${sx},${sy})?.closest('.drag-clip')!==null`),'The second montage grip must be visible')
      await command('Input.dispatchMouseEvent',{type:'mousePressed',x:sx,y:sy,button:'left',buttons:1,clickCount:1})
      await command('Input.dispatchMouseEvent',{type:'mouseMoved',x:tx,y:ty,button:'left',buttons:1})
      await command('Input.dispatchMouseEvent',{type:'mouseReleased',x:tx,y:ty,button:'left',buttons:0,clickCount:1})
      await until("!document.querySelector('progress')")
      assert.notDeepEqual((await worker('open',{project})).editor.order,sequence)
    }
    await screenshot('sequence-dark.png')
    if(design){
      await theme('light')
      await screenshot('sequence-light.png')
      await theme('dark')
    }
    await click('Clip')
    await js("document.querySelector('.source-timeline').scrollIntoView({block:'center'})")
    await until("document.querySelector('.timeline-film img')?.complete")
    const hasAudio=visual.audio?.state==='available'
    if(hasAudio){
      await js("[...document.querySelectorAll('label')].find(e=>e.textContent.trim()==='Waveform').querySelector('input').click()")
      await until("document.querySelector('.timeline-wave svg')")
    }
  }
  await screenshot('workspace-dark.png')
  let layout
  if(design){
    await js("document.querySelector('.clip-actions').open=false; document.querySelector('.workspace').scrollTo(0,0); document.querySelector('.inspector-panel:not([hidden])').scrollTo(0,0)")
    await screenshot('timeline-dark.png')
    await theme('light')
    await screenshot('workspace-light.png')
    await theme('dark')
    const dimensions=[[1280,720,1],[1920,1080,1],[2560,1440,1],[1280,720,1.25],[1280,720,1.5],[1920,1080,1.5]]
    layout=[]
    for(const [width,height,scale] of dimensions){
      await command('Emulation.setDeviceMetricsOverride',{width:Math.floor(width/scale),height:Math.floor(height/scale),deviceScaleFactor:scale,mobile:false})
      await wait(100)
      const measured=await js(`(()=>{
        const app=document.querySelector('.app'), work=document.querySelector('.workspace'), viewer=document.querySelector('.viewer')
        const inspector=document.querySelector('.results'), discovery=document.querySelector('.discovery')
        return {width:innerWidth,height:innerHeight,scale:devicePixelRatio,
          shellOverflow:app.scrollWidth-app.clientWidth,workspaceOverflow:work.scrollWidth-work.clientWidth,
          inspectorOverflow:inspector.scrollWidth-inspector.clientWidth,discoveryOverflow:discovery.scrollWidth-discovery.clientWidth,
          viewer:viewer.clientWidth,timeline:document.querySelector('.timeline-scroll').clientWidth}
      })()`)
      assert(measured.shellOverflow<2&&measured.workspaceOverflow<2,JSON.stringify(measured))
      assert(measured.inspectorOverflow<2&&measured.discoveryOverflow<2,JSON.stringify(measured))
      assert(measured.viewer>225&&measured.timeline>500,JSON.stringify(measured))
      layout.push(measured)
    }
    await command('Emulation.clearDeviceMetricsOverride')
    await wait(160)
    const paneWidth=()=>js("document.querySelector('.discovery').offsetWidth")
    const before=await paneWidth()
    await js("document.querySelector('[aria-label=\"Resize discovery panel\"]').focus()")
    await command('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowLeft',code:'ArrowLeft',windowsVirtualKeyCode:37})
    await command('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowLeft',code:'ArrowLeft',windowsVirtualKeyCode:37})
    assert.equal(await paneWidth(),before-12)
  }
  await click('Export')
  await until("document.querySelector('h1')?.textContent==='Export' && !document.querySelector('progress')")
  if(process.env.VECTOCLIP_VERIFY_PROVIDER) await select('Encoder',process.env.VECTOCLIP_VERIFY_PROVIDER)
  if(editing){
    await select('File layout','montage')
    await phase('export')
  }
  await click('Export selected clips')
  await until("document.body.innerText.includes('Export validated and saved.') && !document.querySelector('progress')")
  const {jobs}=await worker('export_status',{project})
  const exportJob=await worker('export_status',{project,job:jobs.at(-1).id})
  assert.equal(exportJob.state,'complete')
  for(const item of exportJob.items) {
    assert.equal(item.state,'complete')
    assert((await stat(item.output)).size>0)
    assert(item.result.validation.video.frames>0)
  }
  if(design)await screenshot('export-dark.png')
  await theme('light')
  await screenshot('export-light.png')
  if(editing)await phase('finished')
  const compatibility=[]
  for (const file of JSON.parse(process.env.VECTOCLIP_VERIFY_MEDIA||'[]')){
    const extra=await worker('new',{project:join(directory,`playback-${compatibility.length}.vclip.json`),source:resolve(file)})
    const playback=await js(`new Promise(resolve=>{const video=document.createElement('video');
      video.muted=true;document.body.append(video);let timer=setTimeout(()=>finish('timeout'),12000);
      function finish(result){clearTimeout(timer);video.remove();resolve(result)}
      video.onerror=()=>finish('needs proxy');
      video.onloadedmetadata=()=>{video.currentTime=Math.min(.4,video.duration/2)};
      video.onseeked=()=>{video.play().then(()=>finish('seek and play succeeded'),()=>finish('play rejected'))};
      video.src=window.__TAURI_INTERNALS__.convertFileSrc(${JSON.stringify(extra.source)},'asset')})`)
    compatibility.push({fixture:file,playback})
  }
  const result={directory,startupMs,nativePlayback,usedProxy,analysisBackend:visual.video_execution.backend,
    analysisDevice:visual.video_execution.device,peakAnalysisBytes:visual.peak_process_ram_bytes,
    candidates:analyzed.discovery.ranked.length,exports:exportJob.items.length,encoder:exportJob.items[0].result.encoder,
    engineElapsed:visual.run.elapsed_s,compatibility,scrub,layout}
  if(process.env.VECTOCLIP_VERIFY_INTERRUPT){
    const recoveryProject=join(directory,'Interrupted.vclip.json')
    const interruptedOutput=join(directory,'interrupted-output')
    await mkdir(interruptedOutput)
    await worker('new',{project:recoveryProject,source:resolve(process.env.VECTOCLIP_VERIFY_INTERRUPT)})
    const request={operation:'export',project:recoveryProject,destination:interruptedOutput,extension:'.mp4',
      template:'recovery-{index}',clips:[{start_s:.5,end_s:1},{start_s:1,end_s:12}],
      profile:{codec:'av1',provider:'cpu',bitrate_kbps:16000}}
    await js(`window.__TAURI_INTERNALS__.invoke('worker',{request:${JSON.stringify(request)}}).catch(()=>{});true`)
    const firstOutput=join(interruptedOutput,'recovery-01.mp4')
    let staged=false
    for(let i=0;i<400;i++){
      const entries=await readdir(interruptedOutput)
      if(entries.includes('recovery-01.mp4')&&entries.some(name=>name.startsWith('.vectoclip-')&&name.endsWith('-1.mp4'))){staged=true;break}
      await wait(100)
    }
    assert(staged,'The second batch item did not begin staging.')
    const digest=async()=>createHash('sha256').update(await readFile(firstOutput)).digest('hex')
    const before=await digest()
    socket.close()
    const exited=new Promise(done=>app.once('exit',done))
    app.kill()
    await exited
    async function bridge(operation,values={}){
      const child=spawn(resolve(python),['-m','vectoclip.desktop_worker',directory,join(directory,'recovery-cancel')],
        {windowsHide:true,stdio:['pipe','pipe','pipe']})
      child.stdin.end(JSON.stringify({operation,project:recoveryProject,...values}))
      let output='',errors=''
      child.stdout.on('data',b=>output+=b)
      child.stderr.on('data',b=>errors+=b)
      const code=await new Promise(done=>child.once('close',done))
      if(code!==0)throw new Error(errors)
      return JSON.parse(output)
    }
    const {jobs:interrupted}=await bridge('export_status')
    const queued=await bridge('export_status',{job:interrupted[0].id})
    assert.deepEqual(queued.items.map(i=>i.state),['complete','running'])
    const recovered=await bridge('export_resume',{job:interrupted[0].id})
    assert.equal(recovered.state,'complete')
    assert.equal(await digest(),before)
    result.recovery={before:queued.items.map(i=>i.state),after:recovered.items.map(i=>i.state),firstDigestUnchanged:true}
  }
  await writeFile(join(directory,'result.json'),JSON.stringify(result,null,2))
  console.log(JSON.stringify(result))
} finally {
  if(socket?.readyState===WebSocket.OPEN)socket.close()
  if(app.exitCode===null&&app.signalCode===null)app.kill()
  if(sampler && sampler.exitCode===null){
    await Promise.race([new Promise(done=>sampler.once('exit',done)),wait(2500)])
    if(sampler.exitCode===null)sampler.kill()
  }
}
