import {useEffect,useRef,useState} from 'react'
import type {Model,Task} from './Coach'
import {clock,useClock,type FocusData} from './Focus'
import {pendingReview} from './Impact'
import {CompanionSummary} from './Companion'
import type {Priority} from './ReviewPriority'
import {MemoryHint} from './LongTerm'
import {StrategyHint} from './Strategy'
import {Trajectory} from './Fieldwork'
import './workbench.css'

const pages={
  today:['今日概览','M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z'],
  tasks:['任务清单','M3 6l2 2 4-5 M12 6h9 M3 16l2 2 4-5 M12 16h9'],
  routine:['成长计划','M3 5h18v16H3z M3 10h18 M8 3v4 M16 3v4 M8 15l3 3 5-5'],
  weekly:['成长周报','M4 3v17h17 M8 15v-4 M13 15V5 M18 15V8'],
  monthly:['成长月报','M4 3v17h17 M8 15v-4 M13 15V5 M18 15V8'],
  memory:['长期记忆','M4 5h15v15H4z M7 9h8 M7 13h6 M7 17h4 M8 3v4 M15 3v4'],
  experiment:['成长实验','M9 3h6 M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3 M8 14h8'],
  focus:['专注计时','M12 6a8 8 0 1 0 .01 0 M12 14l3-4 M10 2h4 M12 2v4 M18 8l2-2'],
  partner:['智能伙伴','M5 4h14q2 0 2 2v10q0 2-2 2h-8l-6 4v-4q-2 0-2-2V6q0-2 2-2 M8 10h8 M8 14h5'],
  impact:['成长复盘','M3 3v18h18 M7 16l4-6 4 3 6-9'],
  practice:['推理测评 · 可选','M2 5q5-2 10 1 5-3 10-1v15q-5-2-10 1-5-3-10-1z M12 6v15'],
  drills:['专项练习 · 可选','M12 3a9 9 0 1 0 9 9 M12 8a4 4 0 1 0 4 4 M12 12l9-9 M17 3v4h4'],
  settings:['授权与数据','M12 2l8 3v7q0 6-8 10-8-4-8-10V5z M8 12l3 3 5-6']
} as const
type Page=keyof typeof pages
const keys=Object.keys(pages) as Page[]
function current(){
  const key=location.hash.slice(1) as Page
  return keys.includes(key)?key:'today'
}
export function revealRecord(id:string){
  const node=document.getElementById(id)
  if(!node)return false
  for(let parent:HTMLElement|null=node;parent;parent=parent.parentElement){
    if(parent instanceof HTMLDetailsElement)parent.open=true
  }
  node.focus()
  node.scrollIntoView({block:'center'})
  return true
}
export function usePage(enabled:boolean){
  const [page,set]=useState(current)
  const target=useRef<string|undefined>(undefined)
  useEffect(()=>{
    if(!enabled)return
    const navigate=()=>set(current())
    window.addEventListener('hashchange',navigate)
    return ()=>window.removeEventListener('hashchange',navigate)
  },[enabled])
  useEffect(()=>{
    if(!enabled)return
    const found=target.current&&revealRecord(target.current)
    target.current=undefined
    if(!found){document.getElementById('title8')?.focus();window.scrollTo(0,0)}
  },[page,enabled])
  return {page,here:(key:Page)=>!enabled||page===key,select:(id?:string)=>{target.current=id}}
}

