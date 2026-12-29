import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {Miniflare,convertV4MiniflareOptions} from 'miniflare'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import worker from './worker.mjs'

test('isolated Worker and D1 lifecycle', async t => {
  const mf = new Miniflare(convertV4MiniflareOptions({modules: true, scriptPath: 'worker.mjs',
    compatibilityDate: '2026-05-01', d1Databases: ['DB'], host: '127.0.0.1',
    ratelimits:Object.fromEntries(JSON.parse(readFileSync('wrangler.json')).ratelimits.map(({name,...config})=>[name,config]))}))
  t.after(() => mf.dispose())
  const db = await mf.getD1Database('DB')
  const schema = readFileSync('migrations/0001_scores.sql', 'utf8')
  for (const sql of schema.trim().split(/\n\n/)) await db.prepare(sql).run()
  const migration = readFileSync('migrations/0002_models.sql', 'utf8')
  for (const sql of migration.trim().split(/\n\n/)) await db.prepare(sql).run()
  const url = new URL('/v1/leaderboard', await mf.ready)
  const a = 'a'.repeat(64), b = 'b'.repeat(64)
  async function call(method, token, body, status=200) {
    const r = await fetch(url,{method,body:JSON.stringify(body),
      headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})}})
    assert.equal(r.status,status)
    assert.equal(r.headers.get('cache-control'),'no-store')
    return r.json()
  }
  await call('PUT',null,{points:1},401)
  await call('DELETE','invalid',undefined,401)
  await call('POST',a,{},405)
  for (const points of [-1,1001,null,0.1,true,'500']) await call('PUT',a,{points},422)
  await call('PUT',a,{points:100,text:'private'},422)
  await call('PUT',a,{text:'x'.repeat(140)},413)
  assert.equal((await call('GET')).counts.reduce((s,n)=>s+n),0)
  for (const token of [a,a,b]) assert.equal((await call('PUT',token,{points:600})).mine,600)
  const visible=await call('GET')
  assert.equal(visible.counts[600],2)
  assert.equal(visible.mine,null)
  assert.equal(visible.counts.length,1001)
  assert.deepEqual(Object.keys(visible).sort(),['counts','mine'])
  assert.equal((await call('PUT',a,{points:1000})).counts[600],1)
  assert.equal((await call('PUT',b,{points:0})).mine,0)
  assert.equal((await call('GET',a)).mine,1000)
  assert.equal((await db.prepare('SELECT count(*) n FROM participants WHERE member=?').bind(a).first()).n,0)
  const python = process.env.AHP_PYTHON || (process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python')
  const client=spawn(python,['-c',`import sys,leaderboard
url=sys.argv[1]
me='c'*64
assert leaderboard.exchange(url,'view',None,None)['total']==2
data=leaderboard.exchange(url,'publish',me,725)
assert data['mine']==dict(score=72.5,rank=2,top=66.67,tied=1),data
assert leaderboard.exchange(url,'leave',me,None) is None`,url.origin],{cwd:'../backend',stdio:'inherit'})
  assert.equal((await once(client,'exit'))[0],0)
  url.pathname='/v1/models'
  const row = {model:'gpt-5.4',first:10,solved:6,checked:12,errors:3,timed:14,ms:28000}
  const submit=(token,rows,status)=>call('PUT',token,{rows},status)
  await submit(a,[{...row,extra:'not allowed'}],422)
  await submit(a,[{...row,solved:11}],422)
  await submit(a,[row,row],422)
  await submit(a,[{...row,model:'private-alias'}],422)
  for(const token of [a,a,b])await submit(token,[row])
  assert.deepEqual(await call('GET'),{rows:[{...row,first:20,solved:12,checked:24,errors:6,timed:28,ms:56000,contributors:2}]})
  await submit(a,[{...row,model:'gpt-6'}])
  assert.equal((await call('GET')).rows.length,2)
  await call('DELETE',a)
  assert.deepEqual(await call('GET'),{rows:[{...row,contributors:1}]})
  await call('DELETE',b)
  assert.deepEqual(await call('GET'),{rows:[]})
  url.pathname='/v1/leaderboard'
  assert.equal((await call('GET',a)).mine,1000)
  for (const token of [a,a,b]) assert.deepEqual(await call('DELETE',token),{removed:true})
  assert.equal((await call('GET')).counts.reduce((s,n)=>s+n),0)
})

test('limits stop the request before storage and missing bindings fail closed',async()=>{
  const denied={limit:async()=>({success:false})}
  for(const method of ['GET','PUT','DELETE']){
    const req=new Request('https://example.test/v1/models',{method})
    const r=await worker.fetch(req,{READ_LIMIT:denied,WRITE_LIMIT:denied})
    assert.equal(r.status,429)
    assert.equal(r.headers.get('retry-after'),'60')
    assert.equal(r.headers.get('x-content-type-options'),'nosniff')
    assert.equal((await worker.fetch(req,{})).status,503)
  }
})

test('model requests fail closed with malformed bindings and invalid transport',async()=>{
  for(const decision of [null,{}, {success:'true'}]){
    const READ_LIMIT={limit:async()=>decision}
    assert.equal((await worker.fetch(new Request('https://example.test/v1/models'),{READ_LIMIT})).status,503)
  }
  const url='https://example.test/v1/models'
  const init={method:'PUT',headers:{Authorization:'Bearer '+'d'.repeat(64),'Content-Type':'application/json'}}
  const WRITE_LIMIT={limit:async()=>({success:true})}
  const send=(body,headers={})=>worker.fetch(new Request(url,{...init,body,headers:{...init.headers,...headers}}),{WRITE_LIMIT})
  assert.equal((await send(' '.repeat(4097))).status,413)
  assert.equal((await send('{}',{'Content-Encoding':'gzip'})).status,415)
  assert.equal((await send(new Uint8Array([0xff]))).status,422)
  assert.equal((await worker.fetch(new Request(url+'?q=1'),{})).status,404)
  assert.equal((await worker.fetch(new Request('http://example.test/v1/models'),{})).status,403)
})
