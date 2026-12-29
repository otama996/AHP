import {useEffect,useState} from 'react'
import type {Send} from './Coach'
import type {Companion} from './Companion'
import {signed} from './Reports'
import './adviceReview.css'

const labels={completed:'7 天内验收',redo:'交付后返工',verify:'本人核验记录'}
const exposure={unknown:'未标记',seen:'看过',tried:'尝试过',missed:'没看到'}
const status={draft:'仍是草稿，待本人确认',active:'进行中',paused:'已暂停',interrupted:'已中断',review:'等待验收',
  cancelled:'已取消',unavailable:'缺少可核对的记录',done:'本人已验收',waiting:'观察未满 7 天',late:'超过 7 天验收',open:'7 天内未验收'}
type Key=keyof typeof labels
type Steps={trigger:number,change:number[],tested:number[],deliver:number[],verify?:number[],compare?:number[],manual:boolean,finalVerified?:boolean}
type Evidence={task?:string,start?:string,ended?:string,status:keyof typeof status,redo?:boolean,verify?:boolean,steps?:Steps}
type Metric={total:number,hits:number,days:number}
type Group=Record<Key,Metric>&{start:string,end:string,waiting:number,drafts:number,refs:Evidence[]}
type Report={id:string,target:Evidence,before:Group,after:Group,delta:Record<Key,number|null>,closed:boolean,
  due:string,asOf:string,invalid:number,others:number}
type Select=(id?:string)=>void
type Props={data:Companion,send:Send,select:Select}
const when=(s:string)=>new Date(s).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})
const change=(n:number|null)=>n===null?'—':(n>0?'+':'')+n+' 个百分点'

function TaskRef({r,select}:{r:Evidence,select:Select}){
  return <div className="ref18">
    {r.task&&<a href="#tasks" onClick={()=>select('task-'+r.task)}>任务 {r.task.slice(0,8)} ↗</a>}
    <span>{status[r.status]}{r.ended?' · '+when(r.ended):''}</span>
    {r.redo!==undefined&&<span>{r.redo?'有返工':'未记录返工'}</span>}
    {r.verify!==undefined&&<span>{r.verify?'有本人核验记录':'未记录本人核验'}</span>}
  </div>
}

function Sample({name,g,select}:{name:string,g:Group,select:Select}){
  return <details>
    <summary>{name} · {g.refs.length} 项{g.waiting?'，其中 '+g.waiting+' 项观察中':''}</summary>
    <p>开始时间范围　{when(g.start)} 至 {when(g.end)}</p>
    {g.refs.map(r=><div key={r.task} className="evidence18">
      {r.start&&<small>{when(r.start)} 开始</small>}
      <TaskRef r={r} select={select}/></div>)}
  </details>
}

function Count({m}:{m:Metric}){
  if(!m.total)return <span>—</span>
  return <div className="count18"><strong>{m.hits} / {m.total}</strong>
    <span>{Math.round(100*m.hits/m.total)}%</span>
    <div><i style={{width:(100*m.hits/m.total)+'%'}}/></div>
  </div>
}

function LaterSteps({steps:s,task,select}:{steps:Steps,task:string,select:Select}){
  const link=(n:number)=><a key={n} href="#tasks" onClick={()=>select('step-'+task+'-'+n)}>第 {n} 步</a>
  const row=(label:string,positions?:number[])=>positions&&<div>
    <dt>{label}</dt><dd>{positions.length?positions.map(link):'未记录'}</dd>
  </div>
  return <section className="steps28" aria-label="建议后的工作步骤">
    <h3>建议之后发生了什么</h3>
    <p>建议在{link(s.trigger)}返回。下方只列之后的伴随记录，点击步骤可核对原事件。</p>
    <dl>
      {row('本人比较解释',s.compare)}
      {row('本人要求修订',s.change)}
      {row('本人核验',s.verify)}
      {row('助手自测',s.tested)}
      {row('助手交付',s.deliver)}
    </dl>
    {s.manual?<p>最后一次提交由本人在工作台完成，无法从伴随记录判断最终版本是否经过核验。</p>:
      s.finalVerified!==undefined&&<p className="final28">{s.finalVerified?'最后一次交付后记录到了本人核验。':
        s.verify?.length?'本人核验只出现在较早的版本，最后一次交付后没有新的核验记录。':'最后一次交付后暂无本人核验记录。'}</p>}
    <small>这些步骤不能证明你看过或采纳了建议，不会改动接触标记和分数。</small>
  </section>
}

