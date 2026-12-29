import {useState} from 'react'
import type {Send} from './Coach'
import type {Companion} from './Companion'
import './contextual.css'

type Ref={task:string,date:string,hit:boolean}
type Offer={strategy?:string,exposure?:'unknown'|'seen'|'tried'|'missed',id:string,at:string,project:string,kind:string,title:string,reason:string,action:string,
  response:null|'useful'|'skip',until:string|null,refs:Ref[],context?:{origin:number,source:string,trigger:number,event:string}}
export type Coaching={tracking?:boolean,tag:string,restricted?:boolean,memory:boolean,enabled:boolean,until:string|null,history:Offer[]}
type Props={data:Companion,send:Send,workspace:boolean,select:(id?:string)=>void}
const time=(stamp:string)=>new Date(stamp).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})

function Entry({data,send,workspace,select,item:r}:Props&{item:Offer}){
  const act=(value:string)=>send('scene_feedback',{plan:data.coaching.tag,task:r.id,value})
  const hits=r.refs.filter(ref=>ref.hit).length
  return <article className="entry17">
    <small>{time(r.at)}　{r.project?'项目 '+r.project:'本项目'} · {data.kinds[r.kind]} · {r.title}</small>
    <p>{r.action}</p>
    <details><summary>触发依据 · {hits} / {r.refs.length} 项{r.reason}</summary>
      {r.context&&<p className="context27">本次草稿第 {r.context.origin} 步「{r.context.source}」，第 {r.context.trigger} 步「{r.context.event}」。建议根据这两步的顺序调整。</p>}
      <p>{r.strategy?'本轮观察开始前 14 天内，统计偏离目标的任务。未记录也可能是漏记。':'提示发出前 28 天内，同项目同类别的验收记录。'}短编号可定位原任务。</p>
      {r.refs.map(ref=><div className="ref17" key={ref.task}>
        <time>{ref.date}</time><a href={workspace?'#tasks':'#task-'+ref.task} onClick={()=>select('task-'+ref.task)}>任务 {ref.task.slice(0,8)} ↗</a>
        <span>{r.strategy?(ref.hit?'偏离目标':'符合目标'):(ref.hit?'符合':'未观察到')}</span>
      </div>)}
    </details>
    {!r.response?<><button className="muted" onClick={()=>act('useful')}>有帮助</button>
      <button className="muted" onClick={()=>act('skip')}>同类建议暂停 7 天</button></>:
      <div className="row15"><b>{r.response==='useful'?'已标记有帮助':r.until?'同项目同主题暂停至 '+time(r.until):'暂停已到期'}</b>
        <button className="muted" onClick={()=>act('undo')}>撤回反馈</button></div>}
  </article>
}

export function Contextual(props:Props){
  const {data:d,send,workspace}=props
  const c=d.coaching
  const [limit,show]=useState(3)
  if(!c||!d.enabled)return null
  const change=(op:string,value:string)=>send('scene_'+op,{plan:c.tag,value})
  return <section className="comp15 scene17" id="scene17" tabIndex={-1}>
    <div className="row15"><h3>情境式教练</h3><b>{!c.enabled?'关闭':c.restricted?'测评中':d.muted?'已静音':c.until?'暂停中':'已开启'}</b></div>
    <p>结合当前步骤和同一项目、同类任务的验收记录，给 Codex 一句行动建议。每项任务最多一次，间隔至少 90 分钟，24 小时内最多两次。</p>
    {!c.enabled?<>{!c.memory?<p>先到{workspace?<a href="#memory">长期记忆</a>:<a href="dashboard.html?workspace=1#memory" target="_blank" rel="noreferrer">成长工作台 → 长期记忆</a>}开启本机记录，再单独授权建议。</p>:
      d.muted?<p>伴随建议已静音，恢复后可单独授权。</p>:<>
        <p>建议会进入当前 Codex 对话，可能反映工作习惯。任务名、历史内容和统计留在本机。开启后替代通用伴随建议，依据不足时保持安静。</p>
        <button onClick={()=>{
          if(confirm('允许向已授权伴随的 Codex 会话发送一句个性化建议？建议可能反映你的习惯，已送出的内容无法从对话撤回。'))void change('enable','share-action')
        }}>允许 Codex 接收情境建议</button>
      </>}</>:<>
      <p>每类至少需要近 28 天内 5 项本人验收记录，覆盖 3 天，且相关行为至少在两天出现。{c.until?'建议暂停至 '+time(c.until)+'。':''}</p>
      <button className="muted" onClick={()=>change('pause',c.until?'off':'on')}>{c.until?'提前恢复情境建议':'暂停建议 24 小时'}</button>
      <button className="muted" onClick={()=>{
        if(confirm('关闭情境建议并清除本机提示记录、反馈和建议跟踪？原任务保留。通用伴随建议将恢复，如需全部停止请静音伴随。'))void change('clear','stop-and-delete')
      }}>关闭并清除情境建议</button>
      {c.restricted?<p>独立测评期间暂停建议并隐藏提示记录。</p>:<>
      {workspace&&<p><a href="#impact" onClick={()=>props.select('review18')}>{c.tracking?'查看建议后的变化':'在成长复盘中开启建议跟踪'} →</a></p>}
      <h3>最近 28 天</h3>
      <p>已返回 {c.history.length} 条 · 标记有帮助 {c.history.filter(r=>r.response==='useful').length} 条。工具返回建议不代表已展示或采纳，反馈不计分。</p>
      {c.history.slice(0,limit).map(item=><Entry key={item.id} item={item} {...props}/>)}
      {limit<c.history.length&&<button className="muted" onClick={()=>show(limit+5)}>更多情境建议</button>}
      </>}
    </>}
  </section>
}
