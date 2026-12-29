import type {Send} from './Coach'
import './strategy.css'

type Ref={task:string,started:string,ended:string,met:boolean}
type Sample={hits:number,total:number,days:number,missedDays:number,refs:Ref[]}
type Basis={tag:string,title:string,metric:string,topic:string,gap:string,tip:string,group:string,source:string,before:Sample}
type Offer=Basis&{phase:'offer',choices:number}
type Guide={status:'manual'}|{status:'ready'|'waiting'|'muted'|'settings'|'external'|'clock',tag:string,
  enabled:boolean,until:string|null,event:'deliver'|'request',action:string}
type Effort={reworked:number,redos:number,perTask:number,timed:number,timedDays:number,medianSeconds:number|null}
type Follow=Basis&{phase:'active'|'closed',started:string,end:string,after:Sample,delta:number|null,guide?:Guide,
  efficiency?:{before:Effort,after:Effort}}
const limits={
  paused:'所选项目当前不可用。暂停期间不显示任务记录，观察截止时间保持不变。',
  clock:'本机时间早于观察起点。请核对时间后刷新。',
  expired:'原对照期已超出长期记忆的可用范围。已停止比较。',
  changed:'更正或排除后，原始记录已不足以支持该策略。可在长期记忆中核对依据。'
}
export type StrategyData=Offer|Follow|{phase:'stable'|'collect',total:number,days:number}|{phase:keyof typeof limits,tag:string}
type Select=(id?:string)=>void
const date=(s:string)=>new Date(s).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})
const rate=(s:Sample)=>s.total?Math.round(1000*s.hits/s.total)/10:null

function Column({name,data:d,select,gap}:{name:string,data:Sample,select:Select,gap:string}){
  const pct=rate(d)
  return <div className="period22">
    <div className="line22"><b>{name}</b><span>{d.days} 天有验收</span></div>
    <div className="line22"><strong>{pct===null?'—':pct+'%'}</strong><span>{d.hits} / {d.total} 项符合</span></div>
    <div className="bar22"><i style={{width:(pct??0)+'%'}}/></div>
    {d.total>0?<details>
      <summary>核对 {d.total} 项依据</summary>
      {d.refs.map(r=><div className="case22" key={r.task}>
        <a href="#tasks" onClick={()=>select('evidence-'+r.task)}>任务 {r.task.slice(0,8)} ↗</a>
        <span>{r.met?'符合目标':gap}</span>
        <small>{date(r.started)} 开始 · {date(r.ended)} 验收</small>
      </div>)}
    </details>:<p>等待符合条件的验收记录</p>}
  </div>
}

function Verdict({data:d}:{data:Follow}){
  if(d.phase==='active')return <p role="status">观察至 {date(d.end)}。期满后，两期各有至少 5 项并覆盖 3 个验收日才显示差值。</p>
  if(d.delta===null)return <p role="status">观察期已结束，后期记录不足 5 项或未覆盖 3 个验收日，暂不判断变化。</p>
  return <div className="result22" role="status"><b>{d.delta===0?'两期持平':'目标符合率'+(d.delta>0?'上升 ':'下降 ')+Math.abs(d.delta)+' 个百分点'}</b>
    <p>{d.delta>0?'下一次同类任务可沿用这一步，并继续核对交付质量。':d.delta<0?'先对照两期任务难度与缺失记录，再决定是否调整方法。':'可以核对未达标的任务，看看是否需要缩小改动范围。'}</p>
  </div>
}

function Efficiency({data:d}:{data:Follow}){
  if(d.phase!=='closed'||d.delta===null||!d.efficiency)return null
  const {before:b,after:a}=d.efficiency
  const timed=b.medianSeconds!==null&&a.medianSeconds!==null
  return <section className="effort30" aria-label="返工与计时对比">
    <h3>同类任务的返工与计时</h3>
    <table>
      <thead><tr><th scope="col">验收记录</th><th scope="col">前 14 天</th><th scope="col">后 14 天</th></tr></thead>
      <tbody>
        <tr><th scope="row">有返工的任务</th><td>{b.reworked} / {d.before.total}</td><td>{a.reworked} / {d.after.total}</td></tr>
        <tr><th scope="row">返工总次数</th><td>{b.redos}</td><td>{a.redos}</td></tr>
        <tr><th scope="row">每项平均返工</th><td>{b.perTask} 次</td><td>{a.perTask} 次</td></tr>
        <tr><th scope="row">有计时的任务</th><td>{b.timed} / {d.before.total}</td><td>{a.timed} / {d.after.total}</td></tr>
        {timed&&<tr><th scope="row">每项计时中位数</th><td>{b.medianSeconds} 秒</td><td>{a.medianSeconds} 秒</td></tr>}
      </tbody>
    </table>
    <p>{timed?'每项先合计有效计时，再取中位数。计时可能只覆盖部分工作。':'两期各需至少 5 项有效计时，覆盖 3 个验收日，才能比较时长。缺失计时不算零。'} 任务难度和核验方式也会影响返工，不能据此推算节省的工时。</p>
  </section>
}

