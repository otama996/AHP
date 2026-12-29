import {useEffect,useRef,useState} from 'react'
import {desktop,desktopRequest} from './desktop'

declare const __API__:string
type Evidence={domains?:string[],month?:string,chat:number|string,item:number|string,indicator:string,direction:string,quote:string,revision:number,start:number,end:number}
type Row={n:number,points:number|null,yes:number,no:number,mixed:number}
type Strength={index:number|null,n:number,covered:number,level:string,sensitivity:{low:number|null,high:number|null,lost:number},rows:Record<string,Row>}
export type Metric={parts?:Record<string,Strength>,strength:Strength,score:number|null,confidence:string,conversations:number,covered:number,indicators:number,conflicts:number,evidence:Evidence[]}
type Observation={dimension:string,indicator:string,direction:string,observation:string,evidence:{quote:string}[]}
export type Report={joint?:import('./Joint').JointData,followup?:import('./Clarify').Followup,portrait?:import('./Portrait').Overview,behavior?:import('./Behavior').BehaviorData,method:string,source?:string,sample?:number,reviewed?:number,total?:number,threads?:number,periods?:Record<string,number>,created:string,model:string,version:string,rubric:string,dimensions:Record<string,Metric>,profile:Observation[]}

function hex(bytes:Uint8Array){
  return Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join('')
}

export type Source='chatgpt'|'codex'|'joint'
export const loadReports=(mode:Source)=>signed<Report[]>(mode==='joint'?'unified-reports':mode==='codex'?'codex-reports':'reports')

export class SetupError extends Error {
  constructor(public external:boolean,public issues:string[]){super('setup')}
}

export class ConsentRequired extends Error {}

async function extensionRequest(action:string,body?:string){
  const material=await fetch('local-view.bin',{cache:'no-store'})
  if(!material.ok)throw Error()
  const key=await crypto.subtle.importKey('raw',await material.arrayBuffer(),{name:'HMAC',hash:'SHA-256'},false,['sign'])
  const nonce=Math.floor(Date.now()/1000)+'.'+hex(crypto.getRandomValues(new Uint8Array(16)))
  const purpose=body===undefined?action:action+':'+hex(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(body))))
  const mac=await crypto.subtle.sign('HMAC',key,new TextEncoder().encode(purpose+':'+nonce))
  return fetch(__API__+'/local/'+(action.endsWith('-reports')?'reports':action),{method:'POST',cache:'no-store',redirect:'error',credentials:'omit',
    body,headers:{'X-AHP':action,'X-AHP-Proof':nonce+'.'+hex(new Uint8Array(mac))},signal:AbortSignal.timeout(action==='score'||action==='leaderboard'?180000:8000)})
}

export async function signed<T>(action:string,body?:string):Promise<T>{
  const response=await (desktop?desktopRequest:extensionRequest)(action,body)
  if(action==='coach'&&response.status===403&&(await response.json()).detail==='Growth consent required')
    throw new ConsentRequired()
  if(action==='coach'&&response.status===409){
    const {detail}=await response.json()
    if(detail?.reason==='setup')throw new SetupError(detail.external,detail.issues)
  }
  if(!response.ok)throw Error()
  return response.json()
}

const labels={disabled:'仅本地测试，未授权发送文本。',idle:'准备就绪',running:'分析中',cancelling:'正在取消',
  revoked:'已取消',failed:'任务失败',completed:'分析完成',insufficient:'证据不足'}
const stages={conversation:'单对话分析',aggregate:'跨对话汇总',profile:'生成画像'}
type Task={status:keyof typeof labels,job:string,steps:number,stage:keyof typeof stages}

