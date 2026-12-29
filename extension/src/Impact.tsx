import {useState} from 'react'
import './impact.css'

type Measure={n:number,value:number|null,yes?:number}
const categories={build:'开发与调试',study:'学习与研究',work:'写作与规划',other:'其他'}
const approaches={unknown:'未记录',solo:'独立完成，未用 AI',first:'先自行尝试，再用 AI',assisted:'先参考 AI，再动手'}
const checks={unknown:'未记录',yes:'做过独立核验',no:'没有独立核验'}
const transfer={unknown:'未记录',alone:'在新任务中独立复用',guided:'需要提示才能复用',no:'尚未复用'}
const appliedOptions={unknown:'未记录',alone:'独立使用了方法',guided:'借助提示使用',no:'本次没有使用'}
const labels={once:'首次验收通过',solo:'未用 AI 独立完成',first:'先自行尝试（含独立完成）',checked:'使用 AI 后独立核验',aiOnce:'AI 任务首次验收通过',minutes:'AI 任务耗时中位数',turns:'AI 对话轮数中位数',reuse:'延迟独立复用'}
type Key=keyof typeof labels
type Note={kind:keyof typeof categories,approach:keyof typeof approaches,checked:keyof typeof checks,
  minutes:number|null,turns:number|null,reuse:keyof typeof transfer,applied?:keyof typeof appliedOptions}
type Item={task:string,at:string,rev:number,due:boolean,dueAt:string,note:Note|null,updated:string|null,revisions:number,skill?:string}
type Outcome='minutes'|'turns'|'once'|'checked'
type Group=Record<Outcome,Measure>&{ids:string[]}
type Match={kind:keyof typeof categories,approach:keyof typeof approaches,before:Group,after:Group,
  delta:Partial<Record<Outcome,number>>,status:string}
type Skill={skill:string,since:string,ids:string[],known:number,used:number,alone:number,due:number,reported:number,
  reused:number,again:string[],comparisons:Match[]}
export const pendingReview=(r:Item)=>r.due&&r.note?.applied!=='no'&&(!r.note||r.note.reuse==='unknown')
type Summary=Record<Key,Measure>&{tasks:number,reported:number,ai:number,ids:string[]}
type Comparison={previous:Summary,current:Summary,changes:Partial<Record<Key,number>>,interpretation:string}
type Period={blocks:number,seconds:number,interruptions:number,rate:number|null,recovery:Measure,refs:number[]}
type Style={style:string,label:string,completed:number,eligible:number,reuse:Measure,helpful:Measure,ids:string[]}
type Method={method:string,title:string,rows:Style[],preferred:string|null,label:string|null}
type Reasoning={available:boolean,series:{label:string,score:number,at:string,transfer:boolean}[],
  baseline:boolean,delta:number|null,span:number|null,transfer:Measure}
type Data={enabled:true,rev:number,version:string,at:string,adapt:boolean,items:Item[],
  focus:Record<string,{current:Period,previous:Period}>|null,
  windows:Record<string,Record<string,Comparison>>,guidance:Method[],partner:boolean,reasoning:Reasoning,transfers?:Skill[]}
export type ImpactData={enabled:false,rev:number}|Data
type Send=(action:string,fields?:Record<string,string|number>)=>Promise<boolean>
type Act=(action:string,value?:string,task?:string)=>Promise<boolean>
const date=(v:string)=>new Date(v).toLocaleDateString('zh-CN')
const time=(v:string)=>new Date(v).toLocaleString('zh-CN',{hour12:false})
const sign=(v:number)=>v>0?'+'+v:String(v)
const fraction=(m:Measure)=>m.n?m.yes+' / '+m.n:'—'
const amount=(m:Measure)=>m.n?(m.yes===undefined?m.value+'（'+m.n+' 项）':m.value+'%（'+fraction(m)+'）'):'—'
const short=(s:string)=>s.slice(0,8)

