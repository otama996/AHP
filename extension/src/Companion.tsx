import {useState} from 'react'
import type {Coaching} from './Contextual'
import type {Send} from './Coach'
import type {FirstWorkState} from './FirstWork'
import {ReviewPriority,type ReviewEntry,type Priority} from './ReviewPriority'
import './companion.css'

type Signal={at:string,actor:'user'|'assistant',label:string,event:string}
type Progress={round:number,start:number,last:number,marks:Partial<Record<'compare'|'tested'|'pause'|'resume'|'deliver'|'verify'|'accept',number>>}
type Draft={id:string,project?:string,kind:string,rev:number,linked:boolean,state:keyof typeof states,events:Signal[],progress?:Progress,unmatchedStop?:boolean,
  afterCue?:{round:number,delivered:number,verify:number|null,change:number|null},
  deliveryCue?:{tested:number,delivered:number,action:string}}
export type Companion={coaching:Coaching,enabled:boolean,muted:boolean,tag:string,kinds:Record<string,string>,drafts:Draft[],first?:FirstWorkState|null,deliveryTips?:boolean,
  reviewQueue?:ReviewEntry[],reviewControls?:Record<string,{version:string,until:string|null}>}
type Props={data:Companion,send:Send}
const states={active:'进行中',paused:'已暂停',review:'待核验',accepted:'待本人确认'}
const when=(s:string)=>new Date(s).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})

export function Permissions({data:d,send,tracking}:{tracking:boolean}&Props){
  const change=(op:string,value='')=>send('companion_'+op,{plan:d.tag,value})
  return <section className="comp15">
    <div className="row15"><h3>真实工作伴随</h3><b>{d.enabled?d.muted?'建议已静音':'已开启':'关闭'}</b></div>
    <p>由 Codex 为明确的交付要求建立草稿，区分你的动作和助手的交付。只存任务类别、事件、时间和随机编号。识别可能有误，核对后再纳入统计。</p>
    {d.first&&d.first.phase!=='off'?<p>当前有单项试用。可在成长工作台结束试用，再选择持续伴随。</p>:!tracking?<p>先在上方选择「建议与行为记录」，再单独开启任务草稿。</p>:<>
      <p>可对本项目的 Codex 说「用 AHP 陪我完成这项任务」。新会话自动伴随还需开启上方自动引导并信任项目钩子。</p>
      {d.enabled?<><button className="muted" onClick={()=>change('mute',d.muted?'off':'on')}>{d.muted?'恢复伴随建议':'静音伴随建议'}</button>
        <button className="muted" onClick={()=>change('disable')}>停止伴随并保留草稿</button></>:
        <button onClick={()=>change('enable')}>允许 Codex 创建任务草稿</button>}
    </>}
    <p>静音后仍记录进度。停止伴随会断开草稿，保留本机接管和删除功能。其他对话行为由上方授权控制。</p>
    {d.enabled&&d.deliveryTips!==undefined&&<section className="cue33" aria-label="交付复查提示">
      <div className="row15"><h3>交付复查提示</h3><b>{!d.deliveryTips?'关闭':d.muted?'已静音':d.coaching.enabled?'由情境式教练接管':'已开启'}</b></div>
      <p>新任务中，助手连续记录自测和交付时，提示它用一句话说明如何核对这次结果。无需答题或开启长期记忆。</p>
      <small>每项最多一次，间隔至少 90 分钟，24 小时最多两次。情境式教练开启期间暂停此提示。</small>
      {d.deliveryTips?<button className="muted" onClick={()=>change('delivery','off')}>关闭交付复查提示</button>:
        !d.muted&&!d.coaching.enabled&&<button onClick={()=>{
          if(window.confirm('允许 Codex 接收一句基于当前任务类别和已记录步骤的复查提示？不会附带历史、命令或统计。'))void change('delivery','on')
        }}>开启交付复查提示</button>}
    </section>}
    {d.tag&&<button className="muted" onClick={()=>{
      if(window.confirm('关闭伴随并删除本项目所有未转入任务清单的草稿？已转入的任务不受影响。'))void change('clear','erase-drafts')
    }}>清空伴随草稿并关闭</button>}
  </section>
}

export function Timeline({events,task}:{events:Signal[],task?:string}){
  return <ol className="timeline15">{events.map((e,i)=><li key={i} id={task?'step-'+task+'-'+(i+1):undefined} tabIndex={task?-1:undefined}>
    <b className={e.actor}>{i+1} · {e.actor==='assistant'?'助手':'用户'}</b>
    <span>{e.label}</span><time dateTime={e.at}>{when(e.at)}</time>
  </li>)}</ol>
}

