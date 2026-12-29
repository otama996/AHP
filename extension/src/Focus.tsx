import {useEffect,useRef,useState} from 'react'
import './focus.css'

type Block = {
  task:string,seq:number,step:string,limit:number,elapsed:number,started:string,paused:boolean,
  interruptions:number,pauses:number,returns:number[],reason?:string,ended?:string
}
type Signal = {reason:'break'|'return'|'revise',task:string,count:number}
type Trace = Signal & {at:string,response:string|null,seq:number}
type Task = {id:string,title:string,criterion:string,rev:number,state:string,source:string}
type Send = (action:string,fields?:Record<string,string|number>)=>Promise<boolean>
export type FocusData = {enabled:false,rev:number} | {
  enabled:true,rev:number,prompts:boolean,mutedUntil:string|null,mutedSeconds:number,
  notice:(Signal & {expiresIn:number})|null,active:Block|null,recent:Block[],trace:Trace[],
  totals:{blocks:number,seconds:number,interruptions:number,returns:number}
}

const pad=(n:number)=>String(n).padStart(2,'0')
export function clock(n:number){
  return pad(Math.floor(n/60))+':'+pad(n%60)
}
const stamp=(iso:string)=>new Date(iso).toLocaleString('zh-CN',{hour12:false})
const endings:Record<string,string>={stop:'主动结束',elapsed:'计时到点',assessment:'进入测评',submit:'提交验收',
  done:'练习完成',finish:'任务完成',cancel:'任务取消',disable:'停用计时'}
const reactions:Record<string,string>={helpful:'有帮助',dismiss:'已忽略',mute:'已静音'}
function why(s:Signal){
  if(s.reason==='return')return '本段已中断 '+s.count+' 次'
  if(s.reason==='revise')return '同一任务已返工 '+s.count+' 次'
  return s.count+' 分钟计时结束'
}
function tip(s:Signal,step?:string){
  if(s.reason==='return')return step?'先回到这一步，暂时放下其他事项。':'先对照验收标准，只做一个能验证的小步骤。'
  if(s.reason==='revise')return '先写出上次未通过的条件，下一段只验证这个条件。可以试试 10 分钟短段。'
  return '保存进度，记下回来时的第一步，再休息一下。任务仍可继续。'
}

export function useClock(data:FocusData,send?:Send){
  const latest=useRef(send)
  latest.current=send
  const [tick,setTick]=useState(0)
  useEffect(()=>{
    setTick(0)
    if(!data.enabled)return
    const a=data.active
    const due=Math.min(a&&!a.paused?a.limit-a.elapsed:Infinity,
      data.notice?.expiresIn??Infinity,data.mutedSeconds||Infinity)
    if(!Number.isFinite(due))return
    const since=Date.now()
    let next=due
    const id=window.setInterval(()=>{
      const elapsed=Math.max(0,Math.floor((Date.now()-since)/1000))
      setTick(elapsed)
      if(elapsed>=next && !document.hidden){
        next=elapsed+15
        void latest.current?.('view')
      }
    },1000)
    return ()=>window.clearInterval(id)
  },[data])
  return tick
}

