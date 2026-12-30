// Exercise the real Windows binary with only disposable, synthetic data.
import assert from 'node:assert/strict'
import {execFileSync,spawn} from 'node:child_process'
import {once} from 'node:events'
import {cpSync,existsSync,mkdirSync,mkdtempSync,readdirSync,readFileSync,realpathSync,rmSync,writeFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {dirname,join,resolve} from 'node:path'
import {setTimeout as delay} from 'node:timers/promises'

const {chromium}=createRequire(new URL('../extension/package.json',import.meta.url))('playwright')
const desktop=import.meta.dirname
const project=dirname(desktop)
const tools=join(desktop,'.tools')
const config=JSON.parse(readFileSync(join(desktop,'src-tauri/tauri.conf.json'),'utf8'))
const installer=join(desktop,'dist','AHP_'+config.version+'_x64-setup.exe')
const binary=process.argv.includes('--staged')?join(desktop,'src-tauri/target/release/AHP.exe'):join(project,'AHP.exe')
const sevenZip=process.env.AHP_7Z || join(process.env.ProgramFiles,'7-Zip/7z.exe')
const copy=(src,dest)=>cpSync(src,dest,{recursive:true})
const run=(file,args,options={})=>execFileSync(file,args,{windowsHide:true,encoding:'utf8',timeout:20000,...options})
const ps=script=>run('powershell.exe',['-NoProfile','-NonInteractive','-Command',script])
assert.equal(ps("if(Get-Process -Name AHP -ErrorAction Ignore){'busy'}").trim(),'','Close AHP before testing')
const installedTest=process.argv.includes('--installed-test')
const storeTest=installedTest||process.argv.includes('--store')
const installed=installedTest?ps("(Get-AppxPackage -Name AHP.LocalStoreTest).InstallLocation").trim():null
if(installedTest)assert.ok(installed&&installed.startsWith(join(process.env.ProgramFiles,'WindowsApps','AHP.LocalStoreTest_')))
const app=dir=>installed||dir
const fixturePython=dir=>join(installedTest?project:dir,'backend/.venv/Scripts/python.exe')

function unpackStore(dir){
  const version=process.argv[process.argv.indexOf('--store')+1]
  assert.match(version||'',/^\d+\.\d+\.\d+\.0$/,'--store requires the MSIX version')
  const output=process.argv.includes('--store-dir')?process.argv[process.argv.indexOf('--store-dir')+1]:join(desktop,'dist/store')
  const msix=join(output,`AHP-${config.version}-STORE-${version}-x64-unsigned.msix`)
  const sdk=join(process.env['ProgramFiles(x86)'],'Windows Kits/10/bin')
  const makeappx=readdirSync(sdk).filter(v=>v.startsWith('10.'))
    .sort((a,b)=>b.localeCompare(a,'en',{numeric:true}))
    .map(v=>join(sdk,v,'x64/makeappx.exe')).find(p=>existsSync(p))
  assert.ok(makeappx,'Install the Windows SDK before testing an MSIX')
  run(makeappx,['unpack','/p',msix,'/d',dir,'/o'],{timeout:60000})
}

function storeProfile(dir){
  const root=app(dir)
  assert.ok(readFileSync(join(root,'AHP.exe')).equals(readFileSync(join(tools,'store-target/release/AHP.exe'))))
  const family=readFileSync(join(root,'config/store-family.txt'),'ascii').trim()
  assert.match(family,/^[a-zA-Z0-9.-]{3,50}_[a-z0-9]{13}$/)
  if(installedTest)assert.ok(family.startsWith('AHP.LocalStoreTest_'))
  // All child processes, including the external CLI fixtures, share this disposable profile.
  const home=join(dir,'test-profile')
  process.env.LOCALAPPDATA=join(home,'AppData','Local')
  process.env.APPDATA=join(home,'AppData','Roaming')
  process.env.CODEX_HOME=join(dir,'empty')
  process.env.USERPROFILE=process.env.HOME=home
  mkdirSync(process.env.LOCALAPPDATA,{recursive:true})
  mkdirSync(process.env.APPDATA,{recursive:true})
  for(const known of ['Desktop','Documents','Downloads','Pictures','Music','Videos'])
    mkdirSync(join(home,known),{recursive:true})
  return join(process.env.LOCALAPPDATA,'Packages',family,'LocalState')
}

import {exportFixture,seed,fixtureVotes} from './review-fixture.mjs'

function seedAnswer(dir,prompt,answer){
  // The fixture's CODEX_HOME comes first in the desktop reply matcher.
  const source=`import json, sqlite3, sys, time
from pathlib import Path
prompt,answer=json.load(sys.stdin)
home=Path('empty')
home.mkdir(exist_ok=True)
for name in ['state_5.sqlite','thread_history_1.sqlite']:
    (home/name).unlink(missing_ok=True)
now=int(time.time())
with sqlite3.connect(home/'state_5.sqlite') as db:
    db.execute('CREATE TABLE threads(id,updated_at,attached_thread_parent_id)')
    db.execute('INSERT INTO threads VALUES ("demo",?,NULL)',(now,))
    db.execute('ATTACH DATABASE ? AS hist',(str(home/'thread_history_1.sqlite'),))
    db.execute('CREATE TABLE hist.thread_turns(thread_id,turn_id,started_at,status,first_user_item_id,final_agent_item_id)')
    db.execute('INSERT INTO hist.thread_turns VALUES ("demo","one",?,"completed","u","a")',(now,))
    db.execute('CREATE TABLE hist.thread_items(thread_id,turn_id,item_id,item_type,item_json)')
    for key,item in [('u',dict(type='userMessage',content=[dict(type='text',text=prompt)])),('a',dict(type='agentMessage',text=answer))]:
        db.execute('INSERT INTO hist.thread_items VALUES ("demo","one",?,?,?)',(key,item['type'],json.dumps(item)))`
  run(fixturePython(dir),['-B','-X','utf8','-c',source],{cwd:dir,input:JSON.stringify([prompt,answer])})
}

// Execute only the expected, literal command for these synthetic files.
function verifyCopiedCommand(dir,request){
  const cmd=request.split('\nPowerShell\n')[1].split('\n')[0]
  const snapshot=cmd.match(/--desktop-snapshot ([a-f0-9]{64}) /)[1]
  const quote=value=>"'"+value.replaceAll("'","''")+"'"
  const input=join(dir,'conversations-test.json')
  const exe=join(app(dir),'AHP.exe')
  assert.equal(cmd,'& '+quote(exe)+' --ahp-cli sample-review sample --desktop-snapshot '+snapshot+' --chatgpt '+quote(input)+' | Out-String -Stream')
  const script=join(dir,'read-sample.ps1')
  writeFileSync(script,"\ufeff$ErrorActionPreference='Stop'\n[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)\n"+cmd+'\nexit $LASTEXITCODE\n')
  const sample=JSON.parse(run(exe,['--ahp-cli','sample-review','sample','--desktop-snapshot',snapshot,'--chatgpt',input],{cwd:dir}))
  assert.equal(sample.total,15)
  assert.equal(sample.items.length,15)
  assert.ok(sample.items.some(item=>item[2].includes('合成测试内容')))
  for(const shell of ['powershell.exe','pwsh.exe']){
    const stdout=run(shell,['-NoProfile','-NonInteractive','-File',script],{cwd:app(dir)})
    assert.deepEqual(JSON.parse(stdout),sample)
    console.log(shell,'copied command matched 15 UTF-8 excerpts')
  }
  assert.throws(()=>run(exe,['--ahp-cli','-c','print(1)'],{cwd:dir,stdio:'pipe'}),e=>e.status===2)
  const answer=JSON.parse(request.trim().split('\n').at(-1))
  answer.votes=fixtureVotes(sample)
  seedAnswer(dir,request,JSON.stringify(answer))
}

// Exercise the installed stdio entry with the one-time grant from this test profile.
// The credential only enters the environment of the disposable child process.
function readNotes(dir,token){
  const messages=[
    {id:1,method:'initialize',params:{protocolVersion:'2025-11-25'}},
    {method:'notifications/initialized'},
    {id:2,method:'tools/list'},
    {id:3,method:'tools/call',params:{name:'ahp_read',arguments:{kind:'project'}}}
  ]
  const input=messages.map(m=>JSON.stringify({jsonrpc:'2.0',...m})).join('\n')+'\n'
  const lines=run(join(app(dir),'AHP.exe'),['--ahp-cli','context-mcp'],
    {cwd:dir,input,env:{...process.env,AHP_MCP_TOKEN:token,CODEX_HOME:join(dir,'empty')}})
  return lines.trim().split('\n').map(line=>JSON.parse(line))
}

async function verifyGithub(p,dir,layout,expected){
  const button=name=>p.getByRole('button',{name,exact:true})
  await p.evaluate(()=>{navigator.clipboard.writeText=async text=>{window.testRequest=text}})
  await button('Copy sync request').click()
  await button('Cancel request').waitFor()
  const prompt=await p.evaluate(()=>window.testRequest)
  assert.ok(prompt.startsWith('AHP-GITHUB')&&prompt.includes(app(dir))&&prompt.includes(storeTest?'--ahp-cli github':'github_agent.py'))
  assert.ok(!prompt.includes(expected[0].text)&&!prompt.includes('Keep private'))
  const key=prompt.trim().split(' | ')[0].split(' ').at(-1)
  assert.match(key,/^[a-z0-9]{32}$/)
  const stub=`import sys,json,base64
sys.path.insert(0,'backend')
import coach,github_agent as a
user=dict(login='fixture',id=180)
repo=dict(name='AHP-Profile',id=12,owner=user,private=True,visibility='private',default_branch='main')
created=False
content=None
def call(path,method='GET',data=None,missing=False):
    global created,content
    if path=='user':return user
    if path=='user/repos':
        assert data['private'] is True and method=='POST'
        created=True
        return repo
    if '/contents/' in path:
        if method=='PUT':
            raw=base64.b64decode(data['content'])
            assert json.loads(raw)['entries']==json.loads(sys.stdin.read())
            content=dict(type='file',path=a.FILE,encoding='base64',size=len(raw),sha='a'*40,content=data['content'])
            return dict(content=content)
        return content
    assert path=='repos/fixture/AHP-Profile'
    return repo if created else None
print(a.execute(coach.local_store(a.ROOT),sys.argv[1],call)['status'])`
  assert.equal(run(fixturePython(dir),['-B','-X','utf8','-c',stub,key],{cwd:app(dir),input:JSON.stringify(expected)}).trim(),'synced')
  await p.getByText('Synced and verified.').waitFor()
  assert.equal(JSON.parse(run(join(app(dir),'AHP.exe'),['--ahp-cli','github',key],{cwd:dir})).status,'inactive')
  await p.locator('.githubSync').screenshot({path:join(tools,layout+'-github.png'),scale:'css'})
}

async function verifyMemory(p,dir,layout,pid){
  const button=name=>p.getByRole('button',{name,exact:true})
  await p.locator('a[href="#memory"]').click()
  await p.locator('input[name=profile]').waitFor()
  assert.equal(await p.locator('header nav a[href="#monthly"] + a').innerText(),'Profile card')
  await button('All records').click()
  await p.locator('input[name=project]').fill('Fixture')
  await p.locator('input[name=text]').fill('Validate in isolation')
  await p.locator('input[name=evidence]').fill('Keep private')
  await button('Save for review').click()
  await button('Approve').click()
  await button('Unapprove').waitFor()
  await button('Identity and export').click()
  await button('Copy sync request').waitFor()
  assert.equal(await p.locator('input[name=githubRepo]').inputValue(),'AHP-Profile')
  assert.equal(await p.locator('input[name=githubToken]').count(),0)
  await p.locator('.noteChoices input').check()
  await button('Preview').click()
  const expected=[{kind:'project',project:'Fixture',text:'Validate in isolation'}]
  assert.deepEqual(JSON.parse(await p.locator('textarea').inputValue()).entries,expected)
  assert.ok(await button('Save locally').isDisabled())
  await p.getByLabel('I reviewed the entire preview').check()
  assert.ok(await button('Save locally').isEnabled())
  await p.screenshot({path:join(tools,layout+'-identity.png'),scale:'css'})
  await verifyGithub(p,dir,layout,expected)
  if(process.argv.includes('--native-save')&&layout!=='project'){
    const target=join(dir,'fixture-identity.json')
    const save=async action=>{
      await button('Save locally').click()
      run('powershell.exe',['-NoProfile','-NonInteractive','-File',join(desktop,'test-save.ps1'),
        '-AppId',String(pid),'-Fixture',dir,'-Action',action],{timeout:45000})
      console.log('Native identity dialog action',action)
      await p.locator('.contextCenter fieldset:not([disabled])').waitFor()
    }
    await save('Cancel')
    assert.ok(!existsSync(target))
    await save('Save')
    assert.deepEqual(JSON.parse(readFileSync(target,'utf8')).entries,expected)
    writeFileSync(target,'preserve this test file')
    await save('Duplicate')
    assert.equal(readFileSync(target,'utf8'),'preserve this test file')
    assert.ok(await button('Save locally').isDisabled())
    console.log('Native identity dialog passed: cancel, save, no overwrite')
  }
  await button('Connections').click()
  await p.locator('input[name=client]').fill('Test client')
  assert.ok(!await p.locator('input[name=propose]').isChecked())
  await p.locator('.noteChoices input').check()
  p.once('dialog',d=>d.accept())
  await button('Create local grant').click()
  const token=await p.locator('.newToken input').inputValue()
  assert.ok(/^[0-9a-f]{64}$/.test(token))
  await button('Done').click()
  const replies=readNotes(dir,token)
  assert.deepEqual(replies[1].result.tools.map(t=>t.name),['ahp_read'])
  assert.deepEqual(JSON.parse(replies[2].result.content[0].text).entries,expected)
  p.once('dialog',d=>d.accept())
  await button('Revoke connection').click()
  await p.locator('.grant').waitFor({state:'detached'})
  assert.equal(readNotes(dir,token)[0].error.code,-32001)
}

async function exercise(dir,layout,dataRoot,reopen=false){
  const profile=join(dir,'webview')
  const env={...process.env,CODEX_HOME:join(dir,'empty'),WEBVIEW2_USER_DATA_FOLDER:profile,
    WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS:'--remote-debugging-port=0 --remote-debugging-address=127.0.0.1'}
  const exe=join(app(dir),'AHP.exe')
  if(reopen)rmSync(join(profile,'EBWebView/DevToolsActivePort'),{force:true})
  const child=spawn(exe,[],{cwd:tools,env,windowsHide:true,stdio:'ignore'})
  const exit=once(child,'exit')
  let browser
  try{
    const file=join(profile,'EBWebView/DevToolsActivePort')
    for(let i=0;i<160&&!existsSync(file)&&child.exitCode===null;i++)await delay(100)
    if(!existsSync(file)){
      const listed=existsSync(profile)?readdirSync(profile):[]
      const edge=join(profile,'EBWebView')
      const names=existsSync(edge)?readdirSync(edge).slice(0,12):[]
      throw new Error('WebView2 debugging endpoint missing. Exit '+child.exitCode+' profile '+JSON.stringify({listed,names}))
    }
    const port=Number(readFileSync(file,'utf8').split('\n')[0])
    browser=await chromium.connectOverCDP('http://127.0.0.1:'+port)
    const ctx=browser.contexts()[0]
    const p=ctx.pages()[0]||await ctx.waitForEvent('page',{timeout:10000})
    p.setDefaultTimeout(15000)
    const page=key=>p.locator('header a[href="#'+key+'"]').click()
    if(reopen){
      await page('score')
      await p.getByText('Evidence by dimension').first().waitFor()
      assert.equal(await p.locator('.overall strong').innerText(),'70.8 / 100')
      assert.equal(await p.locator('.growthTotal strong').innerText(),'156')
      assert.equal(await p.locator('.credibility strong').innerText(),'81.8%')
      assert.equal(await p.locator('html').getAttribute('data-theme'),'light')
      for(const period of ['weekly','monthly']){
        await page(period)
        await p.getByText(/Cumulative Codex score.*70\.8/).first().waitFor()
      }
      await page('memory')
      await p.getByRole('button',{name:'All records'}).click()
      await p.getByText('Validate in isolation',{exact:true}).first().waitFor()
      console.log(layout,'restart persistence passed: settings, score, reports, card')
      return
    }
    await p.getByText('开始使用 AHP').waitFor()
    assert.ok(p.url().startsWith('https://tauri.localhost/dashboard.html'))
    const channel=()=>p.evaluate(()=>window.__TAURI__.core.invoke('update_channel'))
    assert.deepEqual(await channel(),{version:config.version,channel:storeTest?'store':'local'})
    assert.equal(await p.evaluate(async()=>{
      try{await window.__TAURI__.core.invoke('check_update');return 'unexpected'}catch(error){return String(error)}
    }),'disabled')
    if(layout==='installer'){
      // 7-Zip extraction does not create the NSIS uninstaller. Simulate its
      // presence after startup so this test never checks the live update feed.
      const marker=join(dir,'uninstall.exe')
      writeFileSync(marker,'fixture',{flag:'wx'})
      assert.equal((await channel()).channel,'github')
      assert.equal(await p.evaluate(async()=>{
        try{await window.__TAURI__.core.invoke('install_update',{version:'99.0.0'});return 'unexpected'}
        catch(error){return String(error)}
      }),'stale')
      rmSync(marker)
    }
    console.log(layout,'update channel isolation passed')
    // Capture actual UI with synthetic data at a Store-compatible desktop size.
    if(layout==='store')await p.setViewportSize({width:1600,height:1000})
    await page('weekly')
    await p.getByText('尚未启用本机报告').waitFor()
    assert.ok(!existsSync(join(dataRoot,'data/growth/coach.db')))
    await page('settings')
    await p.locator('.desktopCopy code').nth(1).waitFor()
    if(storeTest)await p.locator('.desktopUpdate').getByText(/由 Microsoft Store 管理更新/).waitFor()
    else assert.equal(await p.locator('.desktopUpdate').count(),0)
    assert.deepEqual(await p.locator('.desktopCopy code').allInnerTexts(),[app(dir),join(dataRoot,'data')])
    if(storeTest)assert.ok(existsSync(join(dataRoot,'data/ahp.db')),'Expected isolated package data')
    await p.getByRole('button',{name:'切换到浅色'}).click()
    await p.getByLabel('Language').selectOption('en-US')
    await p.getByRole('button',{name:'Switch to dark'}).waitFor()
    assert.equal(await p.locator('html').getAttribute('data-theme'),'light')
    await p.getByRole('button',{name:'Switch to dark'}).click()
    await p.getByLabel('Language').selectOption('zh-CN')
    await p.getByText('同意并启用本机报告').click()
    await p.getByText('自动同步关闭',{exact:true}).waitFor()
    if(layout==='store')assert.ok(existsSync(join(dataRoot,'data/growth/coach.db')))
    await page('models')
    await p.getByText('还没有可见的模型统计。').waitFor()
    await p.getByRole('link',{name:'查看模型排行榜'}).click()
    await p.getByText('本机模型排名').waitFor()
    await p.getByText('共享数据',{exact:true}).click()
    await p.getByText('共享模型榜',{exact:true}).waitFor()
    await page('leaderboard')
    await p.getByText('只看榜单',{exact:true}).waitFor()
    await page('score')
    await p.getByText(/尚未同步 Codex 对话/).waitFor()
    assert.equal(await p.getByText('复制评分指令',{exact:true}).count(),0)
    const dialog=action=>run('powershell.exe',['-NoProfile','-NonInteractive','-File',join(desktop,'test-save.ps1'),
      '-AppId',String(child.pid),'-Fixture',dir,'-Action',action],{timeout:45000})
    const native=process.argv.includes('--native-save')&&layout!=='project'
    if(native){
      exportFixture(dir)
      await p.getByText('选择 ChatGPT 文件').click()
      dialog('Open')
      // Capture the clipboard boundary without replacing the user's clipboard.
      await p.evaluate(()=>{navigator.clipboard.writeText=async text=>{window.testRequest=text}})
      await p.getByText('复制评分指令',{exact:true}).click()
      await p.getByText(/已复制，粘贴到 Codex/).waitFor()
      const request=await p.evaluate(()=>window.testRequest)
      assert.ok(request.includes('"'+app(dir)+'"')&&request.includes('sample --desktop-snapshot'))
      assert.ok(request.includes("--chatgpt '"+join(dir,'conversations-test.json').replaceAll("'","''")+"'"))
      await p.getByText('预览完整指令').click()
      assert.equal(await p.locator('.desktopGuide code').innerText(),request)
      if(storeTest)verifyCopiedCommand(dir,request)
      else{
        await p.getByText('取消等待',{exact:true}).click()
        await p.getByText('复制评分指令',{exact:true}).waitFor()
      }
      console.log('Native export selection and scoped ChatGPT request passed')
    }
    const score=storeTest&&native?70.8:seed(dir,fixturePython(dir))
    assert.equal(score,70.8)
    if(!storeTest||!native)await p.getByText('重新读取评分').click()
    await p.getByText('六维行为证据').waitFor()
    assert.equal(await p.locator('.overall strong').innerText(),score+' / 100')
    assert.equal(await p.locator('.growthTotal strong').innerText(),'156')
    assert.equal(await p.locator('.credibility strong').innerText(),'81.8%')
    await p.getByRole('button',{name:'逻辑表现',exact:true}).first().click()
    await p.getByRole('heading',{name:'逻辑表现 · 87.5 分'}).waitFor()
    await p.screenshot({path:join(tools,layout+'-fixture.png'),scale:'css'})
    for(const period of ['weekly','monthly']){
      await page(period)
      await p.getByText('Codex 累计评分 · '+score+' 分').waitFor()
      if(layout==='store')await p.screenshot({path:join(tools,'store-zh-'+period+'.png'),scale:'css'})
      if(native){
        const unit=period==='weekly'?'周报':'月报'
        const name=period==='weekly'?'Weekly':'Monthly'
        await p.getByRole('button',{name:'导出'+unit,exact:true}).click()
        dialog(name)
        const target=join(dir,name+'.md')
        for(let i=0;i<50&&!existsSync(target);i++)await delay(100)
        const md=readFileSync(target,'utf8')
        assert.ok(md.includes('成长积分 156 · 能力表现 '+score+' / 100 · 证据可信度 81.8%'))
        assert.ok(md.includes(unit))
        console.log(name,'native Markdown verified')
      }
    }
    await page('memory')
    await p.locator('input[name=profile]').waitFor()
    await p.screenshot({path:join(tools,layout+'-card.png'),scale:'css'})
    for(const [field,text] of Object.entries({profile:'独立开发者',stack:'Python、TypeScript',preference:'先做原型，再调整细节',collaboration:'结论放在开头，附上验证结果'})){
      await p.locator('input[name='+field+']').fill(text)
    }
    await p.getByRole('button',{name:'保存资料'}).click()
    await p.getByText('已保存，请逐项批准。').waitFor()
    assert.equal(await p.locator('.profileCard .lessonHead button').count(),4)
    await p.evaluate(()=>{navigator.clipboard.writeText=async text=>{window.cardRequest=text}})
    await p.getByRole('button',{name:'复制总结指令'}).click()
    await p.getByRole('button',{name:'取消等待'}).waitFor()
    const cardRequest=await p.evaluate(()=>window.cardRequest)
    assert.ok(cardRequest.startsWith('AHP-CARD ')&&!cardRequest.includes('独立开发者'))
    const reply=JSON.stringify({card:cardRequest.split(' ')[1].split('\n')[0],
      memory:['各项目共用同一套设计规范。'],habits:[{project:'花园',text:'修改浇水计划后，先在测试区域试运行。'}]})
    seedAnswer(dir,cardRequest,reply)
    await p.getByText('新总结已存为待审核，请逐条核对。').waitFor()
    await p.getByRole('button',{name:'刷新',exact:true}).click()
    await p.locator('.summaryRow').last().waitFor()
    assert.equal(await p.locator('.summaryRow').count(),2)
    assert.match(await p.locator('.summaryRow').first().innerText(),/AI · Codex/)
    await p.screenshot({path:join(tools,layout+'-card-filled.png'),scale:'css',fullPage:true})
    await p.getByText('手动导入 AI 回复').click()
    await p.locator('textarea[name=reply]').fill(reply)
    await p.getByRole('button',{name:'导入待审核'}).click()
    await p.getByText('这些内容已在名片中，没有重复添加。').waitFor()
    await p.getByRole('button',{name:'全部记录'}).click()
    p.once('dialog',d=>d.accept())
    await p.getByRole('button',{name:'清空记忆与连接'}).click()
    await p.locator('.noteCard').first().waitFor({state:'detached'})
    await page('settings')
    await p.getByRole('button',{name:'切换到浅色'}).click()
    await p.getByLabel('Language').selectOption('en-US')
    await p.getByRole('button',{name:'Switch to dark'}).waitFor()
    await verifyMemory(p,dir,layout,child.pid)
    for(const [key,label] of [['score','Evidence by dimension'],['weekly','Cumulative Codex score'],
      ['monthly','Cumulative Codex score'],['leaderboard','View only'],['models','No visible model statistics yet.']]){
      await page(key)
      await p.getByText(label).first().waitFor()
      const content=await p.locator('main').innerText()
      assert.doesNotMatch(content.replaceAll(dir,''),/\p{Script=Han}/u)
      assert.equal(await p.locator('html').getAttribute('data-theme'),'light')
      if(key==='weekly'||key==='score')await p.screenshot({path:join(tools,layout+'-'+key+'.png'),scale:'css'})
    }
    await p.getByRole('link',{name:'View model rankings'}).click()
    await p.getByText('My model rankings').waitFor()
    await p.getByRole('button',{name:'Community',exact:true}).click()
    await p.getByRole('button',{name:'View community rankings'}).waitFor()
    assert.doesNotMatch(await p.locator('main').innerText(),/\p{Script=Han}/u)
    const second=spawn(exe,[],{cwd:tools,env,windowsHide:true,stdio:'ignore',timeout:5000})
    assert.equal((await once(second,'exit'))[0],0)
    assert.equal(child.exitCode,null)
    console.log(layout,'passed: consent, score, reports, leaderboards, languages, themes, memory, identity preview, MCP read and revoke, single instance')
  }catch(error){
    console.error('Desktop test failed',error.message)
    throw error
  }finally{
    if(browser)await browser.close().catch(()=>{})
    if(child.exitCode===null){
      ps('$null=(Get-Process -Id '+child.pid+').CloseMainWindow()')
      const timer=setTimeout(()=>child.kill(),10000)
      const [code]=await exit
      clearTimeout(timer)
      assert.equal(code,0)
    }
  }
}

mkdirSync(tools,{recursive:true})
for(const layout of storeTest?['store']:['installer','project']){
  const dir=mkdtempSync(join(tools,'桌面验证 '+(installedTest?'installed':layout)+'-'))
  try{
    let dataRoot=dir
    if(layout==='store'){
      if(!installedTest)unpackStore(dir)
      else assert.ok(process.argv.includes('--native-save'),'Installed test requires --native-save')
      dataRoot=storeProfile(dir)
    }else if(layout==='installer'&&existsSync(sevenZip)){
      run(sevenZip,['x',installer,'-o'+dir,'-y'])
    }else{
      const payload=join(desktop,'src-tauri/payload')
      assert.ok(!existsSync(join(payload,'data')))
      copy(payload,dir)
      copy(binary,join(dir,'AHP.exe'))
      if(layout==='project'){
        copy(join(desktop,'dist/runtime'),join(dir,'desktop/dist/runtime'))
        copy(join(desktop,'prepare.py'),join(dir,'desktop/prepare.py'))
      }else console.log('7-Zip unavailable, checking staged files only')
    }
    assert.ok(!existsSync(join(dir,'data')))
    assert.ok(!existsSync(join(dir,'extension')))
    assert.ok(existsSync(join(app(dir),'.agents/skills/ahp-report/SKILL.md')))
    assert.ok(existsSync(join(app(dir),'THIRD-PARTY.txt')))
    await exercise(dir,layout,dataRoot)
    await exercise(dir,layout,dataRoot,true)
    if(layout==='store')assert.ok(!existsSync(join(dir,'data')))
  }finally{
    if(dirname(realpathSync(dir))===resolve(realpathSync(tools))){
      for(let attempt=0;;attempt++){
        try{rmSync(dir,{recursive:true,force:true});break}
        catch(e){
          if(attempt>=20||!['EBUSY','ENOTEMPTY','EPERM'].includes(e.code))throw e
          await delay(500)
        }
      }
    }
  }
}