function roundSummary(p:Progress){
  const m=p.marks
  if(m.accept)return '已记录通过意向，仍待本人验收。'
  if(m.verify)return '已记录本人核验，仍待验收。'
  if(m.deliver)return m.tested?'助手已报告检查结果，尚无本轮本人核验记录。':'已交付，本轮暂无助手自测或本人核验记录。'
  if(m.pause===p.last)return '已暂停，本轮进度保留在下方时间线。'
  if(m.resume===p.last)return '已回到任务，暂停和恢复不代表已完成后续工作。'
  if(p.start===p.last&&p.round>1)return '修订已开始，上轮检查不计入本轮。'
  if(m.compare===p.last)return '已记录本人比较解释，之后还没有新的助手检查记录。'
  if(m.tested===p.last)return '已记录助手自测，尚待交付。'
  return '已有交付要求，等待后续步骤。'
}

function Round({draft}:{draft:Draft}){
  const p=draft.progress
  if(!p||p.last!==draft.events.length||p.last<2)return null
  const locate=(step:number)=>document.getElementById('step-'+draft.id+'-'+step)?.focus()
  const items=[['本轮开始',p.start],['本人比较',p.marks.compare],['助手自测',p.marks.tested],
    ['助手交付',p.marks.deliver],['本人核验',p.marks.verify]] as const
  return <section className="round27" aria-label="本轮工作记录">
    <div className="row15"><strong>第 {p.round} 轮 · {p.round>1?'修订':'首次交付'}</strong>
      <small>按步骤定位原记录</small></div>
    <p>{roundSummary(p)}</p>
    <div className="marks27">{items.map(([name,step])=>step?
      <button key={name} className="muted" onClick={()=>locate(step)}>{name} · 第 {step} 步</button>:
      <span key={name}>{name} · 未记录</span>)}</div>
    <small>仅按已记录步骤归纳，可能漏记。草稿不计分。</small>
  </section>
}

function FollowUp({draft:x}:{draft:Draft}){
  const c=x.afterCue,p=x.progress
  if(!c||!p)return null
  const link=(label:string,step:number)=><button className="muted"
    onClick={()=>document.getElementById('step-'+x.id+'-'+step)?.focus()}>{label} · 第 {step} 步</button>
  return <section className="cue33" aria-label="复查提示后的记录">
    <b>第 {c.round} 轮提示后 · {c.verify?'该轮已记本人核验':'该轮未记本人核验'}</b>
    {c.change&&<p>第 {p.round} 轮{p.marks.deliver?
      p.marks.verify?'已重新交付，已记本轮本人核验。':'已重新交付，尚无本轮本人核验记录。':'修订中，等待重新交付。'}</p>}
    <div className="marks27">
      {link('提示对应交付',c.delivered)}
      {c.verify&&link('该轮核验',c.verify)}
      {c.change&&link('随后要求修订',c.change)}
      {c.change&&p.marks.deliver&&link('最新交付',p.marks.deliver)}
    </div>
    <small>仅展示记录顺序，无法判断是否采纳了提示。验收仍由你确认。</small>
  </section>
}

