// Built popup, dashboard and desktop HTML with disposable loopback services.
// The DOM adapter supplies browser APIs, never requests a real browser profile.
import assert from 'node:assert/strict'
import test from 'node:test'
import {mkdtempSync,readFileSync,rmSync,existsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {basename,dirname,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {once} from 'node:events'
import {createHash} from 'node:crypto'
import {seed as seedDesktop} from '../../desktop/review-fixture.mjs'
import {copyFileSync,mkdirSync,readdirSync} from 'node:fs'
import {spawn,execFileSync} from 'node:child_process'
import {setTimeout as pause} from 'node:timers/promises'
import {JSDOM} from 'jsdom'

const dist=resolve('dist')
const python=process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python'
const id=createHash('sha256').update(dist,process.platform==='win32'?'utf16le':'utf8')
  .digest('hex').slice(0,32).replace(/./g,x=>String.fromCharCode(97+parseInt(x,16)))
const origin='chrome-extension://'+id
const nativeFetch=globalThis.fetch
async function serve(children,temp,args){
  const child=spawn(python,[...args,temp],{cwd:'../backend',windowsHide:true,env:{...process.env,HOME:temp,CODEX_HOME:resolve(temp,'empty')}})
  children.push(child)
  return new Promise((ok,fail)=>{
    let log=''
    child.once('error',fail)
    child.once('exit',()=>fail(Error('Fixture exited '+log)))
    child.stderr.on('data',chunk=>{
      log+=chunk
      const match=log.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
      if(match)ok(match[1])
    })
  })
}
async function load(t,dir,html,hash,english=false){
  const page=readFileSync(resolve(dir,html),'utf8')
  const {window}=new JSDOM(page,{url:'https://fixture.invalid/'+html+hash,pretendToBeVisual:true})
  window.scrollTo=()=>{}
  window.confirm=()=>true
  window.HTMLElement.prototype.scrollIntoView=()=>{}
  for(const key of ['window','document','location','localStorage','MutationObserver','HTMLElement','HTMLInputElement','Node'])
    globalThis[key]=window[key]
  const listener={addListener(){},removeListener(){}}
  globalThis.chrome={runtime:{id},permissions:{contains:async()=>false,onAdded:listener,onRemoved:listener}}
  globalThis.BroadcastChannel=class extends EventTarget{close(){} postMessage(){}}
  if(english)localStorage.setItem('ahp-language','en-US')
  t.after(()=>window.close())
  return async()=>import(pathToFileURL(resolve(dir,document.querySelector('script[type=module]').getAttribute('src'))))
}
const query=selector=>document.querySelector(selector)
async function until(check){
  for(let step=0;step<250;step++){
    const result=check()
    if(result)return result
    await pause(20)
  }
  assert.fail('Missing control or state: '+check+' / '+document.body.textContent.slice(0,500))
}
const button=label=>[...document.querySelectorAll('button')].find(b=>!b.matches(':disabled')&&b.textContent===label)
const click=async label=>(await until(()=>button(label))).click()
function change(el,value){
  const setter=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set
  setter.call(el,value)
  el.dispatchEvent(new window.Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))
}
const seed=`import sys,uvicorn,coach,model_review,pytest
from pathlib import Path
from test_model_stats import history,decision
from leaderboard_server import create_app
root=Path(sys.argv[1])
store=coach.Ledger(root/'coach.db',coach.scoped('demo','demo','demo'))
with pytest.MonkeyPatch.context() as patch:
    history.__wrapped__(store,root,patch)
    model_review.publish(store,decision(store))
    with store.tx() as db:
        db.execute("UPDATE model_turns SET model='gpt-5.4' WHERE model='A'")
uvicorn.run(create_app(root/'board.db'),host='127.0.0.1',port=0,access_log=False)`

test('installed popup and signed dashboard use only isolated local and shared services',{timeout:45000},async t=>{
  const temp=mkdtempSync(resolve(tmpdir(),'ahp-ui-'))
  const children=[]
  t.after(async()=>{
    // Release both SQLite connections before removing files locked by Windows.
    await Promise.all(children.map(async child=>{
      if(child.pid&&child.exitCode===null&&child.signalCode===null){
        const stopped=once(child,'close')
        child.kill()
        await stopped
      }
    }))
    assert.equal(dirname(temp),resolve(tmpdir()))
    assert.match(basename(temp),/^ahp-ui-\w{6}$/)
    rmSync(temp,{recursive:true,force:true,maxRetries:10,retryDelay:150})
  })
  const board=await serve(children,temp,['-c',seed])
  const api=await serve(children,temp,['test_coach_server.py'])
  const calls=[]
  globalThis.fetch=(target,init)=>{
    if(target==='local-view.bin')return Promise.resolve(new Response(readFileSync(resolve(dist,target))))
    const url=new URL(target)
    if(url.origin==='https://fixture.invalid'&&/^\/assets\/[\w-]+\.js$/.test(url.pathname))return Promise.resolve(new Response(readFileSync(resolve(dist,'.'+url.pathname))))
    assert.equal(url.hostname,'127.0.0.1')
    calls.push([url.pathname,init.body])
    return nativeFetch(api+url.pathname+url.search,{...init,headers:{...init.headers,Origin:origin}})
  }
  const popup=await load(t,dist,'index.html','')
  await popup()
  await until(()=>query('.ready')?.textContent==='已连接')
  assert.equal(query('a[href$="#settings"]').textContent,'设置')
  const launch=await load(t,dist,'dashboard.html','#settings')
  await launch()
  await until(()=>button('关闭本机记录'))
  await click('切换到浅色')
  assert.equal(localStorage.getItem('ahp-theme'),'light')
  assert.equal(document.documentElement.dataset.theme,'light')
  localStorage.setItem('ahp-theme','dark')
  window.dispatchEvent(new window.StorageEvent('storage',{key:'ahp-theme',newValue:'dark',storageArea:localStorage}))
  await until(()=>button('切换到浅色'))
  assert.equal(document.documentElement.dataset.theme,'dark')
  query('a[href="#models"]').click()
  await until(()=>query('.modelPanel tbody tr'))
  const headers=[...document.querySelectorAll('.modelPanel thead th')]
  const modelRows=()=>[...document.querySelectorAll('.modelPanel tbody tr')].map(r=>r.textContent)
  const initial=modelRows()
  const sorting=query('select[aria-label="排序方式"]')
  assert.equal(headers.length,6)
  for(const [index,header] of headers.entries()){
    const first=[2,4].includes(index)?'descending':'ascending'
    for(const direction of [first,first==='ascending'?'descending':'ascending']){
      header.querySelector('button').click()
      await until(()=>header.getAttribute('aria-sort')===direction)
      assert.equal(document.querySelectorAll('.modelPanel [aria-sort]').length,1)
      assert.ok(sorting.selectedOptions[0].textContent.includes(direction==='ascending'?'↑':'↓'))
    }
  }
  const times=()=>[...document.querySelectorAll('.modelPanel tbody td:last-child strong')].map(el=>el.textContent)
  assert.deepEqual(times(),['5 秒','4 秒','1.5 秒','—'])
  change(sorting,'seconds')
  await until(()=>headers[5].getAttribute('aria-sort')==='ascending')
  assert.deepEqual(times(),['1.5 秒','4 秒','5 秒','—'])
  change(sorting,'default')
  await until(()=>!query('.modelPanel [aria-sort]'))
  assert.deepEqual(modelRows(),initial)
  query('a[href="#model-board"]').click()
  await until(()=>query('.boardList tbody tr'))
  assert.match(query('.boardList tbody').textContent,/gpt-5.4.*33.3%/)
  assert.equal(query('.boardList tr:last-child td:first-child').textContent,'—')
  change(query('.modelFilters select'),'time')
  await until(()=>query('.modelFilters select').value==='time')
  query('.modelFilters input').click()
  await until(()=>document.body.textContent.includes('没有满足样本要求'))
  await click('共享数据')
  const address=await until(()=>query('input[type=url]'))
  change(address,board)
  const rows=async()=> (await (await nativeFetch(board+'/v1/models')).json()).rows
  await click('查看共享模型榜')
  await until(()=>document.body.textContent.includes('还没有人分享'))
  assert.deepEqual(await rows(),[])
  query('.boardAccess summary').click()
  assert.doesNotMatch(query('.boardAccess table').textContent,/private|example.com/)
  await click('确认上传以上统计')
  await until(()=>button('撤回模型统计'))
  assert.deepEqual(await rows(),[{model:'gpt-5.4',first:3,solved:1,checked:2,errors:1,timed:2,ms:3000,contributors:1}])
  await click('撤回模型统计')
  await until(()=>document.body.textContent.includes('已从共享榜删除'))
  assert.deepEqual(await rows(),[])
  const requests=calls.filter(([url])=>url.endsWith('/leaderboard')).map(([,body])=>JSON.parse(body))
  assert.deepEqual(requests.map(r=>r.action),['status','view','publish','leave'])
  assert.ok(requests.every(r=>r.kind==='models'))
  query('a[href="#settings"]').click()
  await until(()=>query('.reportSettings'))
  assert.equal(query('.reportSettings a[href="#memory"]'),null)
  assert.equal(query('header nav a[href="#monthly"] + a').textContent,'个人名片')
  query('a[href="#memory"]').click()
  await click('全部记录')
  await until(()=>query('input[name=text]'))
  change(query('input[name=project]'),'Fixture')
  change(query('input[name=text]'),'Use test data')
  await click('保存待审核')
  await click('批准')
  await until(()=>button('撤销批准'))
  await click('项目')
  await until(()=>query('.noteCard'))
  assert.match(query('.noteCard').textContent,/Fixture/)
  await click('编辑')
  change(query('input[name=text]'),'Use only test data')
  await click('保存待审核')
  await until(()=>button('批准'))
  await click('版本历史')
  await until(()=>document.querySelectorAll('.noteCard li').length===3)
  await click('批准')
  await until(()=>button('撤销批准'))
  await click('身份与导出')
  const choice=await until(()=>query('.noteChoices input'))
  choice.click()
  change(query('select[name=format]'),'AGENTS.md')
  await click('生成预览')
  await until(()=>query('textarea')?.value.includes('Use only test data'))
  assert.equal(button('保存到本机'),undefined)
  query('textarea').parentNode.querySelector('input[type=checkbox]').click()
  assert.equal(button('模拟同步到 GitHub 私有仓库'),undefined)
  assert.ok(!query('[name=githubToken]')&&!button('复制同步指令'))
  let copied=''
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{copied=text}}})
  change(query('select[name=format]'),'chatgpt')
  await click('生成预览')
  await until(()=>query('textarea'))
  query('textarea').parentNode.querySelector('input[type=checkbox]').click()
  await click('一键复制给 ChatGPT')
  await until(()=>copied)
  assert.match(copied,/Use only test data/)
  assert.doesNotMatch(copied,/手动填写/)
  await click('连接')
  await until(()=>query('input[name=client]')&&!query('.contextCenter fieldset').disabled)
  assert.equal(query('input[name=propose]').checked,false)
  change(query('input[name=client]'),'Fictional client')
  query('.noteChoices input').click()
  await click('创建本地授权')
  await until(()=>query('.newToken input')?.value.length===64)
  await click('已保存，关闭')
  await until(()=>!query('.newToken'))
  await click('撤销连接')
  await until(()=>!query('.grant')&&document.querySelectorAll('.auditLog li').length===2)
  assert.doesNotMatch(query('.auditLog').textContent,/Use only test data/)
  await click('全部记录')
  await click('删除')
  await until(()=>!query('.noteCard'))
  await click('名片概览')
  await until(()=>query('input[name=profile]'))
  for(const key of ['profile','stack','preference','collaboration'])change(query('input[name='+key+']'),'Test '+key)
  await click('保存资料')
  await until(()=>document.querySelectorAll('.profileCard .lessonHead button').length===4)
  await click('待审核 · 批准')
  await until(()=>button('已批准 · 撤销'))
  await click('复制总结指令')
  await until(()=>copied.startsWith('AHP-CARD'))
  assert.doesNotMatch(copied,/Test profile/)
  const reply={card:copied.split(' ')[1].split('\n')[0],memory:['Keep the original'],habits:[{project:'Demo',text:'Test first'}]}
  change(query('textarea[name=reply]'),JSON.stringify(reply))
  await click('导入待审核')
  await until(()=>document.querySelectorAll('.summaryRow').length===2)
  assert.match(query('.profileCard').textContent,/Demo · Test first/)
  await click('批准')
  await until(()=>button('撤销批准'))
  await click('身份与导出')
  await until(()=>document.querySelectorAll('.noteChoices input').length===2)
  assert.doesNotMatch(query('.noteChoices').textContent,/Test first/)
  assert.ok(!query('[name=githubToken]')&&!button('复制同步指令'))
  query('.noteChoices input').click()
  await click('生成预览')
  await until(()=>query('textarea'))
  query('textarea').parentNode.querySelector('input[type=checkbox]').click()
  await click('复制同步指令')
  await until(()=>copied.startsWith('AHP-GITHUB'))
  assert.match(copied,/github_agent\.py/)
  assert.match(copied,/github\.com\/signup/)
  assert.doesNotMatch(copied,/Keep the original|Test profile|github_pat_|gh auth token/)
  const first=copied
  await click('取消指令')
  await click('查询历史版本')
  await until(()=>copied!==first&&copied.includes('查询名片文件提交历史'))
  await click('取消指令')
  await click('下载到本机待审')
  await until(()=>copied.includes('下载指定版本到本机待审'))
  await click('取消指令')
  await click('仅创建私有仓库')
  await until(()=>copied.includes('仅创建或核对私有仓库'))
  await click('取消指令')
  await click('名片概览')
  await until(()=>query('input[name=profile]')?.value==='Test profile')
  await until(()=>query('input[name=collaboration]')?.value==='Test collaboration')
  query('a[href="#settings"]').click()
  await until(()=>query('select[aria-label="Language"]'))
  change(query('select[aria-label="Language"]'),'en-US')
  assert.equal(localStorage.getItem('ahp-language'),'en-US')
  // Node holds module state across imports. The desktop bundle below is a fresh entry.
})

