const reply = (body, status = 200) => Response.json(body, {
  status, headers: {'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
    'Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'",
    'Cross-Origin-Resource-Policy':'same-origin', 'Referrer-Policy':'no-referrer',...(status===429?{'Retry-After':'60'}:{})}
})

async function submission(request, models) {
  const max=models?4096:128
  if(Number(request.headers.get('Content-Length'))>max)return reply({error:'Too large'},413)
  if(request.headers.has('Content-Encoding')||
     request.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase()!=='application/json')
    return reply({error:'JSON required'},415)
  const reader = request.body?.getReader()
  if (!reader) return reply({error: 'Missing body'}, 422)
  const bytes = new Uint8Array(max)
  let length = 0
  for (;;) {
    const {done, value} = await reader.read()
    if (done) break
    if (length + value.length > bytes.length) {
      await reader.cancel()
      return reply({error: 'Too large'}, 413)
    }
    bytes.set(value, length)
    length += value.length
  }
  let data
  try {
    data = JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(0, length)))
  } catch {
    return reply({error: 'Invalid JSON'}, 422)
  }
  if(models){
    const rows=data?.rows
    if(!Array.isArray(rows)||Object.keys(data).length!==1||!rows.length||rows.length>16)
      return reply({error:'Invalid rows'},422)
    const seen=new Set()
    for(const row of rows){
      const {model,first,solved,checked,errors,timed,ms}=row??{}
      if(typeof model!=='string'||!/^(?:gpt-[4-9](?:\.[0-9])?o?|o[1-9]|codex)(?:-codex)?(?:-mini|-nano|-max|-pro|-spark)?$/.test(model)||
         seen.has(model)||Object.keys(row).length!==7||
         ![first,solved,checked,errors,timed].every(n=>Number.isInteger(n)&&n>=0&&n<=10000)||
         !Number.isSafeInteger(ms)||ms<0||ms>timed*86400000||solved>first||
         solved+errors>checked||!(first||checked||timed))return reply({error:'Invalid model totals'},422)
      seen.add(model)
    }
    return rows
  }
  if (!Number.isInteger(data?.points) || data.points < 0 || data.points > 1000 ||
      Object.keys(data).length !== 1) return reply({error: 'Invalid points'}, 422)
  return data.points
}

async function modelsBoard(request,DB,member){
  const queries=[]
  if(request.method!=='GET'){
    const remove=()=>DB.prepare('DELETE FROM model_entries WHERE member=?').bind(member)
    if(request.method==='DELETE'){
      await remove().run()
      return reply({removed:true})
    }
    const rows=await submission(request,true)
    if(rows instanceof Response)return rows
    queries.push(remove())
    for(const r of rows)queries.push(DB.prepare(
      'INSERT INTO model_entries(member,model,first_n,solved,checked,errors,timed,ms) VALUES(?,?,?,?,?,?,?,?)'
    ).bind(member,r.model,r.first,r.solved,r.checked,r.errors,r.timed,r.ms))
  }
  queries.push(DB.prepare('SELECT model,contributors,first_n AS first,solved,checked,errors,timed,ms FROM model_totals ORDER BY contributors DESC,model LIMIT 128'))
  const result=await DB.batch(queries)
  return reply({rows:result.at(-1).results})
}

export default {
  async fetch(request, {DB,READ_LIMIT,WRITE_LIMIT}) {
    const url = new URL(request.url)
    const models=url.pathname==='/v1/models'
    if ((!models&&url.pathname !== '/v1/leaderboard') || url.search) return reply({error: 'Not found'}, 404)
    if(url.protocol!=='https:'&&!['127.0.0.1','localhost'].includes(url.hostname))
      return reply({error:'HTTPS required'},403)
    const method = request.method
    if (!['GET', 'PUT', 'DELETE'].includes(method)) return reply({error: 'Method not allowed'}, 405)
    if(method!=='PUT'&&request.body)return reply({error:'Unexpected body'},400)
    try{
      const limit=method==='GET'?READ_LIMIT:WRITE_LIMIT
      const key=request.headers.get('CF-Connecting-IP')||'unknown'
      const decision=await limit.limit({key})
      if(typeof decision?.success!=='boolean')return reply({error:'Unavailable'},503)
      if(!decision.success)return reply({error:'Rate limited'},429)
    }catch{return reply({error:'Unavailable'},503)}
    const auth = request.headers.get('Authorization')
    let member = null
    if (auth !== null || method !== 'GET') {
      if (!/^Bearer [0-9a-f]{64}$/.test(auth)) return reply({error: 'Credential required'}, 401)
      const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode((models?'models:':'')+auth.slice(7)))
      member = Array.from(new Uint8Array(digest), v => v.toString(16).padStart(2, '0')).join('')
    }
    try {
      if(models)return await modelsBoard(request,DB,member)
      if (method === 'DELETE') {
        await DB.prepare('DELETE FROM participants WHERE member = ?').bind(member).run()
        return reply({removed: true})
      }
      const queries = []
      if (method === 'PUT') {
        const points = await submission(request,false)
        if (points instanceof Response) return points
        queries.push(DB.prepare(`INSERT INTO participants VALUES (?, ?)
          ON CONFLICT(member) DO UPDATE SET points = excluded.points
          WHERE participants.points <> excluded.points`).bind(member, points))
      }
      if (member) queries.push(DB.prepare('SELECT points FROM participants WHERE member = ?').bind(member))
      queries.push(DB.prepare('SELECT points, n FROM buckets WHERE n > 0'))
      const results = await DB.batch(queries)
      const counts = Array(1001).fill(0)
      for (const row of results.at(-1).results) counts[row.points] = row.n
      return reply({counts, mine: member ? results.at(-2).results[0]?.points ?? null : null})
    } catch {
      return reply({error: 'Leaderboard unavailable'}, 503)
    }
  }
}
