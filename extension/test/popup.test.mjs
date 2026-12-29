import {createHash} from 'node:crypto'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {execFileSync,spawn} from 'node:child_process'
import {chromium} from 'playwright'
import {once} from 'node:events'
import {build} from 'vite'

for(const synthetic of [false,true])test(synthetic?'MV3 offline task lifecycle':'MV3 popup connects to FastAPI and detects shutdown', {timeout:30000}, async t=>{
  const dir = resolve('dist')
  const manifest = JSON.parse(readFileSync('dist/manifest.json','utf8'))
  assert.deepEqual(manifest.host_permissions,['http://127.0.0.1/*'])
  assert.equal(manifest.manifest_version,3)
  assert.deepEqual(manifest.optional_host_permissions,['https://chatgpt.com/*'])
  assert.equal(manifest.content_scripts,undefined)
  assert.equal(manifest.permissions,undefined)
  assert.deepEqual(manifest.optional_permissions,['scripting'])
  const ctx = await chromium.launchPersistentContext('', {
    channel:process.env.AHP_BROWSER || 'chromium', headless:true,
    ignoreDefaultArgs:['--disable-extensions'],
    args:['--disable-extensions-except='+dir,'--load-extension='+dir]
  })
  t.after(()=>ctx.close())
  const page = await ctx.newPage()
  page.setDefaultTimeout(6000)
  const id = createHash('sha256').update(dir,process.platform==='win32'?'utf16le':'utf8')
    .digest('hex').slice(0,32).replace(/./g,x=>String.fromCharCode(97+parseInt(x,16)))
  const temp = mkdtempSync(resolve(tmpdir(),'ahp-'))
  let service
  t.after(async()=>{
    if(service?.pid&&service.exitCode===null&&service.signalCode===null){
      const stopped=once(service,'close')
      service.kill()
      await stopped
    }
    rmSync(temp,{recursive:true,force:true,maxRetries:8,retryDelay:150})
  })
  if(!synthetic)execFileSync(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python',
    ['test_report_view.py',resolve(temp,'fixture.db')],{cwd:'../backend'})
  const backend = spawn(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python',
    synthetic?['test_workflow.py',resolve(temp,'test.db')]:['test_coach_server.py',temp], {cwd:'../backend'})
  service=backend
  const endpoint = await new Promise((ok,fail)=>{
    backend.on('error',fail)
    backend.once('exit',()=>fail(Error('Server exited before startup')))
    backend.stderr.on('data',chunk=>{
      const match = String(chunk).match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
      if (match) ok(match[1])
    })
  })
  const config = JSON.parse(readFileSync('../config/local.json','utf8'))
  await page.route('http://127.0.0.1:'+config.port+'/**', route=>{
    const url = new URL(route.request().url())
    return route.continue({url:endpoint+url.pathname+url.search})
  })
  await page.goto('chrome-extension://'+id+'/index.html')
  await page.getByText('已连接',{exact:true}).waitFor()
  assert.equal(await page.evaluate(()=>chrome.permissions.contains({origins:['https://chatgpt.com/*']})),false)
  assert.deepEqual(await page.locator('nav a').allTextContents(),['我的评分','模型表现','排行榜','周报','月报','个人名片'])
  const models = await page.getByRole('link',{name:'模型表现'}).getAttribute('href')
  if(synthetic){
    const metric={turns:13,timed:12,seconds:4.5,checked:11,errors:1,errorRate:9.1,
      first:10,solved:8,firstRate:80,pending:1,partial:1,unclear:0}
    await page.route('**/local/models',route=>route.fulfill({json:{
      status:'ok',threads:1,skipped:2,scanned:'2026-02-01T00:00:00Z',stale:0,
      total:metric,rows:[{model:'fixture',effort:'high',...metric},
        {model:'small',effort:'low',...metric,checked:0,errors:0,errorRate:null}]
    }}))
  }
  await page.goto('chrome-extension://'+id+'/'+models)
  await page.getByRole('heading',{name:'模型表现',exact:true}).waitFor()
  if(synthetic){
    await page.locator('tbody').getByText('9.1%').waitFor()
    assert.equal(await page.locator('tbody tr').count(),2)
    await page.getByLabel('筛选模型').selectOption('small')
    assert.equal(await page.locator('tbody tr').count(),1)
    await page.locator('tbody').getByText('无样本').waitFor()
    await page.getByLabel('筛选模型').selectOption('')
    await page.getByLabel('两项分母均 ≥ 10').check()
    assert.equal(await page.locator('tbody tr').count(),1)
    await page.setViewportSize({width:390,height:844})
    assert.equal(await page.evaluate(()=>document.body.scrollWidth),390)
    await page.setViewportSize({width:1280,height:800})
  }else await page.getByText(/请先启用本机报告|还没有可见的模型统计/).waitFor()
  await page.goto('chrome-extension://'+id+'/index.html')
  assert.equal(await page.getByRole('button',{name:'授权访问 ChatGPT 站点'}).count(),0)
  const dashboard = await page.getByRole('link',{name:'我的评分'}).getAttribute('href')
  await page.goto('chrome-extension://'+id+'/'+dashboard)
  await page.getByRole('heading',{name:'六维画像'}).waitFor()
  await page.locator('.legacyCheck summary').click()
  if(synthetic){
    await page.getByText(/合成样本测试 · 准备就绪/).waitFor()
    const start=page.getByRole('button',{name:'开始分析'})
    await start.click()
    await page.getByRole('button',{name:'取消分析'}).click()
    await page.getByText(/合成样本测试 · 已取消/).waitFor()
    assert.equal(await page.getByLabel('报告版本').count(),0)
    await start.click()
    await page.getByText(/已核验 [1-9]/).waitFor()
    await page.getByText(/合成样本测试 · 分析完成/).waitFor()
    await page.getByLabel('报告版本').waitFor()
    await page.getByText(/离线合成样本（未调用 GPT）/).waitFor()
    assert.equal(await page.getByLabel('报告版本').locator('option').count(),1)
    await page.locator('.chapter').first().getByText(/仅供流程自动化测试/).first().waitFor()
    const stopped=once(backend,'exit')
    backend.kill()
    await stopped
    return
  }
  assert.equal(await page.getByRole('button',{name:'开始分析'}).count(),0)
  await page.getByRole('heading',{name:'旧版已保存报告'}).waitFor()
  assert.equal(await page.getByText('核验本地数据').isDisabled(),true)
  assert.equal(await page.locator('input[type=file],.previewOptions').count(),0)
  await page.getByText('如何更新 Codex 抽样评分').waitFor()
  const versions = page.getByLabel('报告版本')
  await versions.waitFor()
  assert.equal(await versions.locator('option').count(),2)
  assert.equal(await page.locator('.grid svg circle').count(),5)
  if(process.env.AHP_SCORE_CAPTURE)await page.screenshot({path:process.env.AHP_SCORE_CAPTURE})
  await page.locator('.method summary').click()
  await page.getByText(/版本 recurrence-2.0/).waitFor()
  await page.locator('.method summary').click()
  await page.locator('dd summary').first().click()
  await page.locator('dd blockquote').first().waitFor()
  await page.locator('.reading').getByText(/有 3 次移除后/).waitFor()
  await page.getByRole('button',{name:'金融素养',exact:true}).click()
  await page.locator('.reading h2').getByText(/证据不足/).waitFor()
  await page.getByRole('button',{name:'认知行为',exact:true}).click()
  await page.getByText('金融素养 · 证据不足',{exact:true}).waitFor()
  const first=await page.locator('.chapter h3').first().innerText()
  await versions.selectOption('1')
  await page.locator('.reading h2').getByText(/0 分/).waitFor()
  assert.notEqual(first,await page.locator('.chapter h3').first().innerText())
  assert.equal(await page.locator('.scoreHistory svg circle').count(),2)
  assert.equal(await page.locator('#clarify,.weekGrid,.anchors,.traits,.branches,.coach6').count(),0)
  await page.getByText('评分证据 · 3 条').first().click()
  await page.locator('.chapter blockquote small').first().waitFor()
  await page.setViewportSize({width:390,height:844})
  await page.getByRole('button',{name:'人格与心理'}).click()
  assert.equal(await page.locator('dt').count(),7)
  assert.equal(await page.evaluate(()=>document.body.scrollWidth),390)
  await page.goto('chrome-extension://'+id+'/index.html')
  await page.getByText('已连接',{exact:true}).waitFor()
  const stopped = once(backend,'exit')
  backend.kill()
  await stopped
  await page.getByRole('button',{name:'重新检测'}).click()
  await page.getByText('无法连接',{exact:true}).waitFor()
})