function Result({report:r,select}:{report:Report,select:Select}){
  return <>
    <div className="direct18"><b>触发建议的任务</b>
      <TaskRef r={r.target} select={select}/>
      <small>只列出提示之后的行为。草稿和未验收任务不判断核验与返工。</small>
      {r.target.steps&&r.target.task&&<LaterSteps steps={r.target.steps} task={r.target.task} select={select}/>}
    </div>
    <div className="row15"><h3>其他同类任务</h3><b>{r.closed?'观察期已结束':'观察至 '+when(r.due)}</b></div>
    <p>同项目同类别，按开始时间分组。每项均观察 7 天，完整对比需等待建议发出后 14 天。</p>
    <div className="grid18">
      <span>指标</span><span>建议前</span><span>建议后</span><span>变化</span>
      {(Object.keys(labels) as Key[]).map(k=><div key={k} className="metric18" data-key={k}>
        <b>{labels[k]}</b><Count m={r.before[k]}/><Count m={r.after[k]}/><span>{change(r.delta[k])}</span>
      </div>)}
    </div>
    <p>验收率按已转入的任务统计。返工和本人核验只看 7 天内验收的任务。未记录行为也可能是漏记。</p>
    <p>另外，建议前有 {r.before.drafts} 份草稿、建议后有 {r.after.drafts} 份草稿尚未转入，均未参与统计。</p>
    {!r.closed?<p>观察中，暂不显示变化。尚未观察满 7 天的任务先不计入分母。</p>:
      Object.values(r.delta).some(n=>n===null)&&<p>暂缺变化值的指标，每组需至少 5 项且跨 3 个开始日期，记录也须完整。</p>}
    {!!r.invalid&&<p role="alert">{r.invalid} 项记录不完整，暂停判断变化。</p>}
    <Sample name="建议前的依据" g={r.before} select={select}/>
    <Sample name="建议后的依据" g={r.after} select={select}/>
    <p className="note18">这是前后观察，无法证明建议造成了变化。任务难度、选择性验收都会影响结果。同期可见的其他同类建议有 {r.others} 条。</p>
  </>
}

export function AdviceReview({data,send,select}:Props){
  const c=data.coaching
  const [choice,setChoice]=useState('')
  const options=c.history.filter(r=>r.exposure)
  const item=options.find(r=>r.id===choice)??options[0]
  const [state,save]=useState<{data:Companion,id:string,report?:Report}>()
  const id=item?.id
  const act=(name:string,value:string,task='')=>send('scene_'+name,{value,task,plan:c.tag})
  useEffect(()=>{
    if(!id||!c.tracking||c.restricted)return
    let current=true
    signed<Report>('coach',JSON.stringify({action:'scene_report',task:id,plan:c.tag,nonce:crypto.randomUUID()}))
      .then(report=>{if(current)save({data,id,report})}).catch(()=>{if(current)save({data,id})})
    return ()=>{current=false}
  },[data,id,c])
  return <section className="comp15 review18" id="review18" tabIndex={-1}>
    <div className="row15"><h2>建议后的变化</h2><b>{c.tracking?'仅本机 · 已开启':'未开启'}</b></div>
    {!c.tracking?<><p>跟踪开启后返回的情境建议，查看这项任务后续发生了什么，再对比建议前后同项目的同类任务。会关联已有的验收和接管记录，不读取对话正文，不分享给 Codex，不计分。</p>
      <button disabled={c.restricted} onClick={()=>act('measure','start-local')}>开启本机建议跟踪</button></>:<>
      {c.restricted?<p>独立测评期间隐藏观察记录。</p>:!item?<p>等待新的情境建议。原有建议不会被补记，近 28 天的记录可在这里复盘。</p>:<>
        <label>选择近期建议<select value={item.id} onChange={e=>setChoice(e.target.value)}>
          {options.map(o=><option key={o.id} value={o.id}>{when(o.at)} · {o.project||'本项目'} · {data.kinds[o.kind]} · {o.title}</option>)}
        </select></label>
        <blockquote>{item.action}</blockquote>
        <label>实际接触情况（可选）<select value={item.exposure} onChange={e=>act('exposure',e.target.value,item.id)}>
          {Object.entries(exposure).map(([k,label])=><option key={k} value={k}>{label}</option>)}
        </select></label>
        <p>工具已返回建议。系统无法确认你看过或尝试过，标记只作个人记录。</p>
        {state?.data!==data||state.id!==id?<p role="status">正在核对验收记录…</p>:
          state.report?.id===item.id?<Result key={item.id} report={state.report} select={select}/>:
            <p role="alert">无法读取这次跟踪，请刷新进度核对授权和记录。</p>}
        <button className="muted" onClick={()=>{
          if(confirm('删除这条建议的任务关联和接触标记？原建议和任务会保留。'))void act('untrack','delete-case',item.id)
        }}>删除本条跟踪</button>
      </>}
      <button className="muted" onClick={()=>{
        if(confirm('停止跟踪并清除全部关联和接触标记？情境建议和原任务保留。'))void act('measure','stop-delete')
      }}>停用并清除建议跟踪</button>
    </>}
  </section>
}
