import {useState} from 'react'
import type {Send} from './Coach'
import './fieldwork.css'

type Settings={mode:'off'|'guide'|'track',auto:number,tag:string}
type Week={start:string,tasks:number,once:number,redone:number,returns:number,observations:number,days:number,
  refs:{day:string,id:string,rev:number|null,detail:string}[]}
export type Fieldwork={settings:Settings,midnight:string,weeks:Week[],observations:{id:string,at:string,label:string}[]}
const date=(s:string)=>s.slice(5).replace('-','/')
const mode={off:'关闭',guide:'仅提供建议',track:'建议与行为记录'}

export function Dialogue({data:d,send}:{data:Fieldwork,send:Send}){
  const c=d.settings
  const act=(op:string,value='',task='')=>send('context_'+op,{value,task,plan:c.tag})
  return <section className="dialogue14">
    <h2>Codex 对话引导</h2>
    <p>授权后可在当前项目对 Codex 说「用 AHP 陪我做这项任务」。在需要判断原因、控制返工或核对结果时，把一条建议融入实际工作。无需回答额外问题。</p>
    <p>仅提供建议时不记录对话行为。选择记录后，允许 Codex 在看到你的具体行动时，向本机发送固定类别。同类每天至多一条，不传正文、文件名或任务标题。记录用于实战轨迹、周报和成长计划。开启记录时，最近 28 天重复出现的行为也会影响任务提示。记录可能有误，可以逐条删除。</p>
    <label>对话授权<select value={c.mode} onChange={e=>act('mode',e.target.value)}>
      {Object.entries(mode).map(([k,v])=><option value={k} key={k}>{v}</option>)}
    </select></label>
    {c.mode!=='off'&&<>
      <p>新会话自动引导需单独开启，并要求项目启动钩子已获信任。开启后仅在相关任务出现时由 Codex 选择调用，不保证每次触发。切换授权会关闭自动引导并断开伴随草稿。</p>
      <button className="muted" onClick={()=>act('auto',c.auto?'off':'on')}>{c.auto?'关闭自动引导':'允许新会话自动引导'}</button>
    </>}
    <p>本机已有 {d.observations.length} 条对话行为记录。关闭授权会停止新记录和对话个性化，保留历史统计。</p>
    {d.observations.length>0&&<details><summary>管理对话行为记录</summary>
      {d.observations.map(o=><div className="row14" key={o.id}>
        <div><b>{o.label}</b><br/><small>{new Date(o.at).toLocaleString('zh-CN')} · {o.id.slice(0,8)}</small></div>
        <button className="muted" onClick={()=>{if(window.confirm('删除这条对话行为记录？'))void act('remove','',o.id)}}>删除</button>
      </div>)}
    </details>}
    {c.tag&&<button className="muted" onClick={()=>{
      if(window.confirm('关闭本项目对话引导并清除全部对话行为记录？所有伴随草稿也会删除。原任务、画像和聊天不受影响。'))void act('clear','erase-context')
    }}>清除对话引导数据</button>}
  </section>
}

export function Trajectory({data:d}:{data:Fieldwork}){
  const [selected,choose]=useState('')
  const w=d.weeks.find(x=>x.start===selected)??d.weeks[d.weeks.length-1]
  return <section className="trajectory14">
    <div className="row14"><h2>实战轨迹</h2><a href="#settings">对话引导 · {mode[d.settings.mode]} →</a></div>
    <p>近 12 周参与实战的天数，按周一到周日统计。每周可以点开核对。</p>
    <div className="bars14">
      {d.weeks.map((x,i)=><button key={x.start} aria-label={x.start+' 起，实战 '+x.days+' 天'}
        aria-pressed={w===x} onClick={()=>choose(x.start)}>
        <b>{x.days||'·'}</b><span><i style={{height:(100*x.days/7)+'%'}}/></span>
        <small>{i===11?'本周':date(x.start)}</small>
      </button>)}
    </div>
    <div className="measures14" aria-live="polite">
      <div><small>验收任务</small><b>{w.tasks} 项</b></div>
      <div><small>首次通过</small><b>{w.tasks?w.once+' / '+w.tasks:'—'}</b></div>
      <div><small>恢复后完成</small><b>{w.returns} 项</b></div>
      <div><small>对话行为</small><b>{w.observations} 条</b></div>
    </div>
    {w.refs.length?<details key={w.start}><summary>核对 {date(w.start)} 起的 {w.refs.length} 条依据</summary>
      {w.refs.map(r=><div className="row14" key={r.id+'-'+r.day}>
        <span>{date(r.day)}　{r.detail}</span><small>{r.rev?'任务 '+r.id+' / 记录 '+r.rev:'Codex 观察 · '+r.id}</small>
      </div>)}
    </details>:<p>所选周暂无实战记录。<a href="#tasks">从手头的任务开始 →</a></p>}
    <small>同日验收或对话行为计一天。未记录不代表没有工作，活跃天数不计入能力评分。</small>
  </section>
}
