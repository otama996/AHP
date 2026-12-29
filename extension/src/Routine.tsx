import type {Send} from './Coach'
import './routine.css'

const names={test:'独立测评',lesson:'推理示例',drill:'专项练习',field:'关联任务验收',task:'任务验收',dialog:'对话行为'}
const labels={done:'有记录',past:'无记录',planned:'安排',rest:'休息',free:'留白'}
const choices={lighter:'减少一天',keep:'保持目标',more:'增加一天',auto:'自动调整'}
type Entry={kind:keyof typeof names,task:string,day:string,rev:number|null}
type Week={start:string,end:string,goal:number,completed:number,items:Entry[],rating:keyof typeof choices|null}
type Day={day:string,status:keyof typeof labels,review:boolean}
type Preview={start:string,end:string,sessions:{day:string,label:string,review:boolean}[]}
type Step={page:'practice'|'tasks'|'drills',label:string,reason:string,task:string|null,target:string|null}
type Active={enabled:true,rev:number,today:string,start:string,number:number,focus:string,rest:boolean,
  midnight:string,current:Week,history:Week[],calendar:Day[],preview:Preview[],reason:string,next:Step|null,
  reviewDue:string|null,reviewLabel:string|null,totalDays:number,totalEvents:number}
export type Schedule=Active|{enabled:true,rev:number,clockError:true}|{enabled:false,rev:number}
const day=(iso:string)=>iso.slice(5).replace('-','/')
const range=(w:Week|Preview)=>day(w.start)+' – '+day(w.end)

function Activity({week:w}:{week:Week}){
  return <details className="log11">
    <summary>{range(w)}　{w.completed} / {w.goal} 天 · {w.items.length} 项记录{w.rating?' · '+choices[w.rating]:''}</summary>
    {w.items.length===0&&<p>没有完成记录。</p>}
    {w.items.map(e=><div key={e.task}><b>{day(e.day)}　{names[e.kind]}</b>
      <span>{e.kind==='dialog'?'Codex 观察 '+e.task.slice(0,8):'任务 '+e.task.slice(0,8)+' / 记录 '+e.rev}</span></div>)}
  </details>
}

