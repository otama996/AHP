import {useEffect,useRef,useState} from 'react'
import {revealRecord} from './Workbench'
import './workReview.css'

const kinds={fix:'排查修复',build:'开发实现',compare:'方案对比',write:'内容制作',review:'检查验证'}
const topics={
  redo:['交付后返工','有返工记录','无返工记录'],
  verify:['最终交付后的本人核验','记录了核验','未记录核验'],
  compare:['首次交付前的解释比较','记录了比较','未记录比较'],
  interrupt:['计时段内中断','有中断记录','无中断记录']
}
type Round={rev:number,change:number|null,tested:number[]|null,verified:number[]|null}
export type WorkReport={task:string,ended:string,kind:keyof typeof kinds|null,rounds:Round[],redos:number,
  compare:number[]|null,timers:{seq:number,seconds:number,interruptions:number,returns:number}[],
  topic:keyof typeof topics,title:string,tip:string,follow:{task:string,ended:string,hit:boolean}[]}
type Props={records:WorkReport[],select:(id:string)=>void,instant?:boolean,remembered?:boolean}
const when=(stamp:string)=>new Date(stamp).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})
const label=(r:WorkReport)=>(r.kind?kinds[r.kind]:'本机任务')+' · '+r.task.slice(0,8)

export function WorkReview({records,select,instant=false,remembered=false}:Props){
  const [chosen,choose]=useState('')
  const [closed,close]=useState(false)
  const root=useRef<HTMLElement>(null)
  const r=records.find(x=>x.task===chosen)??records[0]
  useEffect(()=>{
    if(instant&&root.current){
      root.current.focus({preventScroll:true})
      root.current.scrollIntoView({block:'nearest'})
    }
  },[instant,r.task])
  if(closed)return null
  const last=r.rounds.at(-1)!
  const verified=last.verified
  const checks=verified===null?'无可用证据':verified.length?'有核验记录':'未记录核验'
  const before=r.rounds.slice(0,-1).some(x=>x.verified?.length)
  const interrupts=r.timers.reduce((total,t)=>total+t.interruptions,0)
  const target=(task:string,pos?:number)=>{
    const id=pos?'step-'+task+'-'+pos:'evidence-'+task
    return {href:'#tasks',onClick:()=>{
      if(location.hash!=='#tasks'){select(id);return}
      revealRecord(id)
    }}
  }
  const signal=(items:number[]|null)=>items===null?'无可用证据':items.length?
    items.map(pos=><a className="step21" key={pos} {...target(r.task,pos)}>步骤 {pos}</a>):'未记录'
  return <section className="work21" tabIndex={-1} ref={root} aria-label={instant?'本次验收复盘':'近 28 天工作复盘'}>
    <div className="row21"><div>
      <small>{instant?'本人已验收':'近 28 天 · '+records.length+' 项可复盘'}</small>
      <h2>{instant?'本次验收复盘':'真实工作复盘'}</h2>
    </div>
    {instant?<button className="muted" onClick={()=>close(true)}>收起本次复盘</button>:
      <select aria-label="选择已验收任务" value={r.task} onChange={e=>choose(e.target.value)}>
        {records.map(x=><option value={x.task} key={x.task}>{when(x.ended)}　{label(x)}</option>)}
      </select>}
    </div>
    <div className="row21"><span>{instant?label(r)+'　·　'+when(r.ended)+' 验收':'按本人验收时间排列'}</span><a {...target(r.task)}>核对任务过程 ↗</a></div>
    <div className="stats21">
      <div><span>交付与返工</span><b>{r.rounds.length} 轮 · {r.redos} 次返工</b></div>
      <div><span>首次交付前比较解释</span><b>{r.compare===null?'无可用证据':r.compare.length?'有比较记录':'未记录比较'}</b></div>
      <div><span>最终交付后本人核验</span><b>{checks}</b></div>
      <div><span>专注计时</span><b>{r.timers.length?r.timers.length+' 段 · '+interrupts+' 次中断':'无可用计时'}</b></div>
    </div>
    <div className="action21">
      <small>下次试试</small><h3>{r.title}</h3>
      {before&&verified?.length===0&&<p>较早版本有本人核验记录，最后一次交付后尚未记录新的核验。</p>}
      <p>{r.tip}</p>
    </div>
    <details key={r.task}><summary>逐轮核对依据 · {r.rounds.length} 轮交付</summary>
      <p>记录号对应任务的「过程与证据」，步骤号按第一条记录内的伴随时间线排列。首次交付前比较解释　{signal(r.compare)}</p>
      {r.rounds.map((x,i)=><div className="round21" key={x.rev}>
        <b>第 {i+1} 轮</b>
        <span>交付 · 记录 {x.rev}{x.change?'　返工 · 记录 '+x.change:''}</span>
        <span>助手自测　{signal(x.tested)}</span><span>本人核验　{signal(x.verified)}</span>
      </div>)}
      {r.timers.map(x=><div className="time21" key={x.seq}>计时 {x.seq}　有效 {x.seconds} 秒 · 中断 {x.interruptions} 次 · 已恢复 {x.returns} 次</div>)}
      <p>本人验收、助手自测和本人核验分别计算。未记录可能是漏记。计时中断不能直接反映个人专注能力。</p>
    </details>
    {!instant&&r.kind&&<div className="after21">
      <div className="row21"><b>后续同类任务 · {topics[r.topic][0]}</b><small>{r.follow.length} / 3 项</small></div>
      {r.follow.map(x=><div className="row21" key={x.task}><a {...target(x.task)}>任务 {x.task.slice(0,8)} ↗</a>
        <span>{when(x.ended)} 验收　{topics[r.topic][x.hit?1:2]}</span></div>)}
      <p>按验收时间查看同项目、同类别接下来最多三项有可用记录的任务。任务可能同时进行，无法据此判断建议是否有效。</p>
    </div>}
    {instant?<p>{remembered?<a href="#impact">在成长复盘中回看 →</a>:'仅本次显示。刷新后可在任务清单核对原始步骤。'}</p>:
      <p>只使用长期记忆允许的记录。<a href="#memory">核对或排除依据 →</a></p>}
  </section>
}