export function Controls({refresh}:{refresh:()=>void}){
  const [task,setTask]=useState<Task>()
  const [error,setError]=useState(false)
  const [pending,setPending]=useState(false)
  const serial=useRef(0)
  const busy=task?.status==='running'||task?.status==='cancelling'
  async function send(action:string){
    const ticket=++serial.current
    if(action!=='status')setPending(true)
    try{
      const result=await signed<Task>('analysis/'+action)
      if(ticket!==serial.current)return
      setTask(result)
      setError(false)
      if(result.status==='completed'||result.status==='insufficient')refresh()
    }catch{if(ticket===serial.current)setError(true)}
    finally{if(ticket===serial.current)setPending(false)}
  }
  useEffect(()=>{
    if(error||pending||task&&!busy)return
    const timer=setTimeout(()=>void send('status'),task?350:0)
    return ()=>clearTimeout(timer)
  },[task,error,pending])
  if(error)return <><p role="alert">任务状态未知</p><button onClick={()=>void send('status')}>重新查询</button></>
  if(task?.status==='disabled')return <p>模型分析仅本地测试，未授权发送文本。</p>
  return <>
    <p aria-live="polite">{!task?'检查本机状态…':
      '合成样本测试 · '+labels[task.status]+(busy?' · '+(stages[task.stage]||'准备中')+' · 已核验 '+task.steps+' 批':'')}</p>
    {busy?<button disabled={pending||task.status==='cancelling'} onClick={()=>void send('cancel/'+task.job)}>取消分析</button>:
      <button disabled={pending||!task} onClick={()=>void send('start')}>开始分析</button>}
  </>
}

function date(report:Report){
  return new Date(report.created).toLocaleString('zh-CN',{hour12:false})
}

function Graph({report}:{report?:Report}){
  const [selected,setSelected]=useState('')
  const links=report?.dimensions['知识结构'].evidence??[]
  const topics=(e:Evidence)=>e.domains?.length?e.domains:[e.indicator]
  const names=[...new Set(links.flatMap(topics))].sort((a,b)=>new Set(links.filter(e=>topics(e).includes(b)).map(e=>e.chat)).size-new Set(links.filter(e=>topics(e).includes(a)).map(e=>e.chat)).size)
  const current=names.includes(selected)?selected:names[0]
  const related=links.filter(e=>topics(e).includes(current))
  const neighbors=[...new Set(related.flatMap(topics))].filter(k=>k!==current)
  if(!links.length)return <p>尚无经过证据核验的知识主题。</p>
  return <>
    <p>{links.some(e=>e.domains?.length)?'按涉及会话数展示领域，连线表示同一句引文中的关联。':'此报告尚未标注领域，按知识指标展示。'}</p>
    <div className="tags">{names.map(n=><button key={n} aria-pressed={current===n} onClick={()=>setSelected(n)}>{n} · {new Set(links.filter(e=>topics(e).includes(n)).map(e=>e.chat)).size}</button>)}</div>
    {!!neighbors.length&&<svg viewBox={'0 0 300 '+(neighbors.length*34+10)} aria-label="领域关联">
      {neighbors.map((n,i)=><g key={n}>
        <path d={'M110 '+(neighbors.length*17+5)+' Q150 '+(i*34+22)+' 178 '+(i*34+22)} fill="none" stroke="#429c8a" strokeWidth={1+Math.min(4,related.filter(e=>topics(e).includes(n)).length)}/>
        <text x="182" y={i*34+26} fill="#22575b" fontSize="13">{n}</text>
      </g>)}
      <text x="104" y={neighbors.length*17+10} textAnchor="end" fontSize="13" fill="#007668">{current}</text>
    </svg>}
    <div className="branches">{[...new Set(related.map(e=>e.chat))].map(chat=>
      <details key={chat}><summary>会话 {chat}</summary>
        {related.filter(e=>e.chat===chat).map((e,i)=><blockquote key={i}>{e.quote}</blockquote>)}
      </details>)}</div>
  </>
}