function Card({data:d,send,draft:x,title,name,back,returnToPriority}:Props&{draft:Draft,title:string,name:(value:string)=>void,back:boolean,returnToPriority?:()=>void}){
  const act=(op:string,value='')=>send('companion_'+op,{task:x.id,rev:x.rev,plan:d.tag,value,
    title:op==='confirm'||op==='adopt'?title.trim():''})
  const reviewing=x.state==='review'||x.state==='accepted'
  return <article className="draft15" id={'draft-'+x.id} tabIndex={-1}>
    <div className="row15"><h3>{d.kinds[x.kind]} · {x.id.slice(0,6)}</h3><b>{states[x.state]}</b></div>
    {x.project&&<div><b>来源项目　{x.project}</b></div>}
    <small>{x.linked?'Codex 伴随中':d.first?.draft===x.id&&d.first.phase==='paused'?'试用暂停中':'已断开，可转为本机任务'}　·　开始于 {when(x.events[0].at)}</small>
    <Round draft={x}/>
    {back&&<button className="muted" onClick={()=>document.getElementById('review34')?.focus()}>返回复查清单</button>}
    {x.deliveryCue&&<section className="cue33" aria-label="本轮复查提示">
      <b>已向 Codex 返回复查提示</b>
      <p>{x.deliveryCue.action}</p>
      <small>依据为第 {x.deliveryCue.tested} 步自测和第 {x.deliveryCue.delivered} 步交付。实际是否展示或采纳未知。</small>
    </section>}
    <FollowUp draft={x}/>
    <Timeline events={x.events} task={x.id}/>
    {returnToPriority&&<a className="back35" href="#today" onClick={returnToPriority}>返回优先复查 ↑</a>}
    <details><summary>修改类别或填写本机名称</summary>
      <label>草稿类别<select value={x.kind} onChange={e=>act('kind',e.target.value)}>
        {Object.entries(d.kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <label>本机任务名<input maxLength={80} value={title} onChange={e=>name(e.target.value)} placeholder="可选，转入任务时保存"/></label>
    </details>
    {reviewing&&<button onClick={()=>{
      if(window.confirm('你已核对实际交付、行为归属和返工记录，确认通过并计入实战轨迹？确认后将留存为正式任务。'))void act('confirm','confirm')
    }}>本人验收通过</button>}
    <button className={reviewing?'muted':''} onClick={()=>{if(window.confirm('转入任务清单，保留已记录的进度并结束自动伴随？'))void act('adopt','adopt')}}>转为本机任务</button>
    {x.events.length>1&&<button className="muted" onClick={()=>act('undo')}>撤回最后一步</button>}
    <button className="muted" onClick={()=>{if(window.confirm('删除这份草稿及其全部事件？'))void act('remove','discard')}}>丢弃草稿</button>
  </article>
}

const filters={all:'全部',initial:'初次未记核验',revision:'修订未记核验',verified:'已记本人核验'}
type Filter=keyof typeof filters
function reviewGroup(p:Progress):Filter{
  return p.marks.verify?'verified':p.round>1?'revision':'initial'
}

function BatchReview({data:d,send,items}:Props&{items:Draft[]}){
  const [checked,setChecked]=useState<string[]>([])
  const [filter,setFilter]=useState<Filter>('all')
  const [kind,setKind]=useState('')
  const kinds=Object.keys(d.kinds).filter(k=>items.some(x=>x.kind===k))
  const candidates=kind?items.filter(x=>x.kind===kind):items
  const delivered=(x:Draft)=>x.events[x.progress!.marks.deliver!-1].at
  const visible=candidates.filter(x=>filter==='all'||reviewGroup(x.progress!)===filter)
    .sort((a,b)=>delivered(b).localeCompare(delivered(a)))
  const selected=visible.filter(x=>checked.includes(x.id))
  const label=(x:Draft)=>(x.project?x.project+' · ':'')+d.kinds[x.kind]+' · '+x.id.slice(0,6)
  const submit=async()=>{
    if(selected.length<2||selected.length>5)return
    const summary=selected.map(x=>label(x)+' · 第 '+x.progress!.round+' 轮').join('\n')
    if(!window.confirm('我已逐项核对实际结果、行为归属和返工记录，同意以下 '+selected.length+' 项验收通过并转为正式任务。\n\n'+summary))return
    if(await send('companion_confirm_many',{plan:d.tag,value:selected.map(x=>x.id+':'+x.rev).join(',')}))setChecked([])
  }
  return <section className="batch31" aria-label="合并验收">
    <div className="row15"><h3>合并验收</h3><b>已选 {selected.length} / 5</b></div>
    <p>只勾选你已核对并认可的交付。一次可确认 2 至 5 项。填写了本机名称的草稿请单独确认。</p>
    <div className="review34" role="group" aria-label="复查清单" id="review34" tabIndex={-1}>
      {kinds.length>1&&<label>任务类别
        <select aria-label="复查任务类别" value={kind} onChange={e=>{
          setKind(e.target.value);setFilter('all');setChecked([])
        }}>
          <option value="">全部类别 · {items.length}</option>
          {kinds.map(k=><option key={k} value={k}>{d.kinds[k]} · {items.filter(x=>x.kind===k).length}</option>)}
        </select>
      </label>}
      <small>最近交付排在前面。核验只看最新一轮，切换筛选会清空勾选。</small>
      {(Object.keys(filters) as Filter[]).map(key=>{
        const count=key==='all'?candidates.length:candidates.filter(x=>reviewGroup(x.progress!)===key).length
        return <button key={key} className="muted" aria-pressed={filter===key} disabled={!count}
          onClick={()=>{if(filter!==key){setChecked([]);setFilter(key)}}}>{filters[key]} · {count}</button>
      })}
    </div>
    {visible.map(x=>{
      const p=x.progress!,chosen=checked.includes(x.id)
      return <div className="option31" key={x.id}>
        <label><input type="checkbox" checked={chosen} disabled={!chosen&&selected.length>=5}
          onChange={()=>setChecked(chosen?checked.filter(id=>id!==x.id):[...checked,x.id])}/>
          <span>{label(x)}<small>{when(delivered(x))} 交付 · 第 {p.round} 轮 · {p.marks.tested?'有自测':'无自测记录'} · {p.marks.verify?'已记本人核验':'未记本人核验'}</small></span>
        </label>
        <button className="muted" onClick={()=>document.getElementById('draft-'+x.id)?.focus()}>核对步骤</button>
      </div>
    })}
    <button disabled={selected.length<2} onClick={submit}>确认所选 {selected.length} 项通过</button>
    {selected.length>0&&<button className="muted" onClick={()=>setChecked([])}>取消选择</button>}
  </section>
}

export function Inbox({data:d,send,priorityId,returnToPriority}:Props&{priorityId?:string,returnToPriority:()=>void}){
  const [titles,setTitles]=useState<Record<string,string>>({})
  if(!d.enabled&&!d.drafts.length)return null
  const items=d.drafts.filter(x=>x.linked&&!titles[x.id]?.trim()&&x.progress?.marks.deliver&&
    (x.state==='review'||x.state==='accepted'))
  const gaps=d.drafts.filter(x=>x.unmatchedStop)
  const batch=d.enabled&&(!d.first||d.first.phase==='off')&&items.length>=2
  return <section className="comp15" id="inbox15" tabIndex={-1}>
    <div className="row15"><h2>伴随草稿</h2><b>{d.drafts.length} 项</b></div>
    <p>{d.drafts.length?'以下事件由 Codex 识别。验收前可纠错，草稿不计入成长统计。撤回步骤将断开自动记录，可继续在本机处理。':'等待 Codex 识别新的交付任务。发现误记时可丢弃草稿。'}</p>
    {d.coaching?.enabled&&<p>情境式教练 · {d.coaching.history.length} 条近期建议，可在「授权与数据」核对依据和反馈。</p>}
    {gaps.length>0&&<section className="gap31" aria-label="未匹配的结束信号">
      <b>有 {gaps.length} 份草稿可核对</b>
      <p>同一会话有回复结束，但这些草稿仍在进行中。回复可能与草稿无关。请对照原会话，工作还在进行时无需处理。</p>
      {gaps.map(x=><button key={x.id} className="muted" onClick={()=>document.getElementById('draft-'+x.id)?.focus()}>
        {d.kinds[x.kind]} · {x.id.slice(0,6)} · {when(x.events[0].at)} →</button>)}
    </section>}
    {batch&&
      <BatchReview key={d.tag+items.map(x=>x.id+':'+x.rev).join(',')} data={d} send={send} items={items}/>}
    {d.drafts.map(x=><Card key={x.id} draft={x} data={d} send={send} title={titles[x.id]??''} back={batch&&items.includes(x)}
      returnToPriority={priorityId===x.id?returnToPriority:undefined}
      name={value=>setTitles(old=>({...old,[x.id]:value}))}/>)}
  </section>
}

export function CompanionSummary({data:d,select,priority}:{data:Companion,select:(id:string)=>void,priority:Priority}){
  const waiting=d.drafts.filter(x=>x.state==='review'||x.state==='accepted').length
  const recent=d.drafts.filter(x=>x.progress&&x.events.length>1)
    .sort((a,b)=>b.events.at(-1)!.at.localeCompare(a.events.at(-1)!.at))[0]
  if(!d.drafts.length&&!d.enabled)return null
  return <section className="comp15">
    <div className="row15"><h3>真实工作伴随</h3><a href="#tasks" onClick={()=>select('inbox15')}>查看草稿 →</a></div>
    <p>{d.enabled?d.muted?'建议已静音':'已开启':d.first?.phase==='draft'?'单项试用':'持续伴随已停止'}　·　{d.drafts.length} 份草稿　·　{waiting} 项待核验</p>
    <ReviewPriority queue={priority} select={select}/>
    {recent?.progress&&<div className="recent27">
      <a href="#tasks" onClick={()=>select('draft-'+recent.id)}>{d.kinds[recent.kind]} · {recent.id.slice(0,6)} · 第 {recent.progress.round} 轮 →</a>
      <p>{roundSummary(recent.progress)}</p>
    </div>}
  </section>
}
