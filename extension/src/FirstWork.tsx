import {useState} from 'react'
import type {Model,Send} from './Coach'
import {DirectoryTrial} from './StartWork'
import './firstWork.css'

export type FirstWorkState={
  version:string,phase:'off'|'ready'|'waiting'|'draft'|'expired'|'paused',
  local:string,project:string,draft:string,expires:string|null,waitUntil?:string|null,assessing:boolean
}
export const trialActive=(m:Model)=>!!m.companion?.first&&m.companion.first.phase!=='off'

type Props={model:Model,send:Send,select:(id:string)=>void}
const status={active:'任务进行中',paused:'任务已暂停',review:'已交付，待核验',accepted:'等待本人验收'}

export function FirstWork({model:m,send,select}:Props){
  const [chosen,choose]=useState('')
  const [directoryVersion,enter]=useState('')
  const c=m.companion,f=c?.first,h=m.hub
  if(!f||!c||!h)return null
  const custom=directoryVersion===f.version&&!h.paused
  const external=h.projects.filter(p=>p.project!==f.local&&!p.excluded)
  const local=h.projects.find(p=>p.project===f.local)
  const canStart=chosen?!h.paused&&external.some(p=>p.project===chosen):!local?.excluded
  const draft=c.drafts.find(x=>x.id===f.draft)
  const reviewing=draft?.state==='review'||draft?.state==='accepted'
  const target=h.projects.find(p=>p.project===f.project)
  const label=f.project?(target?.label??'已选项目')+' · '+f.project.slice(0,6):'AHP 项目'
  const last=draft?.events.at(-1)
  const done=m.tasks.filter(t=>t.fromCodex||(t.events[0]?.origin==='codex'&&t.state==='done'&&t.events.at(-1)?.origin==='app'))
  const check=<a href="dashboard.html?workspace=1&status=1" target="_blank" rel="noreferrer">检查接入 ↗</a>
  if(f.phase==='off'){
    if(f.assessing)return null
    return <section className="first20 comp15">
      <div className="row15"><h3>用一项真实工作试试 AHP</h3>{check}</div>
      {!!done.length&&<p>已本人验收 {done.length} 项伴随任务。<a href="#tasks" onClick={()=>select('task-'+done[0].id)}>查看最近一项 →</a></p>}
      <p>正常向 Codex 提出交付要求。AHP 只接收所选项目下一项任务的类别、步骤、时间和必要标识。{c.muted?'当前已静音。':'交付时最多返回一条核验建议。'}</p>
      {custom?<DirectoryTrial version={f.version} send={send} back={()=>enter('')} started={choose}/>:<>
      <div className="scope20">
        <label>试用范围
          <select value={chosen} onChange={e=>choose(e.target.value)}>
            <option value="" disabled={!!local?.excluded}>AHP 项目{local?.excluded?'（已排除）':''}</option>
            {chosen&&!external.some(p=>p.project===chosen)&&<option value={chosen} disabled>原项目不可用，请重新选择</option>}
            {external.map(p=><option key={p.project} value={p.project} disabled={!!h.paused}>{p.label} · {p.project.slice(0,6)}</option>)}
          </select>
        </label>
        <button disabled={!canStart} onClick={()=>send('first_start',{plan:f.version,task:chosen,value:'one-task-24h'})}>授权试用一项任务</button>
        {!h.paused&&<button className="muted" onClick={()=>enter(f.version)}>使用其他本机项目</button>}
      </div>
      <p>{chosen?'仅限所选项目首个成功授权的会话。需在 Codex 信任用户级启动钩子。':'AHP 项目内先创建的草稿占用本次名额。'}最长 24 小时，可随时停止。草稿保留在本机，核对前不计分。试用不读取对话正文，不开启历史同步或持续伴随。</p>
      {!canStart&&<p role="status">项目已排除、暂停或不可用。请重新选择或在授权与数据中核对。</p>}
      </>}
      {custom&&<small>仅试用一项任务，最长 24 小时。可随时停止，不开启持续伴随或对话同步。</small>}
    </section>
  }
  const title=f.phase==='expired'?'试用已到期':f.phase==='paused'?'试用暂停中':
    draft?status[draft.state]:f.phase==='waiting'?'等待项目会话':'等待第一项任务'
  const stage=reviewing?3:draft?2:1
  return <section className="first20 comp15">
    <div className="row15"><h3>单项试用 · {title}</h3>{check}</div>
    <p>{label}　·　{f.expires?'有效期至 ':f.phase==='expired'?'接入等待已结束，未使用试用时间':'尚未计时，请在以下时间前接入 '}
      {(f.expires||(f.phase!=='expired'&&f.waitUntil))&&new Date(f.expires||f.waitUntil!).toLocaleString('zh-CN',{hour12:false})}</p>
    <ol className="path20" aria-label="试用进度">{['限定范围','记录工作','核对交付'].map((s,i)=>
      <li key={s} className={i<stage?'lit20':''} aria-current={stage===i+1?'step':undefined}>{i+1}　{s}</li>)}</ol>
    <div role="status">
      {f.phase==='expired'?<p>已停止接收新步骤。保留的草稿仍可核对或丢弃。</p>:
       f.phase==='paused'?<p>当前无法记录。请核对独立测评或项目权限，暂停期间截止时间不变。</p>:
       f.phase==='waiting'?<p>在 Codex 核对用户级启动钩子信任，然后新建或恢复所选项目会话。仅首个成功授权的会话可用。</p>:
       !draft?<p>{f.project?'在刚才授权的会话中提出一项实际交付要求。':'在 AHP 项目中说「用 AHP 陪我完成这项任务」，再提出实际需求。已信任项目钩子时，也可以新建或恢复会话。'} 已授权不代表已经记录。</p>:
       <p>{c.kinds[draft.kind]} · 已记录 {draft.events.length} 步。最近一步为{last?.actor==='assistant'?'助手':'用户'}{last?.label}。{reviewing?'请对照实际结果核对，助手自测不会代替本人验收。':'可以回到原会话继续工作。'}</p>}
    </div>
    {draft&&<a href="#tasks" onClick={()=>select('draft-'+draft.id)}>核对这份草稿 →</a>}
    <button className="muted" onClick={()=>send('first_stop',{plan:f.version,value:'stop'})}>{f.phase==='expired'?'结束本次试用':draft?'停止试用并保留草稿':'停止试用'}</button>
    <small>验收后可查看本次工作复盘。验收、接管、丢弃或撤回步骤会结束试用。需要持续伴随时，可在「授权与数据」单独开启。</small>
  </section>
}