export function History({items,name}:{items:Report[],name:string}){
  const timeline=items[0]?.joint?.coverage.periods??items[0]?.periods
  if(timeline){
    const refs=items[0].dimensions[name].evidence
    return <><p>{name} · {items[0].joint?"仅 Codex · ":""}月度样本中的行为记录</p>
      {Object.entries(timeline).map(([month,n])=>{
        const seen=new Set(refs.filter(e=>e.month===month).map(e=>e.item)).size
        return <div className="period" key={month}><span>{month}</span><div className="meter"><i style={{width:100*seen/n+'%'}}/></div><span>{seen}/{n} 条</span></div>
      })}
      <p>每月有相关证据的文本数 / 抽样数。项目和样本量会变化，不能据此判断能力增长。</p></>
  }
  const sorted=items.slice().reverse()
  const values=sorted.map(r=>r.dimensions[name].strength.index)
  if(values.filter(s=>s!=null).length<2)return <p>需要至少两份同来源、同量表的有效报告。只有一个时间点时无法判断变化。</p>
  const x=(i:number)=>12+246*i/(values.length-1)
  return <>
    <p>{name} · 证据强度随报告版本变化</p>
    <svg viewBox="0 0 270 120" aria-label={name+'历史趋势'}>
      {[10,60,110].map(y=><path key={y} d={'M12 '+y+' H258'} stroke="#cadcdc"/>)}
      {values.map((v,i)=>v===null?null:<g key={i}>
        {i>0&&values[i-1]!=null&&<line x1={x(i-1)} x2={x(i)} y1={110-values[i-1]!} y2={110-v} stroke="#08786c" strokeWidth="2"/>}
        <circle cx={x(i)} cy={110-v} r="4" fill="#007266"><title>{date(sorted[i])} · {v} 分</title></circle>
      </g>)}
    </svg>
    <details><summary>查看历次证据强度</summary>{sorted.map((r,i)=><p key={i}>{date(r)} · {values[i]===null?'不足':values[i]+' 分'}</p>)}</details>
  </>
}

export function Reports({items,active,selected,select,error,refresh,offline=false}:{offline?:boolean,items:Report[],active:string,selected:number,select:(i:number)=>void,error:boolean,refresh:()=>void}){
  const report=items[selected]
  return <>
    <section className="lower">
      <article><h2>知识图谱</h2><Graph report={report}/></article>
      <article><h2>历史趋势</h2><History name={active} items={items}/></article>
      <article><h2>分析报告</h2>
        {error&&<p role="alert">报告读取失败，请刷新扩展并检查本机服务版本。</p>}
        {report&&<select aria-label="报告版本" value={selected} onChange={e=>select(Number(e.target.value))}>
          {items.map((r,i)=><option key={i} value={i}>{date(r)} · #{items.length-i}</option>)}
        </select>}
        {report?.joint?<p>联合报告 · G 为 ChatGPT，C 为 Codex。历史图仅展示有时间记录的 Codex 样本。</p>:offline||report?.source==='Codex'?<p>本地保存的独立报告。{report?.sample&&<>取样 {report.sample} 条，覆盖 {report.reviewed} 个会话。按会话取首、中、尾，偏向简短中文输入。</>}</p>:<Controls refresh={refresh}/>}
        <button className="print" onClick={()=>window.print()}>打印报告</button>
      </article>
    </section>
    {report&&<EvidenceReport report={report}/>}
  </>
}

export function EvidenceReport({report}:{report:Report}){
  return <article className="report">
      <h2>行为观察报告</h2>
      <p>{date(report)} · {report.model} · {report.version} · {report.rubric}</p>
      <p>标题列出证据强度。{!report.joint&&'旧报告段落内的百分比沿用原支持率。'}请勿据此推断 IQ、EQ、临床诊断或真实财富。</p>
      {Object.entries(report.dimensions).map(([name,m])=><div className="chapter" key={name}>
        <h3>{name} · {m.strength.index===null?'证据不足':m.strength.index+' 分'}</h3>
        <p>{m.parts?'双源分别核算':'原支持率 '} {m.parts?'':m.score===null?'未计分':m.score+'%'} · 覆盖置信度{m.strength.level} · {m.conversations} 个会话 · 覆盖 {m.covered}/{m.indicators} 项指标 · {m.conflicts} 项冲突</p>
        {report.profile.filter(f=>f.dimension===name).map((f,i)=><div key={i}>
          <h4>{f.indicator} · {f.direction}</h4>{f.observation}
          <details><summary>查看引用</summary>{f.evidence.map((e,j)=><blockquote key={j}>{e.quote}</blockquote>)}</details>
        </div>)}
        {!!m.evidence.length&&<details><summary>评分证据 · {m.evidence.length} 条</summary>
          {m.evidence.map((e,i)=><blockquote key={i}>{e.quote}
            <small>{e.indicator} · {e.direction} · 会话 {e.chat} · 消息 {e.item} · 版本 {e.revision} · 字符 [{e.start}, {e.end})</small>
          </blockquote>)}</details>}
      </div>)}
    </article>
}
