import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'

// Offline contract experiment only. No page access or persistent data.
function scan(source, previous = new Map()) {
  const next = new Map(previous)
  const changes = []
  const visited = new Set()
  for (const page of source.pages) {
    if (!source.allowed()) throw Error('unauthorized')
    if (visited.has(page.cursor)) throw Error('repeated cursor')
    visited.add(page.cursor)
    for (const message of page.messages) {
      if (message.role !== 'user') continue
      const ids = [source.account, message.chat, message.id]
      if (!ids.every(id=>typeof id==='string' && id.trim())) throw Error('missing id')
      const key = JSON.stringify(ids)
      const hash = createHash('sha256').update(message.text).digest('hex')
      if (next.get(key) === hash) continue
      next.set(key,hash)
      changes.push({...message,hash})
    }
  }
  return {next,changes,coverage:'unknown'}
}

const m = {chat:'a',id:'1',role:'user',text:'fixture'}
const sample = {account:'one',allowed:()=>true,pages:[
  {cursor:1,messages:[m,{...m,role:'assistant',id:'2'}]},
  {cursor:2,messages:[m,{...m,chat:'b'}]}
]}
test('offline overlap, roles, incremental edits and account isolation',()=>{
  const {next,changes,coverage} = scan(sample)
  assert.deepEqual(changes.map(x=>x.chat),['a','b'])
  assert.equal(coverage,'unknown')
  assert.equal(scan(sample,next).changes.length,0)
  assert.equal(scan({...sample,account:'two'},next).changes.length,2)
  const edited = structuredClone(sample.pages)
  edited[1].messages[1].text='updated'
  assert.equal(scan({...sample,pages:edited},next).changes.length,1)
})
test('offline revoked consent, cursor loop and missing ID fail without commit',()=>{
  const previous = new Map()
  let calls=0
  assert.throws(()=>scan({...sample,allowed:()=>++calls===1},previous),/unauthorized/)
  assert.equal(previous.size,0)
  assert.throws(()=>scan({...sample,pages:[...sample.pages,...sample.pages]}),/cursor/)
  assert.throws(()=>scan({...sample,account:''}),/missing id/)
})