test('settings let existing users revoke the optional site permission without requesting new access', async t=>{
  const browser = await chromium.launch({channel:process.env.AHP_BROWSER || 'chromium'})
  t.after(()=>browser.close())
  const page = await browser.newPage()
  page.setDefaultTimeout(4000)
  await page.addInitScript(()=>{
    let granted=true
    const event={addListener(){},removeListener(){}}
    const check=p=>JSON.stringify(p)===JSON.stringify({origins:['https://chatgpt.com/*']})
    Object.assign(window.chrome,{
      permissions:{
        contains:async p=>check(p)&&granted,
        request:async()=>{throw Error('unexpected grant')},
        remove:async p=>{if(!check({origins:p.origins})||p.permissions?.[0]!=='scripting')return false;granted=false;return true},
        onAdded:event,onRemoved:event
      },
      tabs:{query:async p=>granted&&p.url==='https://chatgpt.com/*'?[{}]:[]}
    })
  })
  await page.route('http://127.0.0.1/**',r=>r.abort())
  await page.route('http://localhost/**',r=>r.fulfill({path:resolve('dist',new URL(r.request().url()).pathname.slice(1))}))
  await page.goto('http://localhost/dashboard.html#settings')
  await page.getByText(/当前已授权访问/).waitFor()
  await page.getByRole('button',{name:'撤销站点权限'}).click()
  await page.getByText(/当前未授权/).waitFor()
  assert.equal(await page.getByRole('button',{name:'授权访问 ChatGPT 站点'}).count(),0)
  assert.equal(await page.getByText('打开 ChatGPT').count(),0)
})