function ReviewForm({item:r,act}:{item:Item,act:Act}){
  const [kind,setKind]=useState<string>(r.note?.kind??'')
  const [approach,setApproach]=useState<string>(r.note?.approach??'unknown')
  const [checked,check]=useState<string>(r.note?.checked??'unknown')
  const [reuse,mark]=useState<string>(r.note?.reuse??'unknown')
  const [applied,apply]=useState<string>(r.note?.applied??'unknown')
  const [minutes,duration]=useState(r.note?.minutes?.toString()??'')
  const [turns,count]=useState(r.note?.turns?.toString()??'')
  const ai=approach==='first'||approach==='assisted'
  const valid=(s:string,max:number)=>!s||(/^[1-9]\d*$/.test(s)&&Number(s)<=max)
  const invalid=!valid(minutes,10080)||(ai&&!valid(turns,999))
  const choices=(values:Record<string,string>)=>Object.entries(values).map(([k,v])=><option value={k} key={k}>{v}</option>)
  const mayRevisit=!r.skill||applied==='alone'||applied==='guided'
  const value=JSON.stringify({kind,approach,checked,minutes:minutes?Number(minutes):null,
    turns:ai&&turns?Number(turns):null,reuse:r.due&&mayRevisit?reuse:'unknown',applied:r.skill?applied:undefined})
  return <div className="impactForm">
    <p>任务 {short(r.task)} · 验收记录 {r.rev} · {time(r.at)} · 返工 {r.revisions} 次</p>
    {r.skill&&<div className="action10"><b>实战迁移 · {r.skill}</b>
      <label>本次实际使用情况<select value={applied} onChange={e=>apply(e.target.value)}>{choices(appliedOptions)}</select></label>
      {!mayRevisit&&<p>只有记录了实际使用的任务参与方法对比与复用统计。保存为未记录或未使用会清除本条复用反馈。</p>}
    </div>}
    <div className="impactFields">
      <label>任务类别<select value={kind} onChange={e=>setKind(e.target.value)}>
        <option value="">请选择类别</option>{choices(categories)}</select></label>
      <label>完成方式<select value={approach} onChange={e=>setApproach(e.target.value)}>{choices(approaches)}</select></label>
      <label>成果核验<select value={checked} onChange={e=>check(e.target.value)}>{choices(checks)}</select></label>
      <label>本人投入分钟数<input type="number" min={1} max={10080} placeholder="可留空" value={minutes} onChange={e=>duration(e.target.value)}/></label>
      {ai&&<label>AI 对话轮数<input type="number" min={1} max={999} placeholder="可留空" value={turns} onChange={e=>count(e.target.value)}/></label>}
      {r.due&&mayRevisit&&<label>完成至少 7 天后，是否复用过方法<select value={reuse} onChange={e=>mark(e.target.value)}>{choices(transfer)}</select></label>}
    </div>
    {!r.due&&mayRevisit&&<p>到 {time(r.dueAt)} 后可记录在新任务中的复用情况。</p>}
    {invalid&&<p role="alert">请填写正整数或留空。单项耗时最多 10080 分钟，对话最多 999 轮。</p>}
    <button disabled={!kind||invalid} onClick={()=>act('note',value,r.task)}>{r.note?'更新复盘':'保存复盘'}</button>
    {r.note&&<button className="muted" onClick={()=>{
      if(window.confirm('删除这条自述复盘？原任务和验收证据将保留。'))void act('remove','',r.task)
    }}>删除这条复盘</button>}
    {r.updated&&<small>已保存 · {time(r.updated)}</small>}
  </div>
}