function Timer({data}:{data:FocusData}){
  const tick=useClock(data)
  if(!data.enabled)return null
  const a=data.active
  if(!a)return data.notice&&tick<data.notice.expiresIn?<span>有提醒</span>:null
  return <span>{a.paused?'暂停 ':''}{clock(Math.max(0,a.limit-a.elapsed-(a.paused?0:tick)))}</span>
}
export function Navigation({page,model}:{page:Page,model:Model}){
  const primary:Page[]=['today','tasks','weekly','settings']
  const extras=keys.filter(key=>!primary.includes(key)&&key!=='monthly')
  const link=(key:Page)=>
    <a key={key} href={'#'+key} aria-current={key===page||(key==='weekly'&&page==='monthly')?'page':undefined}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d={pages[key][1]}/></svg>
      {key==='weekly'?'周报与月报':pages[key][0]}
    </a>
  return <nav aria-label="成长工作台">{primary.map(link)}
    <details open={extras.includes(page)}>
      <summary>更多成长工具{model.focus?.enabled&&model.focus.active&&<Timer data={model.focus}/>}</summary>
      <div>{extras.map(link)}</div>
    </details>
  </nav>
}
export const pageTitle=(page:Page)=>pages[page][0]
export const training=(t:Task)=>t.source.startsWith('logic-')||t.source==='reasoning-v1'
export const ended=(t:Task)=>['done','cancelled','skipped'].includes(t.state)
type Step={page:Page,title:string,reason:string,action:string,id?:string,target?:string}
const status:Record<string,string>={review:'等待验收',interrupted:'上次中断',paused:'已暂停',active:'进行中'}
function agenda(m:Model){
  const steps:Step[]=[]
  const tasks=m.tasks.filter(t=>!ended(t)&&(t.source!=='drill-v1'||t.drill))
  function add(t:Task){
    if(steps.some(s=>s.id===t.id))return
    const q=t.assessment??t.lesson??(t.drill&&{index:t.drill.answers.length,total:t.drill.total})
    steps.push({page:t.drill?'drills':training(t)?'practice':'tasks',title:t.title,id:t.id,
      reason:status[t.state]+(q?' · 第 '+(q.index+1)+' / '+q.total+' 题':''),
      action:t.state==='review'?'核对验收':'查看任务'})
  }
  const assessment=tasks.find(t=>t.source.startsWith('logic-'))
  const a=m.focus?.enabled&&m.focus.active
  const timed=a&&tasks.find(t=>t.id===a.task)
  if(timed)steps.push({page:'focus',id:timed.id,title:timed.title,reason:a.paused?'专注已暂停':'正在专注',action:'查看计时'})
  const real=tasks.filter(t=>!t.drill&&!training(t))
  for(const state of ['interrupted','review'])real.filter(t=>t.state===state).forEach(add)
  real.forEach(add)
  if(assessment)add(assessment)
  const trial=m.trials?.entries[0]
  if(!assessment&&trial?.active&&trial.spec&&!trial.slots[trial.day])
    steps.push({page:'experiment',title:trial.spec.title,reason:'成长实验 · 第 '+(trial.day+1)+' 天',action:'记录使用情况'})
  tasks.forEach(add)
  const due=m.impact?.enabled&&m.impact.items.filter(pendingReview).length
  if(due)steps.push({page:'impact',title:due+' 项任务可以回访',reason:'已满 7 天',action:'回顾复用情况'})
  const p=m.partner
  if(p?.enabled&&!p.locked&&!assessment){
    if(p.active?.state==='done')steps.push({page:'partner',title:p.active.title,reason:'待评价',action:'反馈指导效果'})
    else if(p.offer)steps.push({page:'partner',title:p.offer.title,reason:'伙伴建议',action:'查看建议'})
  }
  const schedule=m.routine
  if(!steps.length&&!(schedule&&'current' in schedule&&schedule.rest))
    steps.push({page:'tasks',title:'今天想完成什么？',reason:'从实际工作开始',action:'开始一件任务'})
  if(schedule&&'current' in schedule){
    const week=schedule.current
    const recap=schedule.history[0]&&!schedule.history[0].rating
    steps.push({page:'routine',title:schedule.next?.label??(schedule.rest?'今天休息':recap?'回顾上一周':'查看本周安排'),
      reason:'第 '+schedule.number+' 周 · '+week.completed+' / '+week.goal+' 天',action:recap?'每周复盘':'成长计划'})
  }
  return steps
}