test('homepage probe returns flags only and refuses conversations and other origins',async t=>{
  const {checkHome}=await import('../src/checkHome.ts')
  const browser=await chromium.launch({channel:process.env.AHP_BROWSER || 'chromium'})
  t.after(()=>browser.close())
  const page=await browser.newPage()
  await page.route('**/*',r=>r.fulfill({contentType:'text/html',body:
    '<button hidden data-testid="profile-button"></button><nav><a href="/c/example">private</a><button aria-label="Search chats">search</button></nav><button data-testid="profile-button">account</button>'}))
  for (const url of ['https://example.org/','https://chatgpt.com/c/example']){
    await page.goto(url)
    assert.equal(await page.evaluate(checkHome),null)
  }
  await page.goto('https://chatgpt.com/?fixture=1')
  assert.deepEqual(await page.evaluate(checkHome),{login:false,profile:true,history:true,search:true})
  await page.setContent('<button data-testid="login-button">Login</button><nav hidden><a href="/c/example">private</a></nav>')
  assert.deepEqual(await page.evaluate(checkHome),{login:true,profile:false,history:false,search:false})
})

test('previously exported standalone reports retain their local answers and review tools',async t=>{
  const temp=mkdtempSync(resolve(tmpdir(),'ahp-archive-'))
  t.after(()=>rmSync(temp,{recursive:true,force:true,maxRetries:8,retryDelay:150}))
  const payload=execFileSync(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python',
    ['-X','utf8','-c',`
import json,sys
from pathlib import Path
from test_report_view import seed
import export_review,local_review
export_review.DATA=local_review.DATA=Path(sys.argv[1])
seed(export_review.DATA/"ahp.db")
print(json.dumps(export_review.export("ChatGPT")))
`,temp],{cwd:'../backend',encoding:'utf8'})
  const result=await build({configFile:false,logLevel:'error',define:{__API__:'""','process.env.NODE_ENV':'"production"'},
    build:{write:false,lib:{entry:'src/standalone.tsx',name:'AHP',formats:['iife']}}})
  const files=[result].flat().flatMap(x=>x.output)
  const browser=await chromium.launch({channel:process.env.AHP_BROWSER||'chromium'})
  t.after(()=>browser.close())
  const page=await browser.newPage()
  page.setDefaultTimeout(5000)
  await page.route('**/*',r=>r.fulfill({contentType:'text/html; charset=utf-8',body:
    '<style>'+files.find(f=>f.fileName.endsWith('.css')).source+'</style><div id="root"></div>'+
    '<script type="application/json" id="review">'+payload+'</script><script src="/archive.js"></script>'}))
  await page.route('http://localhost/archive.js',r=>r.fulfill({contentType:'text/javascript; charset=utf-8',
    body:files.find(f=>f.type==='chunk').code}))
  await page.goto('http://localhost/')
  const versions=page.getByLabel('报告版本')
  const follow=page.locator('#clarify')
  await follow.getByText('开始回答').click()
  await follow.locator('textarea').fill('合成自述')
  assert.equal(await page.evaluate(()=>JSON.stringify(localStorage).includes('合成自述')),false)
  await follow.getByText('下一题',{exact:true}).click()
  await follow.getByText('跳过此题',{exact:true}).click()
  await follow.getByText('保存到本机').click()
  await page.reload()
  await follow.getByText('合成自述',{exact:true}).waitFor()
  await versions.selectOption('1')
  await follow.getByText('开始回答').waitFor()
  await versions.selectOption('0')
  await follow.getByText('清除回答',{exact:true}).click()
  await follow.getByText('确认清除本报告回答').click()
  assert.equal(await page.evaluate(()=>JSON.stringify(localStorage).includes('合成自述')),false)
  assert.equal(await page.locator('#papers4 a').count(),5)
  const week=page.locator('.weekGrid button').first()
  await week.click()
  await page.reload()
  await page.locator('.weekGrid .checked').waitFor()
  await versions.selectOption('1')
  assert.equal(await page.locator('.weekGrid .checked').count(),0)
  await versions.selectOption('0')
  await page.locator('.weekGrid .checked').waitFor()
  await week.click()
  assert.equal(await page.locator('.weekGrid .checked').count(),0)
  assert.equal(await page.locator('.grid svg circle').count(),5)
  assert.equal(await page.locator('.traits summary').count(),5)
  const anchors=page.locator('.anchors')
  await anchors.getByText(/3 个会话 · 3\/3 段去重引文/).waitFor()
  await anchors.getByRole('button',{name:'独立解决问题'}).click()
  await anchors.getByText(/缺少本人独立完成/).waitFor()
  assert.equal(await anchors.locator('.anchorRefs blockquote').count(),3)
  await anchors.getByRole('button',{name:'论证完整性'}).click()
  await anchors.getByText(/没有达到首档/).waitFor()
  await anchors.getByRole('button',{name:'跨场景一致性'}).click()
  await anchors.getByText('可重复',{exact:true}).waitFor()
  await anchors.locator('.calibration summary').click()
  await anchors.getByRole('button',{name:'至少 4 个会话'}).click()
  await anchors.getByText(/动作共 0 类/).waitFor()
  assert.equal(await page.locator('.branches summary').count(),2)
})