export function Focus({data:d,tasks,send,workspace}:{data:FocusData,tasks:Task[],send:Send,workspace?:boolean}){
  const [selected,select]=useState('')
  const [step,edit]=useState('')
  const [minutes,duration]=useState(()=>d.enabled?String((d.active?.limit??d.recent[0]?.limit??1500)/60):'25')
  const tick=useClock(d,send)
  const act=(action:string,fields:Record<string,string|number>={})=>send('focus_'+action,{rev:d.rev,...fields})
  const title=(id:string)=>tasks.find(t=>t.id===id)?.title??'任务已不可用'
  const clear=()=>{if(window.confirm('清除本项目的专注计时、提醒历史及专注实验？原任务、验收记录和成长评分会保留。'))
    void act('clear',{value:'erase-focus'})}
  const lastLimit=d.enabled?d.active?.limit??d.recent[0]?.limit:undefined
  useEffect(()=>{
    if(!d.enabled){edit('');select('');duration('25')}
    else if(lastLimit)duration(String(lastLimit/60))
  },[d.enabled,lastLimit])
  useEffect(()=>{
    if(selected&&!tasks.some(t=>t.id===selected&&t.state==='active')&&d.enabled&&!d.active){
      select('');edit('')
    }
  },[selected,tasks,d])
  if(!d.enabled)return <details className="focusOpt5" open={workspace}>
    <summary>专注计时与主动提醒 · 未启用</summary>
    <p>手动选择一个任务后开始计时。只在本机记录当前步骤、计时、中断和关联任务的返工次数。页面提醒另行开启。不会监控其他标签页、键盘或聊天内容。</p>
    <button onClick={()=>act('enable')}>启用本机专注计时</button>
    {d.rev>0&&<button className="muted" onClick={clear}>清除专注记录</button>}
  </details>
  const a=d.active, n=d.notice
  const active=tasks.find(t=>t.id===a?.task)
  const eligible=tasks.filter(t=>t.state==='active'&&['manual','verify-v1','reasoning-v1'].includes(t.source))
  const assessing=tasks.some(t=>t.source.startsWith('logic-')&&t.state==='active')
  const target=eligible.find(t=>t.id===selected)??eligible[0]
  const remain=a?Math.max(0,a.limit-a.elapsed-(a.paused?0:tick)):0
  const taskAction=(action:string)=>active&&send(action,{task:active.id,rev:active.rev})
  const total=d.totals
  return <section className="focus5" aria-label="专注工作台">
    <div className="lessonHead"><h3>专注工作台</h3>
      <small>{d.mutedUntil?'静音至 '+stamp(d.mutedUntil):d.prompts?'页面提醒已开启':'页面提醒已关闭'}</small>
    </div>
    {n&&tick<n.expiresIn&&!assessing&&<div className="cue5" role="status">
      <b>{why(n)} · {title(n.task)}</b>
      <p>{tip(n,a?.step)} {n.reason==='return'&&a?.step}</p>
      {n.reason==='revise'&&<button onClick={()=>{select(n.task);duration('10');edit('');void act('helpful')}}>选用 10 分钟计划</button>}
      <button className="muted" onClick={()=>act('helpful')}>有帮助</button>
      <button className="muted" onClick={()=>act('dismiss')}>忽略这次</button>
    </div>}
    {a&&active?<div className="running5">
      <div className="clock5">
        <small>{a.paused?(active.state==='interrupted'?'中断中':'已暂停'):'剩余时间'}</small>
        <strong role="timer">{clock(remain)}</strong>
        <progress max={a.limit} value={a.limit-remain}/>
        <div>{a.limit/60} 分钟 · 中断 {a.interruptions} 次</div>
      </div>
      <div><small>{active.title}</small><h3>{a.step||active.criterion}</h3>
        {a.step&&<p>验收 · {active.criterion}</p>}
        {a.paused?<button onClick={()=>taskAction('resume')}>继续本段</button>:<>
          <button onClick={()=>taskAction('pause')}>暂停本段</button>
          <button className="muted" onClick={()=>taskAction('interrupt')}>本段中断</button>
        </>}
        <button className="muted" onClick={()=>act('stop')}>结束计时</button>
        <p>暂停、中断与任务同步。结束计时不会提交任务。</p>
      </div>
    </div>:assessing?<p>独立测评期间暂停提供专注计时和提醒。</p>:target?<>
      <div className="setup5">
        <label>专注任务<select value={target.id} onChange={e=>{select(e.target.value);edit('')}}>
          {eligible.map(t=><option key={t.id} value={t.id}>{t.title}</option>)}
        </select></label>
        <label>计划时长<select value={minutes} onChange={e=>duration(e.target.value)}>
          {[10,25,45].map(m=><option key={m} value={m}>{m} 分钟</option>)}
        </select></label>
      </div>
      <label>这段只做什么（可选）<input value={step} maxLength={80} placeholder={target.criterion}
        onChange={e=>{select(target.id);edit(e.target.value)}}/></label>
      <button onClick={async()=>{
        if(await act('start',{task:target.id,title:step,value:minutes})){edit('');select(target.id)}
      }}>开始专注</button>
    </>:<p>{workspace?<>先去<a href="#tasks">任务清单</a>或<a href="#practice">推理训练</a>开始或恢复任务。</>:'在下方开始一个个人任务或推理练习，也可以恢复已暂停的任务。'}</p>}
    <div className="controls5">
      <button className="muted" onClick={()=>act(d.prompts?'prompt_off':'prompt_on')}>
        {d.prompts?'关闭页面提醒':'开启页面提醒'}</button>
      {d.prompts&&<button className="muted" onClick={()=>act(d.mutedUntil?'unmute':'mute')}>
        {d.mutedUntil?'取消静音':'静音 30 分钟'}</button>}
      <p>仅在本页提示计时到点、反复中断后恢复和多次返工。至少间隔 10 分钟，24 小时最多 3 次。进入独立测评会结束本段。</p>
    </div>
    <details className="review5">
      <summary>近 7 天 · 已结束 {total.blocks} 段 · 计时 {Math.floor(total.seconds/60)} 分钟 · 中断 {total.interruptions} 次</summary>
      <p>记录了 {total.returns} 次中断后恢复。计时只表示任务运行时长，关闭页面后仍按时间推算。它不能测量注意力，不改变任何评分。</p>
      <h4>最近的专注记录</h4>
      {d.recent.map(s=><div className="entry6" key={s.seq}>
        <b>{title(s.task)} · {endings[s.reason??'']} · {clock(s.elapsed)}</b>
        {s.step&&<div>{s.step}</div>}
        <p>计时记录 {s.seq} · {stamp(s.started)} · 暂停 {s.pauses} 次 · 中断 {s.interruptions} 次
          {s.returns.length>0&&' · 恢复用时 '+s.returns.map(t=>clock(t)).join('、')}</p>
      </div>)}
      <h4>最近的提醒依据</h4>
      {d.trace.map((s,i)=><div key={i} className="entry6">
        <b>{why(s)} · {s.response?reactions[s.response]:'未反馈'}</b>
        <p>{stamp(s.at)} · {title(s.task)}</p>
      </div>)}
      <p>各显示最近 10 条。提醒按触发时间记录，不能证明已看到或产生改善。</p>
    </details>
    <details><summary>专注记录与授权</summary>
      <p>停用后停止计时、提醒及进行中的专注实验，保留历史。清除时也会删除专注实验。原任务的中断和验收仍保留。专注记录不通过 Codex 工具共享。</p>
      <button className="muted" onClick={()=>act('disable')}>停用专注计时</button>
      <button className="muted" onClick={clear}>清除专注记录</button>
    </details>
  </section>
}