export function Today({model:m,select,failed,priority}:{model:Model,select:(id?:string)=>void,failed:boolean,priority:Priority}){
  const [first,...rest]=agenda(m)
  const growth=m.growth&&!('unavailable' in m.growth)?m.growth:null
  const recent=growth?.points.at(-1)
  const next=growth?.next
  const f=m.focus?.enabled?m.focus.totals:null
  const summary=m.portraitSummary
  const real=m.tasks.filter(t=>!training(t)&&t.source!=='drill-v1')
  const cue=first.page==='tasks'&&real.find(t=>t.id===first.id)?.cue
  const open=real.filter(t=>!ended(t)).length
  const done=real.filter(t=>t.state==='done').length
  const week=m.fieldwork?.weeks.at(-1)
  const due=m.drills&&'options' in m.drills&&!m.drills.active&&m.drills.recall?.groups[0]
  const jump=(s:Step)=>({href:'#'+s.page,onClick:()=>select(s.target??(s.page==='impact'?'review8':
    s.id&&s.page!=='focus'?'task-'+s.id:undefined))})
  const row=(s:Step)=><a key={s.id??s.page} {...jump(s)}><span>{s.reason}</span><b>{s.title}</b><span>{s.action} →</span></a>
  return <div className="today8">
    <div className="hero8">
      <small>下一步　 /　 {first.reason}</small>
      <h2>{first.title}</h2>
      {cue&&<p className="nudge14"><b>{cue.label}</b>　{cue.tip}</p>}
      <a {...jump(first)}>{first.action}　→</a>
    </div>
    <div className="meters8">
      <a href="#weekly"><small>本周实战</small><strong>{week?.days??0}<i> 天</i></strong>
        {week?.tasks??0} 项验收 · {week?.observations??0} 条对话行为</a>
      <a href="#tasks"><small>待处理任务</small><strong>{open}<i> 项</i></strong>累计完成 {done} 项实际任务</a>
      <a href="#focus"><small>近 7 天专注计时</small><strong>{f?Math.floor(f.seconds/60):'—'}<i> 分钟</i></strong>
        {f?'已结束 '+f.blocks+' 段 · 中断 '+f.interruptions+' 次':'尚未启用'}</a>
    </div>
    {m.companion&&<CompanionSummary data={m.companion} select={select} priority={priority}/>}
    {!failed&&(m.strategy&&'before' in m.strategy?<StrategyHint data={m.strategy} select={select}/>:m.memory&&<MemoryHint data={m.memory}/>)}
    {m.fieldwork&&<Trajectory data={m.fieldwork}/>}
    <div className="lower8">
      <div className="queue8"><h3>后续安排</h3>
        {rest.slice(0,3).map(row)}
        {rest.length>3&&<details><summary>还有 {rest.length-3} 项</summary>{rest.slice(3).map(row)}</details>}
        {!rest.length&&<p>暂无其他待办。可以先完成上面这一步。</p>}
      </div>
      <div className="portrait8"><h3>联合画像</h3>
        <div><div>综合评分<strong>{summary?.score??'—'}</strong></div>
          <div>分析置信度<strong>{summary?.confidence??'—'}</strong></div></div>
        <p>{summary?'训练记录不会改变画像分数。':'暂无可用的联合画像摘要。'}</p>
        <a href="dashboard.html" target="_blank" rel="noreferrer">查看画像中心 ↗</a>
      </div>
    </div>
    {(recent||due)&&<details className="optional14"><summary>可选测评与复习</summary>
      {recent&&<p><a href="#practice">{recent.label} · {recent.score} / 100</a></p>}
      {next?.due&&<p><a href="#practice">{next.label} · {next.ready?'可以开始':new Date(next.due).toLocaleString('zh-CN')+' 后开放'}</a></p>}
      {due&&<a href="#drills" onClick={()=>select('recall-'+due.track)}>查看复习安排 →</a>}
    </details>}
  </div>
}