function Guidance({data:d,act}:{data:Data,act:Act}){
  return <details className="impactSection">
    <summary>指导方式对照 · {d.guidance.length} 类已完成练习</summary>
    {!d.partner&&<p>需要启用本机伙伴才能关联指导方式。关闭期间不读取伙伴反馈用于对照。</p>}
    {d.partner&&<>
      <p>按相同练习汇总全部历史。分母只含已评价或已复盘的任务，取消与未填项不算失败。</p>
      {d.guidance.map(g=><div className="styleImpact" key={g.method}>
        <b>{g.title}</b>
        {g.rows.map(s=><div key={s.style} className="styleRow">
          <div><b>{s.label}</b><p>完成 {s.completed} 项 · 满七天 {s.eligible} 项</p></div>
          <div>有帮助 {fraction(s.helpful)}<br/>独立复用 {fraction(s.reuse)}</div>
          <small>任务 {s.ids.map(short).join('、')}</small>
        </div>)}
        <p>{g.label?'可优先尝试「'+g.label+'」。结果可能受到任务难度和选择偏差影响。':'样本、覆盖率或差异不足，暂不优先推荐。'}</p>
      </div>)}
      <p>至少两种指导方式各有 3 条延迟反馈，覆盖各自已满七天任务的三分之二，且前两者相差至少 20 个百分点，才提供试用建议。手动偏好优先。</p>
    </>}
    {(d.partner||d.adapt)&&<button className="muted" onClick={()=>act('adapt',d.adapt?'off':'on')}>
      {d.adapt?'停止参考复用结果':'允许自动模式参考复用结果'}</button>}
  </details>
}

const outcomes:Record<Outcome,string>={minutes:'耗时中位数（分钟）',turns:'AI 轮数中位数',once:'首次验收通过',checked:'独立核验'}
function TransferResults({rows,title,jump}:{rows:Skill[],title:(id:string)=>string,jump:(id:string)=>void}){
  const [name,choose]=useState('')
  const row=rows.find(r=>r.skill===name)??rows[0]
  const evidence=(ids:string[])=>ids.length?ids.map(id=><button key={id} className="muted"
    onClick={()=>jump(id)}>{short(id)} · {title(id)}</button>):'暂无记录'
  return <details className="impactSection transfer10" open>
    <summary>实战迁移 · {rows.length} 项方法</summary>
    <label>查看实战方法<select value={row.skill} onChange={e=>choose(e.target.value)}>
      {rows.map(r=><option key={r.skill}>{r.skill}</option>)}
    </select></label>
    <div className="metrics10">
      <div><small>已关联并验收</small><strong>{row.ids.length} 项</strong>使用情况已填 {row.known} 项</div>
      <div><small>实际使用 · 自述</small><strong>{row.used} 项</strong>独立使用 {row.alone} 项</div>
      <div><small>七天回访 · 自述独立复用</small><strong>{row.reported?row.reused+' / '+row.reported:'—'}</strong>
        可回访 {row.due} 项 · 已填 {row.reported} 项</div>
    </div>
    <p>首次使用并验收满七天后，另有 {row.again.length} 项新建任务记录了独立使用。以任务创建时间核对，方法使用情况由本人填写。</p>
    <details><summary>核对关联任务和后续实战</summary>
      <p>点击任务进入复盘。</p>{evidence(row.ids)}
      <p>满七天后新建并独立使用</p>{evidence(row.again)}
    </details>
    {!row.comparisons.length&&<p>暂无可比任务。请选择从创建时就关联方法的任务，填写完成方式和实际使用情况。</p>}
    {row.comparisons.map(m=><div className="match10" key={m.kind+m.approach}>
      <table><caption>{categories[m.kind]} · {approaches[m.approach]}</caption>
        <thead><tr><th>指标</th><th>练习前</th><th>实战</th><th>变化</th></tr></thead>
        <tbody>{(Object.keys(outcomes) as Outcome[]).filter(k=>k!=='turns'||m.approach!=='solo').map(k=>{
          const diff=m.delta[k]
          return <tr key={k}><th scope="row">{outcomes[k]}</th><td>{amount(m.before[k])}</td>
            <td>{amount(m.after[k])}</td><td>{diff==null?'—':sign(diff)+(k==='minutes'?' 分钟':k==='turns'?' 轮':' 个百分点')}</td></tr>
        })}</tbody>
      </table>
      <div className="impactNote">{m.status}</div>
      <details><summary>核对两组样本 · {m.before.ids.length} / {m.after.ids.length} 项</summary>
        <p>练习前</p>{evidence(m.before.ids)}<p>实战</p>{evidence(m.after.ids)}
      </details>
    </div>)}
    <p>练习前取 {time(row.since)} 之前 90 天内验收、从未关联方法的任务。实战取近 90 天内验收、从创建时就关联且自述使用的方法任务。按任务类别和完成方式分组。每项指标两组各满 3 条才比较，结果不能证明因果关系。</p>
  </details>
}