test('desktop bundle switches themes and exports the English weekly report through IPC',async t=>{
  const dir=resolve('../desktop/dist/ui')
  assert.ok(!existsSync(resolve(dir,'local-view.bin'))&&!existsSync(resolve(dir,'manifest.json')))
  const launch=await load(t,dir,'dashboard.html','#settings',true)
  globalThis.fetch=()=>{throw Error('Unexpected request')}
  let saved,identity,reviewStatus='idle',attempts=0
  let checks=0,updates=0
  window.__TAURI__={core:{invoke:async(command,args)=>{
    if(command==='update_channel')return {channel:'github',version:'1.0.0'}
    if(command==='check_update'){
      checks++
      if(checks===2)throw Error('offline')
      return checks===1?{version:'1.0.1',notes:'合成记录。\n\nSynthetic update.'}:null
    }
    if(command==='install_update'){
      assert.deepEqual(args,{version:'1.0.1'})
      updates++
      throw Error('bad signature')
    }
    if(command==='project_folder')return 'test-folder'
    if(command==='choose_exports')return ['/fixture/selected.json']
    if(args.action==='summary')return {status:200,data:{messages:0,threads:0,unknown:0,
      chatgpt:{messages:0,threads:0,distribution:[],dimensions:{a:{},b:{},c:{},d:{},e:{},f:{}}}}}
    if(args.action==='reports')return {status:200,data:[]}
    if(args.action==='score')return {status:200,data:{enabled:true,history:{},review:{status:'ready',total:96,threads:32,more:true}}}
    if(args.action==='desktop-review'){
      const body=JSON.parse(args.body)
      if(body.action==='begin'){
        assert.deepEqual(body,{action:'begin',files:[],english:true})
        reviewStatus=++attempts===1?'oversized':'saved'
        return {status:200,data:{status:'waiting',more:true,prompt:'synthetic only'}}
      }
      if(body.action==='cancel')reviewStatus='idle'
      else assert.equal(body.action,'status')
      return {status:200,data:{status:reviewStatus,more:reviewStatus!=='idle'}}
    }
    if(args.action==='card-summary')return {status:200,data:{status:'idle'}}
    if(command==='export_identity'){identity=args;return true}
    if(args.action==='context'){
      const {action}=JSON.parse(args.body)
      if(action==='github_status')return {status:200,data:{status:'idle'}}
      if(action==='view')return {status:200,data:{items:[{id:'a'.repeat(32),rev:2,approved:true,stamp:'2026-01-06',
        note:{kind:'stack',project:'Test',text:'TypeScript',source:'Manual',evidence:'Local only'}}]}}
      assert.ok(['preview','export'].includes(action))
      return {status:200,data:{name:'AHP-identity.json',text:'{"schema":"ahp.identity.v1","entries":[]}',digest:'a'.repeat(64)}}
    }
    if(command==='export_report'){saved=args;return true}
    assert.equal(command,'dashboard')
    const {action}=JSON.parse(args.body)
    if(action==='view')return {status:200,data:{enabled:false}}
    assert.equal(action,'weekly')
    return {status:200,data:{version:'weekly-v1',start:'2026-01-05',end:'2026-01-11',basis:'week',asOf:'2026-01-06',
      usage:{days:null,status:'paused'},quality:{accepted:1,firstRate:100,checkRate:100,known:1},
      output:{started:1,tested:1,changes:0,delivered:1,pending:0},summary:{completed:1,reworked:0,revisions:0,first:1},
      chart:[],training:{},refs:[],actions:[]}}
  }}}
  await launch()
  await until(()=>button('Agree and enable local reports'))
  assert.equal(document.documentElement.lang,'en-US')
  await until(()=>button('Update and restart'))
  assert.match(document.body.textContent,/Synthetic update/)
  assert.equal(checks,1)
  window.confirm=()=>false
  await click('Update and restart')
  assert.equal(updates,0)
  window.confirm=()=>true
  await click('Update and restart')
  await until(()=>document.body.textContent.includes('signature verification'))
  assert.equal(updates,1)
  await click('Check for updates')
  await until(()=>document.body.textContent.includes('Couldn’t check GitHub'))
  await click('Check for updates')
  await until(()=>document.body.textContent.includes('up to date'))
  query('.desktopUpdate input').click()
  assert.equal(localStorage.getItem('ahp-startup-updates'),'off')
  await click('Switch to light')
  await until(()=>button('Switch to dark'))
  query('a[href="#memory"]').click()
  await click('Identity and export')
  const choice=await until(()=>query('.noteChoices input'))
  choice.click()
  await click('Preview')
  await until(()=>query('textarea'))
  query('textarea').parentNode.querySelector('input[type=checkbox]').click()
  await click('Save locally')
  await until(()=>identity)
  assert.equal(identity.name,'AHP-identity.json')
  assert.equal(JSON.parse(identity.text).schema,'ahp.identity.v1')
  query('a[href="#weekly"]').click()
  await click('Export weekly report')
  await until(()=>saved)
  assert.match(saved.text,/Independent verification 100%/)
  assert.doesNotMatch(saved.text+document.body.textContent,/\p{Script=Han}/u)
  query('a[href="#score"]').click()
  await until(()=>document.body.textContent.includes('Up to 96 excerpts per batch'))
  await click('Copy review request')
  await until(()=>document.body.textContent.includes('Reply exceeded 1 MiB'))
  await click('Copy review request')
  await until(()=>document.body.textContent.includes('Review saved'))
  assert.match(document.body.textContent,/More remain/)
  await click('Choose ChatGPT files')
  await until(()=>document.body.textContent.includes('/fixture/selected.json'))
  assert.doesNotMatch(document.body.textContent,/More remain|Reply exceeded|Review saved/)
  assert.equal(attempts,2)
})

test('desktop export fixture uses the actual sample and publish CLI in a clean install',()=>{
  const root=mkdtempSync(resolve(tmpdir(),'ahp-cli-'))
  try{
    const exe=resolve('../backend',python)
    const cwd=resolve(root,'backend')
    mkdirSync(cwd)
    for(const file of readdirSync('../backend').filter(f=>f.endsWith('.py')))
      copyFileSync(resolve('../backend',file),resolve(cwd,file))
    execFileSync(exe,['-B','-E','-s','-c',
      "import coach,pathlib,uuid; coach.local_store(pathlib.Path.cwd().parent).execute(coach.Command(action='enable',nonce=uuid.uuid4().hex))"],
      {cwd,windowsHide:true,timeout:20000})
    assert.equal(seedDesktop(root,exe),70.8)
    const again=execFileSync(exe,['-B','-E','-s','backend/sample_review.py','sample','--chatgpt','conversations-test.json'],
      {cwd:root,windowsHide:true,timeout:20000,encoding:'utf8'})
    assert.equal(JSON.parse(again).total,0)
  } finally {
    rmSync(root,{recursive:true,force:true,maxRetries:10,retryDelay:150})
  }
})