function Guidance({guide:g,end,send,select}:{guide:Guide,end:string,send:Send,select:Select}){
  if(g.status==='manual')return <p>手动任务没有可匹配的 Codex 项目和类别，仅在本机观察。</p>
  const canStart=g.status==='ready'||g.status==='waiting'
  const label=g.event==='deliver'?'交付时':'开始时'
  const pastEnd=g.until&&Date.parse(g.until)>=Date.parse(end)
  const settings=<a href="#settings" onClick={()=>select(g.status==='settings'?undefined:'scene17')}>查看提醒设置与记录 →</a>
  const reason={
    settings:'如需在对话里收到建议，请先在「授权与数据」开启任务草稿和情境建议。',
    external:'跨项目伴随已关闭，本策略暂时无法在该项目中提醒。',
    muted:'伴随建议已静音，恢复前不会提醒。',
    clock:'请先核对本机时间。',
    waiting:pastEnd?'本轮剩余时间在暂停期内。':g.until?'受暂停或频率限制，最早可在 '+date(g.until)+' 提醒。':'',
    ready:''
  }[g.status]
  return <section className="guide23" aria-label="策略提醒">
    <div className="line22"><b>Codex 工作提醒</b><span>{g.enabled?g.status==='ready'?'已允许':'暂不提醒':'未开启'}</span></div>
    <p>只在本轮观察期间，针对授权后新建的同项目同类任务，{label}可向 Codex 返回下面这句话。</p>
    <blockquote>{g.action}</blockquote>
    {reason&&<p role="status">{reason}</p>}
    <small>与情境建议共用限额。每项任务最多一次，间隔至少 90 分钟，24 小时内最多两次。</small>
    <div className="line22">
      {g.enabled?<button className="muted" onClick={()=>send('strategy_guide',{plan:g.tag,value:'stop'})}>停止本轮策略提醒</button>:
        canStart&&!pastEnd&&<button onClick={()=>{
          if(window.confirm('允许本轮观察在匹配的工作步骤向 Codex 提供这句建议？这可能反映你的工作习惯。统计和依据留在本机。可以随时停止，已发出的建议无法从对话中撤回。'))
            void send('strategy_guide',{plan:g.tag,value:'share-action'})
        }}>允许本轮策略提醒</button>}
      {settings}
    </div>
    <small>停止策略提醒后仍继续本机观察，普通情境建议按原设置运行。</small>
  </section>
}

export function Strategy({data:d,send,select}:{data:StrategyData,send:Send,select:Select}){
  const clear=()=>{
    if('tag' in d&&window.confirm('清除这项策略、观察起点及相关策略提醒、反馈与跟踪？原始任务、长期记忆和评分均保留。'))
      void send('strategy_clear',{plan:d.tag,value:'remove'})
  }
  if(!('tag' in d))return <section className="strategy22 compact22">
    <b>成长策略 · {d.phase==='stable'?'尚无反复出现的信号':'正在积累依据'}</b>
    <p>{d.phase==='collect'?'近 14 天可用的一组记录有 '+d.total+' 项，覆盖 '+d.days+' 个验收日。每组至少需 5 项、3 天。':'有可比较的记录，暂未发现达到推荐门槛的重复情况。'} 正常完成工作即可，无需打卡。</p>
  </section>
  if(!('before' in d))return <section className="strategy22 compact22"><b>成长策略 · 暂停解读</b>
    <p>{limits[d.phase]}</p><button className="muted" onClick={clear}>清除当前策略</button></section>
  const missed=d.before.total-d.before.hits
  const phase={offer:'优先建议',active:'观察中',closed:'观察结束'}[d.phase]
  return <section id="strategy22" className="strategy22" tabIndex={-1} aria-label="个性化成长策略">
    <div className="line22"><small>成长策略　/　{phase}</small><span>{d.source} · {d.group}</span></div>
    <h2>{d.title}</h2>
    <p>{d.phase==='offer'?'近':'开始前的'} 14 天内有 {d.before.total} 项可用记录，其中 {missed} 项{d.gap}，分布在 {d.before.missedDays} 天。</p>
    <div className="method22"><b>下一项同类工作</b><p>{d.tip}</p></div>
    <h3>观察目标 · {d.metric}</h3>
    <div className={'samples22'+(d.phase==='offer'?' single22':'')}>
      <Column name="开始前 14 天" data={d.before} select={select} gap={d.gap}/>
      {d.phase!=='offer'&&<Column name={d.phase==='closed'?'开始后 14 天':'开始后至今'} data={d.after} select={select} gap={d.gap}/>}
    </div>
    {d.phase==='offer'?<>
      <p>点击后，在本机保留一项策略和观察起点。未来 14 天自动汇总已授权的同类任务。不会开启对话同步或向 Codex 发送新提示。</p>
      <button onClick={()=>send('strategy_start',{plan:d.tag,value:'observe-14-days'})}>开始 14 天观察</button>
    </>:<>
      <Verdict data={d}/>
      <Efficiency data={d}/>
      {d.guide&&<Guidance guide={d.guide} end={d.end} send={send} select={select}/>}
      <small>{date(d.started)} 开始　·　{date(d.end)} 截止</small>
      <div><button className="muted" onClick={clear}>{d.phase==='closed'?'清除结果并重新评估':'停止观察并清除策略'}</button></div>
    </>}
    <details><summary>为什么优先这一步</summary>
      <p>在同项目同类别中，至少 5 项、覆盖 3 天才评估。偏离目标的记录需达到一半、至少 3 项并跨 2 天。按出现天数、次数和占比依次排序。{d.phase==='offer'?'本次共有 '+d.choices+' 个方向达到门槛。':''}</p>
      <p>只看同一期内开始且验收的任务。手动任务单独汇总，难度可能不同。中断只看有有效计时的任务。未记录比较或核验也可能是漏记。记录变化无法证明策略导致改善。</p>
      <a href="#memory">核对长期记忆与排除项 →</a>
    </details>
  </section>
}

export function StrategyHint({data:d,select}:{data:Offer|Follow,select:Select}){
  return <div className="tip16"><b>{d.phase==='offer'?'优先建议':d.phase==='active'?'当前策略':'观察已结束'} · {d.title}</b>
    <p>{d.phase==='closed'?'本期已结束，可核对同类任务和前后变化。':d.tip}</p>
    <a href="#impact" onClick={()=>select('strategy22')}>查看成长策略 →</a></div>
}