function Dashboard({data:d,tasks,act}:{data:Data,tasks:{id:string,title:string}[],act:Act}){
  const [days,period]=useState('28'),[kind,filter]=useState('all')
  const [selected,pick]=useState('')
  const r=d.reasoning
  const {current:c,previous:p,changes,interpretation}=d.windows[days][kind]
  const focus=d.focus?.[days]
  const due=d.items.filter(pendingReview)
  const item=d.items.find(t=>t.task===selected)??due[0]??d.items.find(t=>!t.note)??d.items[0]
  const title=(id:string)=>tasks.find(t=>t.id===id)?.title??short(id)
  const jump=(id:string)=>{
    pick(id)
    const target=document.getElementById('review8')
    if(target instanceof HTMLDetailsElement){target.open=true;target.scrollIntoView({block:'center'})}
  }
  return <>
    <div className="impactHero">
      <div><small>推理测评 · 起点变化</small><strong>{r.delta===null?'—':sign(r.delta)+' 分'}</strong>
        <p>{r.span===null?'至少需要两轮完整测评':'跨 '+r.span+' 天 · 起点为'+(r.baseline?'前测':'首次复测')}</p></div>
      <div><small>迁移题 · 复测通过</small><strong>{fraction(r.transfer)}</strong><p>不含指导练习与前测</p></div>
      <div><small>任务 · 待复用回访</small><strong>{due.length} 项</strong><p>已验收且满七天，尚未反馈</p></div>
    </div>
    {!r.available?<p>测评证据暂不可核验，推理变化未计算。</p>:r.series.length>0&&
      <p>{r.series.map(s=>s.label+' '+s.score+' 分').join('　→　')}。题目难度未经等值校准，变化不证明训练效果。</p>}
    {d.transfers&&d.transfers.length>0&&<TransferResults rows={d.transfers} title={title} jump={jump}/>}
    <details className="impactSection" open>
      <summary>任务效率与独立性</summary>
      <div className="impactFields">
        <label>比较周期<select value={days} onChange={e=>period(e.target.value)}>
          {['7','28','90'].map(v=><option value={v} key={v}>近 {v} 天与此前 {v} 天</option>)}
        </select></label>
        <label>比较类别<select value={kind} onChange={e=>filter(e.target.value)}>
          <option value="all">全部任务</option>{Object.entries(categories).map(([k,v])=><option value={k} key={k}>{v}</option>)}
        </select></label>
      </div>
      <p>按验收时间统计 · 本期已复盘 {c.reported} / {c.tasks} 项，其中使用 AI {c.ai} 项。上期已复盘 {p.reported} / {p.tasks} 项。</p>
      {kind!=='all'&&<p>仅含已标注该类别的任务。未分类任务可在「全部任务」中核对。</p>}
      <table><caption>截至 {time(d.at)} · 分母仅含有对应记录的任务</caption>
        <thead><tr><th>指标</th><th>上期</th><th>本期</th><th>变化</th></tr></thead>
        <tbody>{(Object.keys(labels) as Key[]).map(k=>{
          const v=changes[k]
          const unit=k==='minutes'?'分钟':k==='turns'?'轮':'百分点'
          return <tr key={k}><th scope="row">{labels[k]}{k==='minutes'?'（分钟）':''}</th>
            <td>{amount(p[k])}</td><td>{amount(c[k])}</td><td>{v==null?'—':sign(v)+' '+unit}</td></tr>
        })}</tbody>
      </table>
      <div className="impactNote">{interpretation}</div>
      <p>每期每项至少 3 条才显示变化。首次验收来自任务事件，其他效率与复用指标为本人自述。</p>
      <details><summary>核对本次统计的任务</summary>
        {([['本期',c],['上期',p]] as const).map(([label,group])=><div key={label}>
          <b>{label} · {group.tasks} 项</b>
          {group.ids.map(id=><div key={id}><button className="muted" onClick={()=>jump(id)}>{short(id)} · {title(id)}</button></div>)}
        </div>)}
      </details>
    </details>
    {focus&&<details className="impactSection">
      <summary>专注与中断 · 全部任务 · 每期 {days} 天</summary>
      <p>按结束时间归入对应周期，未结束的计时段不计入。每期累计满一小时才展示每小时中断数。页面关闭后的计时不能证明本人持续专注。</p>
      {([['本期',focus.current],['上期',focus.previous]] as const).map(([label,f])=>
        <div className="entry6" key={label}>
          <b>{label} · {f.blocks} 段 · {Math.floor(f.seconds/60)} 分钟</b>
          <p>手动记录中断 {f.interruptions} 次 · 每小时 {f.rate??'—'} 次 · 恢复用时中位数 {amount(f.recovery)} 秒</p>
          {f.refs.length>0&&<small>计时记录 {f.refs.join('、')}</small>}
        </div>)}
    </details>}
    <details className="impactSection reviewImpact" id="review8" tabIndex={-1}>
      <summary>任务复盘与七天回访 · 可选</summary>
      {item?<><p>仅列出已确认通过的个人任务。耗时包括本人操作和核验，轮数按一次提问及回复计。无需提交对话内容。</p>
        <label>选择已完成任务<select value={item.task} onChange={e=>pick(e.target.value)}>
          {d.items.map(i=><option key={i.task} value={i.task}>{date(i.at)} · {title(i.task)} · {short(i.task)}</option>)}
        </select></label>
        <ReviewForm key={item.task+(item.updated??'')+d.rev} item={item} act={(op,v,id)=>{pick(item.task);return act(op,v,id)}}/>
      </>:<p>完成个人任务并确认验收后，这里会提供可选复盘。</p>}
    </details>
    <Guidance data={d} act={act}/>
    <p>停用将停止依赖效果评估的实验，清除时也会删除这些实验。</p>
    <button className="muted" onClick={()=>act('disable')}>停用效果评估</button>
  </>
}

export function Impact({data:d,tasks,send,workspace}:{data:ImpactData,tasks:{id:string,title:string}[],send:Send,workspace?:boolean}){
  const act:Act=(op,value='',task='')=>send('impact_'+op,{value,task,rev:d.rev})
  return <details className="impact7" open={workspace}>
    <summary>长期成长效果评估 · {d.enabled?'本机复盘':'未启用'}</summary>
    {d.enabled?<Dashboard data={d} tasks={tasks} act={act}/>:<>
      <p>在本机按周期对比已完成任务、推理测评与已启用的伙伴反馈。复盘可选，不读取聊天或发给 Codex，不改变原评分。自动调整需另行开启。</p>
      <button onClick={()=>act('enable')}>启用本机效果评估</button>
    </>}
    {d.rev>0&&<button className="muted" onClick={()=>{
      if(window.confirm('清除本范围效果评估、自述复盘和依赖它们的实验？原任务、测评、专注和伙伴记录会保留。'))void act('clear','erase-impact')
    }}>清除效果评估</button>}
  </details>
}