export function Routine({data:d,send,select}:{data?:Schedule,send:Send,select:(id?:string)=>void}){
  const act=(op:string,value='')=>send('routine_'+op,{rev:d?.rev??0,value,
    plan:d&&'today' in d&&['focus','review','rest'].includes(op)?d.today:''})
  const clear=!!d?.rev&&<button className="muted" onClick={()=>{
    if(window.confirm('清除本项目的计划设置与周复盘选择？原测评、任务和实战记录会保留。'))void act('clear','erase-routine')
  }}>清除计划记录</button>
  const disable=<button className="muted" onClick={()=>act('disable')}>停用成长计划</button>
  if(!d?.enabled)return <section className="welcome11">
    <small>本机计划 · 自愿启用</small>
    <h2>从每周三个活跃日开始</h2>
    <p>通过日常任务验收或授权的对话行为积累记录，无需答题。每天最多计一次，七天后按实际完成情况调整目标。你可以休息、选择方向或更改节奏。</p>
    <p>启用当日的已有完成记录也计入。只在本机保存计划设置与周复盘选项，不会启动任务、发送通知或共享到 Codex。停用后重新开启将从当天开始新周期。</p>
    <button onClick={()=>act('enable')}>启用本机成长计划</button>{clear}
  </section>
  if('clockError' in d)return <section><p role="alert">本机日期早于最近的计划记录。请检查日期后刷新。</p>{disable}{clear}</section>
  const prev=d.history[0]
  const w=d.current
  const current=d.calendar.find(r=>r.day===d.today)
  const step=d.next
  const title=d.rest?'今天休息':current?.status==='done'?'今天已有完成记录':step?.label??'今天留白'
  const subtitle=d.rest?'保留原有进度，明天重新安排。':current?.status==='done'?'今天继续工作也只计一个活跃日。':
    step?.reason??'没有额外任务。你仍可按自己的节奏工作。'
  return <div className="routine11">
    <section className="week11">
      <div className="lessonHead"><b>第 {d.number} 周　{range(w)}</b><small>本周期累计 {d.totalDays} 天 · {d.totalEvents} 项</small></div>
      <div className="score11"><strong>{w.completed}</strong><span> / {w.goal} 个活跃日</span></div>
      <div className="days11" aria-label="七天安排">{d.calendar.map((r,i)=>
        <div key={r.day} className={r.status} aria-current={r.day===d.today?'date':undefined}>
          <small>{r.day===d.today?'今天':day(r.day)}</small>
          <b>{labels[r.status]}</b>
          {r.review&&<span>复测</span>}
        </div>)}</div>
      <p>{d.reason}</p>
    </section>
    <div className="split11">
      <section className="next11">
        <small>今日安排　 /　 {day(d.today)}</small>
        <h2>{title}</h2><p>{subtitle}</p>
        {step&&<a href={'#'+step.page} onClick={()=>select(step.target??(step.task?'task-'+step.task:undefined))}>查看安排 →</a>}
        {(d.rest||step)&&<button className="muted" onClick={()=>act('rest',d.rest?'off':'on')}>{d.rest?'恢复今日安排':'今天休息'}</button>}
        {d.reviewDue&&<p className="deadline11">{d.reviewLabel} · {new Date(d.reviewDue).toLocaleString('zh-CN',{hour12:false})} 后开放。休息不改变复测时间。</p>}
      </section>
      <section><label>专项练习方向<select value={d.focus} onChange={e=>act('focus',e.target.value)}>
        <option value="auto">实际任务优先（默认）</option><option value="logic">逻辑推理</option>
        <option value="ai">AI 使用效率</option><option value="check">独立验证</option></select></label>
        <p>仅在选择专项方向后安排相应练习。已经开始的测评和任务可继续。</p>
      </section>
    </div>
    <section>
      <h2>四周预览</h2>
      <p>按本周目标推算。复测以实际开放时间为准，其他方向会随新记录和周复盘调整。</p>
      <div className="preview11">{d.preview.map((w,i)=><div key={w.start}>
        <b>{i===0?'本周剩余':'第 '+(d.number+i)+' 周'}</b><small>{range(w)}</small>
        {w.sessions.map(s=><div className={s.review?'due11':''} key={s.day}>
          <time dateTime={s.day}>{day(s.day)}</time><span>{s.label}</span>
        </div>)}
        {!w.sessions.length&&<p>本周没有剩余安排</p>}
      </div>)}</div>
    </section>
    <section className="recap11">
      <h2>每周复盘</h2>
      <a href="#weekly">查看成长周报 →</a>
      {prev?<><p>上周完成 {prev.completed} / {prev.goal} 天，共 {prev.items.length} 项。选择本周节奏，可在本周内更正。</p>
        {Object.entries(choices).map(([key,text])=><button key={key} aria-pressed={prev.rating===key}
          className={prev.rating===key?'':'muted'} onClick={()=>act('review',key)}>{text}</button>)}
        <p role="status">{prev.rating?'已记录 · '+choices[prev.rating]:'尚未选择 · 暂按完成情况安排'}。以原目标为基准，每周 2 至 5 天。</p>
      </>:<p>这周到 {w.end} 结束，次日开放复盘。未选择时按完成情况安排，目标不会自动增加。</p>}
      <Activity week={w}/>
      {d.history.map(history=><Activity week={history} key={history.start}/>)}
    </section>
    <details className="rules11"><summary>计数规则与计划设置</summary>
      <p>按本机日历，从启用日开始每七天一周。验收任务、授权的对话行为和自选练习会留下记录。同一天只计一次。显示本周和最近四周的依据。</p>
      <p>自动模式下，比上周目标少完成至少两天时减少一天。活跃日会根据剩余目标和复测时间重新分配。未完成没有扣分。停用后重新开启会开始新周期，清除仅删除计划设置和复盘选择。</p>
      {disable}{clear}
    </details>
  </div>
}
