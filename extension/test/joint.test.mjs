import {test} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {build} from 'vite'
import {chromium} from 'playwright'
import {resolve} from 'node:path'

// Exercise the actual Python projection and React report with invented text only.
test('combined report keeps temporary self-reports separate from scored evidence',async t=>{
  const payload=execFileSync(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python',
    ['-X','utf8','-c',`
from test_unified import entry,assess,combine
from dimensions import DIMENSIONS
import json
def review(s):
    rows=[entry(s,i,side="N") for i in range(1,5)]
    return assess(dict(created="2026-01-01",rubric="test",dimensions={"知识结构":dict(evidence=rows)}))
bodies={s+str(i):s+str(i) for s in "GC" for i in range(1,5)}
report=combine([review("ChatGPT"),review("Codex")],bodies,{},
               dict(g=4,c=4,sample=4,unique=8,reviewed=8,overlap=0,periods={}))
print(json.dumps(dict(source="Test",dimensions={k:v.indicators for k,v in DIMENSIONS.items()},items=[report])))
`],{cwd:'../backend',encoding:'utf8'})
  const result=await build({configFile:false,logLevel:'error',define:{'process.env.NODE_ENV':'"production"',__API__:'""'},
    build:{write:false,lib:{entry:'src/standalone.tsx',name:'AHP',formats:['iife']}}})
  const files=[result].flat().flatMap(x=>x.output)
  const browser=await chromium.launch({channel:process.env.AHP_BROWSER||'chromium'})
  t.after(()=>browser.close())
  // Feed the same pair to the shipped score page, including old workspace URLs.
  const dashboard=await browser.newPage({viewport:{width:390,height:844}})
  dashboard.setDefaultTimeout(5000)
  const {dimensions,items:reports}=JSON.parse(payload)
  await dashboard.route('**/*',r=>{
    const url=new URL(r.request().url())
    if(url.hostname==='localhost')return r.fulfill({path:resolve('dist',url.pathname.slice(1))})
    if(url.pathname.endsWith('/local/summary'))return r.fulfill({json:{chatgpt:{
      dimensions,distribution:[],codexReview:true,jointReview:true}}})
    if(url.pathname.endsWith('/local/reports')&&r.request().headers()['x-ahp']==='unified-reports')
      return r.fulfill({json:reports})
    return r.abort()
  })
  await dashboard.goto('http://localhost/dashboard.html?workspace=1#practice')
  await dashboard.locator('.scoreBanner').waitFor()
  assert.equal(await dashboard.locator('.scoreBanner strong').first().textContent(),reports[0].joint.overall.score+' / 100')
  assert.equal(await dashboard.locator('.scoreBanner strong').nth(1).textContent(),reports[0].joint.confidence.level)
  assert.equal(await dashboard.locator('.coach6,.ask5,#type5,#clarify,.weekGrid').count(),0)
  assert.equal(await dashboard.evaluate(()=>document.documentElement.scrollWidth),390)
  const page=await browser.newPage({offline:true,viewport:{width:390,height:844}})
  page.setDefaultTimeout(3500)
  await page.setContent('<div id="root"></div><script type="application/json" id="review">'+payload+'</script>')
  await page.addStyleTag({content:files.find(f=>f.fileName.endsWith('.css')).source})
  await page.addScriptTag({content:files.find(f=>f.type==='chunk').code})
  assert.equal(await page.locator('#type5 .jointHead b').innerText(),'?N??')
  const metrics=await page.locator('.summaryMetrics b').allTextContents()
  assert.equal(metrics.length,2)
  assert.equal(metrics[1],'低')
  assert.equal(await page.locator('.hero51 b').nth(1).textContent(),metrics[1])
  assert.equal(await page.locator('.hero51 b').first().textContent(),metrics[0])
  assert.deepEqual(await page.locator('.compare5 > :last-child').allTextContents(),
    ['置信度','不足','不足','低','不足','不足','不足'])
  const original=await page.locator('.compare5').allTextContents()
  await page.locator('.ask5 summary').click()
  const questions=page.locator('.ask5 section')
  assert.equal(await questions.count(),13)
  const items=await questions.all()
  await items[0].locator('button').first().click()
  assert.match(await page.locator('.result5 b').innerText(),/待|\?N\?\?/)
  await items[1].locator('button').first().click()
  assert.match(await page.locator('.result5').innerText(),/情境不同/)
  for(const [i,q] of items.entries())if(i!==0)await q.locator('button').nth(i%2).click()
  assert.equal(await page.locator('.hero51 b').last().innerText(),'ENTJ')
  assert.equal(await page.locator('.item51 span').first().innerText(),'已选 A')
  await page.emulateMedia({media:'print'})
  assert.equal(await page.locator('.coverRadar').isVisible(),true)
  assert.equal(await page.locator('.coverRadar circle').count(),1)
  assert.equal(await page.locator('.chapter').first().isVisible(),false)
  await page.emulateMedia({media:'screen'})
  assert.match(await page.locator('.result5 b').innerText(),/ENTJ/)
  assert.deepEqual(await page.locator('.compare5').allTextContents(),original)
  assert.deepEqual(await page.locator('.summaryMetrics b').allTextContents(),metrics)
  await page.locator('.clear5').click()
  assert.match(await page.locator('.result5 b').innerText(),/\?N\?\?/)
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390)
  assert.equal(await page.locator('.paper>section').count(),6)
  assert.equal(await page.locator('.hero51 b').last().innerText(),'?N??')
  assert.doesNotMatch(await page.locator('.paper').textContent(),/合成/)

  const quiz=await browser.newPage({offline:true,viewport:{width:390,height:844}})
  quiz.setDefaultTimeout(3000)
  const {questions:prompts,preferences}=JSON.parse(payload).items[0].joint
  const minimal={source:'Quiz',questions:prompts,preferences:{pattern:preferences.pattern,
    axes:preferences.axes.map(({pair,name,terms,lead})=>({pair,name,terms,lead}))}}
  await quiz.setContent('<div id="root"></div><script type="application/json" id="review">'+JSON.stringify(minimal)+'</script>')
  await quiz.addStyleTag({content:files.find(f=>f.fileName.endsWith('.css')).source})
  await quiz.addScriptTag({content:files.find(f=>f.type==='chunk').code})
  const code=quiz.locator('.quizCode strong')
  assert.equal(await code.innerText(),'?N??')
  for(let i=0;i<prompts.length;i++)await quiz.locator('.quizOption').nth(i%2).click()
  assert.equal(await code.innerText(),'ENTJ')
  await quiz.locator('nav button').nth(1).click()
  await quiz.locator('.quizOption').first().click()
  assert.equal(await code.innerText(),'?NTJ')
  await quiz.getByText('清除回答').click()
  assert.equal(await code.innerText(),'?N??')
})
