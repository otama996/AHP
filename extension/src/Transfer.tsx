import {useState} from 'react'
import type {Task,Send} from './Coach'
import './transfer.css'

export type Link={available:false}|{available:true,skill:string,label:string,practice:string,answerRev:number,
  at:string,action:string,fromStart:boolean,correct:boolean,hinted:boolean,fresh:boolean}

export function ApplySkill({tasks,send}:{tasks:Task[],send:Send}){
  const choices=tasks.flatMap(t=>t.state==='done'&&t.drill?t.drill.answers.map(a=>({
    key:t.id+'/'+a.rev,source:t.id,label:t.drill!.label,a
  })):[])
  const [choice,pick]=useState(''),[target,bind]=useState('')
  const [title,name]=useState(''),[criterion,standard]=useState('')
  if(!choices.length)return null
  const latest=choices.filter(c=>c.source===choices[0].source)
  const current=choices.find(c=>c.key===choice)??latest.find(c=>!c.a.correct||c.a.hinted)??latest.at(-1)!
  const candidates=tasks.filter(t=>['manual','verify-v1'].includes(t.source)&&!t.transfer&&
    t.state==='active'&&!t.events.some(e=>e.action==='submit'))
  const existing=candidates.find(t=>t.id===target)
  const ready=target?!!existing:!!(title.trim()&&criterion.trim())
  const start=async()=>{
    if(!ready)return
    const link={plan:current.source,value:String(current.a.rev)}
    const saved=existing?await send('skill_bind',{...link,task:existing.id,rev:existing.rev}):
      await send('skill_new',{...link,title,criterion})
    if(saved){name('');standard('');bind('')}
  }
  return <details className="apply10" id="apply11" tabIndex={-1}>
    <summary>把练习方法用到真实任务</summary>
    <label>选择已练过的方法<select value={current.key} onChange={e=>pick(e.target.value)}>
      {choices.map(c=><option key={c.key} value={c.key}>{c.label} · {c.a.skill} · {c.source.slice(0,8)} / {c.a.rev}</option>)}
    </select></label>
    <p>原题　{current.a.prompt}</p>
    <div className="action10"><b>{current.a.skill}</b>　{current.a.action}</div>
    <label>应用到<select value={target} onChange={e=>bind(e.target.value)}>
      <option value="">新建真实任务</option>
      {target&&!existing&&<option value={target}>原任务已变化，请重新选择</option>}
      {candidates.map(t=><option value={t.id} key={t.id}>{t.title} · {t.id.slice(0,8)}</option>)}
    </select></label>
    {target?<p>保留原目标和验收标准。中途关联的任务会记录实际应用情况，不参加耗时对比。</p>:<>
      <label>这次要完成什么<input value={title} placeholder="例如，复核产品周报的统计结果" maxLength={80} onChange={e=>name(e.target.value)}/></label>
      <label>怎样确认做到了<input value={criterion} placeholder="例如，保留两种算法的结果并解释差异" maxLength={160} onChange={e=>standard(e.target.value)}/></label>
    </>}
    <p>只允许关联尚未提交验收的在办任务。关联只记录计划，实际使用情况可以在启用成长复盘后填写。</p>
    <button disabled={!ready} onClick={start}>{target?'关联到在办任务':'创建实战任务'}</button>
  </details>
}

export function Method({task:t,send,workspace}:{task:Task,send:Send,workspace:boolean}){
  const link=t.transfer
  if(!link)return null
  if(!link.available)return <p>测评进行中或专项证据暂不可用，已隐藏方法详情。</p>
  const mutable=t.state==='active'&&!t.events.some(e=>e.action==='submit')
  return <div className="action10">
    <small>实战迁移 · {link.label} · {link.fromStart?'创建时关联':'途中关联'}</small>
    <h3>{link.skill}</h3><p>{link.action}</p>
    <small>来源　专项 {link.practice.slice(0,8)} / 记录 {link.answerRev} · {link.fresh?'新题':'复习题'} · {link.hinted?'使用提示':'无提示'} · {link.correct?'答对':'答错'}</small>
    {mutable&&<div><button className="muted" onClick={()=>{
      if(window.confirm('解除方法关联？保留任务与操作记录，首次提交验收后不能再修改关联。'))
        void send('skill_unbind',{task:t.id,rev:t.rev})
    }}>解除关联</button></div>}
    {t.state==='review'&&<p>验收时记录实际做法和结果。是否使用了这项方法可以在复盘中单独说明。</p>}
    {t.state==='done'&&<p>可在{workspace?<a href="#impact">成长复盘</a>:'长期成长效果评估'}中记录本次应用，并在验收七天后回访。</p>}
  </div>
}
