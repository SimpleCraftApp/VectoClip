// Exercise the installed engine in the actual Tauri WebView2, using an isolated app profile.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdir, readFile, stat, writeFile } from 'node:fs/promises'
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
const started = performance.now()
const app = spawn(binary, [], {env:{...process.env,VECTOCLIP_DESKTOP_DATA:directory,
  WEBVIEW2_USER_DATA_FOLDER:join(directory,'webview'),WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS:`--remote-debugging-port=${port} --autoplay-policy=no-user-gesture-required`},windowsHide:true})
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
  const worker=(operation,data={})=>js(`window.__TAURI_INTERNALS__.invoke('worker',{request:${JSON.stringify({operation,...data})}})`)
  const screenshot=async(name)=>writeFile(join(directory,name),Buffer.from((await command('Page.captureScreenshot',{format:'png'})).data,'base64'))
  await until("document.querySelector('h1')?.textContent==='Projects' && !document.querySelector('progress')")
  const startupMs=performance.now()-started
  const created=await worker('new',{project,source:resolve(fixture)})
  assert.equal(created.schema_version,1)
  await click('Settings');await click('Home')
  await until("document.querySelector('.recent')")
  await js("document.querySelector('.recent').click()")
  await until("document.querySelector('.workspace') && !document.querySelector('progress')")
  await until("document.querySelector('video')?.readyState>=1 || document.body.innerText.includes('This source cannot play')")
  const usedProxy=await js("document.body.innerText.includes('This source cannot play')")
  if(usedProxy){await click('Prepare playback proxy');await until("document.querySelector('video')?.readyState>=1")}
  const nativePlayback=await js("(async()=>{const v=document.querySelector('video'); await v.play(); await new Promise(r=>setTimeout(r,350)); v.pause(); return v.currentTime})()")
  assert(nativePlayback>0)
  const select = (label,value) => js(`(()=>{const element=[...document.querySelectorAll('label')].find(l=>l.firstElementChild?.textContent===${JSON.stringify(label)})?.querySelector('select');if(element){element.value=${JSON.stringify(value)};element.dispatchEvent(new Event('change',{bubbles:true}))}})()`)
  if(process.env.VECTOCLIP_VERIFY_BACKEND) await select('Analysis backend',process.env.VECTOCLIP_VERIFY_BACKEND)
  await click('Analyze source')
  await until("document.body.innerText.includes('ranked candidates') && !document.querySelector('progress')")
  const analyzed=await worker('open',{project})
  const visual=JSON.parse(await readFile(join(dirname(project),'Demo.vclip.data','visual.json'),'utf8'))
  await click('Add manual clip')
  await until("document.querySelector('input[name=start]') && !document.querySelector('progress')")
  await js("document.querySelector('input[name=start]').value='0.500';document.querySelector('input[name=end]').value='2.500'")
  await click('Save edit')
  await until("!document.querySelector('progress')")
  assert((await worker('open',{project})).edits.some(c=>c.start_s===.5 && c.end_s===2.5))
  await click('Thumbnail')
  await until("!document.querySelector('progress')")
  await screenshot('workspace-dark.png')
  await click('Export')
  await until("document.querySelector('h1')?.textContent==='Export' && !document.querySelector('progress')")
  if(process.env.VECTOCLIP_VERIFY_PROVIDER) await select('Encoder',process.env.VECTOCLIP_VERIFY_PROVIDER)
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
  await js("document.documentElement.dataset.theme='light'")
  await screenshot('export-light.png')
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
    engineElapsed:visual.run.elapsed_s,compatibility}
  await writeFile(join(directory,'result.json'),JSON.stringify(result,null,2))
  console.log(JSON.stringify(result))
} finally {
  socket?.close()
  app.kill()
}
