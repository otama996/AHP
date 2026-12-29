import {useEffect,useRef,useState} from 'react'
import {Focus,type FocusData} from './Focus'
import {Partner,type PartnerData} from './Partner'
import {DotDemo} from './DotDemo'
import {Impact,type ImpactData} from './Impact'
import {signed,SetupError} from './Reports'
import {FirstWork,trialActive} from './FirstWork'
import {StartWork,type Entry as LaunchEntry} from './StartWork'
import {WorkReview,type WorkReport} from './WorkReview'
import {Strategy,type StrategyData} from './Strategy'
import {Growth,type GrowthData} from './Growth'
import './coach.css'
import {ended,Navigation,pageTitle,Today,training,usePage,revealRecord} from './Workbench'
import {Drills,type DrillData,type Round} from './Drills'
import {Method,type Link} from './Transfer'
import {Routine,type Schedule} from './Routine'
import {Weekly} from './Weekly'
import {AdviceReview} from './AdviceReview'
import {Contextual} from './Contextual'
import {LongTerm,type Memory} from './LongTerm'
import {GlobalAccess,HistoryPanel,type Hub} from './GlobalAccess'
import {Permissions,Inbox,Timeline,type Companion} from './Companion'
import {useReviewPriority} from './ReviewPriority'
import {Dialogue,type Fieldwork} from './Fieldwork'
import {Experiments,type Trials} from './Experiments'

type Plan={id:string,title:string,criterion:string,reason:string,trigger:string,refs:{chat:string,item:string,start:number,end:number,revision:number}[]}
type Lesson={index:number,total:number,first:number,prompt:string,title:string,options:string[],hint?:string,transfer?:boolean}
type Entry={rev:number,action:string,at:string,payload:string,origin:string}
export type Task={id:string,source:string,title:string,criterion:string,state:string,rev:number,events:Entry[],archived?:boolean,fromCodex?:boolean,lesson?:Lesson,drill?:Round,
  assessment?:Pick<Lesson,'index'|'total'|'title'|'prompt'|'options'>,transfer?:Link,cue?:{label:string,tip:string,why:string,refs:string[]}}
export type Model={enabled:number,share:number,hooks:number,mode:string,tasks:Task[],plans?:Plan[],growth?:GrowthData,focus?:FocusData,partner?:PartnerData,impact?:ImpactData,
  entry?:LaunchEntry|null,workReviews?:WorkReport[],receipt?:WorkReport,strategy?:StrategyData,
  portraitSummary?:{score:number|null,confidence:string},drills?:DrillData,routine?:Schedule,trials?:Trials,fieldwork?:Fieldwork,companion?:Companion,hub?:Hub,memory?:Memory}
export type Send=(action:string,fields?:Record<string,string|number>)=>Promise<boolean>

const states:Record<string,string>={active:'进行中',paused:'暂停',interrupted:'已中断',review:'等待验收',done:'已完成',cancelled:'已取消',skipped:'已跳过'}
const names:Record<string,string>={skill_new:'创建实战任务',skill_bind:'关联专项方法',skill_unbind:'解除方法关联',assess:'开始测评',create:'创建',accept:'接受',skip:'跳过',restore:'恢复建议',pause:'暂停',interrupt:'中断',resume:'继续',answer:'作答',hint:'提示',submit:'提交验收',finish:'本人确认',revise:'返工',cancel:'取消'}

function Basis({plan:p}:{plan:Plan}){
  return <><p>{p.reason}</p>{p.refs.length>0&&<details><summary>核对依据 · {p.refs.length} 个会话</summary>
    <p>联合画像中的 G 表示 ChatGPT，C 表示 Codex。仅列出引文位置。</p>
    {p.refs.map((r,i)=><div key={i}>会话 {r.chat} / 消息 {r.item} · v{r.revision} [{r.start}, {r.end})</div>)}</details>}</>
}

function Goal({plan:p,send}:{plan?:Plan,send:Send}){
  const [title,name]=useState(p?.title??''),[criterion,set]=useState(p?.criterion??'')
  const ready=title.trim()&&(!p||criterion.trim())
  return <div className="goal6">
    {p&&<><small>{p.trigger}</small><h3>{p.title}</h3><Basis plan={p}/><p>验收 · {p.criterion}</p></>}
    <details open={!p}><summary>{p?'调整计划':'新建个人目标'}</summary>
      <label>目标名称<input maxLength={80} value={title} onChange={e=>name(e.target.value)}/></label>
      <label>验收标准<input maxLength={160} placeholder={p?undefined:'可选，默认按实际交付结果核对'} disabled={p?.id==='reasoning-v1'} value={criterion} onChange={e=>set(e.target.value)}/></label>
    </details>
    <button disabled={!ready} onClick={async()=>{
      if(await send(p?'accept':'create',{title,criterion:criterion.trim()||'按目标核对实际交付结果',plan:p?.id??''})&&!p){name('');set('')}
    }}>{p?.id==='reasoning-v1'?'开始推理训练':p?'接受计划':'开始任务'}</button>
    {p&&<button className="muted" onClick={()=>send('skip',{plan:p.id})}>跳过建议</button>}
  </div>
}

function eventData(e:Entry){
  try{
    const data=JSON.parse(e.payload)
    if(!data||typeof data!=='object'||Array.isArray(data))return null
    if(data.timeline!==undefined&&(!Array.isArray(data.timeline)||!data.timeline.every((item:unknown)=>
      item&&typeof item==='object'&&'label' in item&&typeof item.label==='string'&&'at' in item&&typeof item.at==='string'
      &&'actor' in item&&(item.actor==='assistant'||item.actor==='user'))))return null
    return data
  }catch{return null}
}

function TaskCard({task:t,send,workspace}:{task:Task,send:Send,workspace:boolean}){
  const [note,write]=useState('')
  const lesson=t.lesson
  const q=t.assessment
  const assessment=t.source.startsWith('logic-')
  const perform=(action:string,value='')=>send(action,{task:t.id,rev:t.rev,value})
  const entries=t.events.map(eventData)
  const last=entries.slice().reverse().find(e=>e?.feedback)
  const done=t.state==='done'
  return <article className="task6" id={'task-'+t.id} tabIndex={-1}>
    <small>{states[t.state]}　/　任务 {t.id.slice(0,8)}　/　记录 {t.rev}</small>
    <h3>{t.title}</h3><p>验收 · {t.criterion}</p>
    {t.cue&&<div className="cue14"><b>{t.cue.label}</b>　{t.cue.tip}<small>{t.cue.why}</small>
      {!!t.cue.refs?.length&&<details><summary>核对近期记录 · {t.cue.refs.length}</summary>
        {t.cue.refs.map(r=><small key={r}>{r}</small>)}</details>}</div>}
    <Method task={t} send={send} workspace={workspace}/>
    {q&&<div className="lesson6">
      <div className="lessonHead"><b>{q.title}</b><span>{q.index+1} / {q.total}</span></div>
      <progress value={q.index} max={q.total}/>
      <h3 aria-live="polite">{q.prompt}</h3>
      <p>点选后直接提交本题，不能修改。可暂停后继续。</p>
      {q.options.map((o,i)=><button className="choice6" key={q.index+'-'+i} onClick={()=>perform('answer',String(i))}>{'ABC'[i]}　{o}</button>)}
    </div>}
    {assessment&&done&&<p>已计分。在「评分规则与证据」中查看本轮解析。</p>}
    {lesson&&t.state==='active'&&<div className="lesson6">
      <div className="lessonHead"><b>{lesson.title}</b><span>{lesson.index+1} / {lesson.total}</span></div>
      <progress value={lesson.index} max={lesson.total}/>
      {last&&<p role="status">{last.correct?'上一步通过 · ':'提示 · '}{last.feedback}</p>}
      <h3 aria-live="polite">{lesson.prompt}</h3>
      {lesson.options.map((o,i)=><button className="choice6" key={lesson.index+'-'+i} onClick={()=>perform('answer',String(i))}>{'ABC'[i]}　{o}</button>)}
      {!lesson.hint&&<button className="muted" onClick={()=>perform('hint')}>看提示</button>}
      <p>本题看提示或答错后再通过会标记为辅助完成。示例不影响历史评分。</p>
    </div>}
    {lesson&&done&&<div className="lesson6" role="status"><h3>首次无提示答对 {lesson.first} / {lesson.total}</h3>
      <p>{last?.feedback}</p><b>换场景复测 · {lesson.transfer?'首次无提示通过':'提示或重试后通过'}</b>
      <p>下次真实任务中，先写下预期结果，再只改变一个因素。练习记录不证明长期掌握。</p></div>}
    <details id={'evidence-'+t.id} tabIndex={-1}><summary>过程与证据{entries.includes(null)?' · 部分记录不可用':''}</summary>{t.events.map((e,index)=>{
      const v=entries[index]
      if(!v)return <p key={e.rev} role="alert">记录 {e.rev} 无法解析，已保留原始数据。</p>
      return <div key={e.rev} className="entry6"><b>记录 {e.rev} · {names[e.action]} · {e.origin==='codex'?'Codex':'本机'} · {new Date(e.at).toLocaleString('zh-CN')}</b>
        {v.timeline&&<Timeline events={v.timeline} task={t.id}/>}
        {v.basis&&<Basis plan={v.basis}/>}
        {v.practice&&<p>专项 {v.practice.slice(0,8)} / 记录 {v.answerRev}</p>}
        {v.feedback?<p>第 {v.index+1} 步 · {v.choice} · {v.first?'首次通过':v.correct?'辅助通过':'提示'}<br/>{v.feedback}</p>:!v.practice&&<p>{v.choice?'第 '+(v.index+1)+' 题 · '+v.choice:v.value}</p>}
      </div>
    })}</details>
    {t.state==='active'&&<>
      {!lesson&&!assessment&&<button onClick={()=>perform('submit')}>提交验收</button>}
      <button className="muted" onClick={()=>perform('pause')}>暂停</button>
      <button className="muted" onClick={()=>perform('interrupt')}>记录中断</button></>}
    {['interrupted','paused'].includes(t.state)&&<button onClick={()=>perform('resume')}>恢复执行</button>}
    {t.state==='review'&&<>
      <label>验收证据或返工原因（自述）<input maxLength={220} value={note} onChange={e=>write(e.target.value)}/></label>
      <button disabled={!note.trim()} onClick={()=>perform('finish',note)}>确认通过</button>
      <button className="muted" disabled={!note.trim()} onClick={()=>perform('revise',note)}>需要返工</button></>}
    {t.state==='skipped'&&<button onClick={()=>perform('restore')}>恢复建议</button>}
    {!['done','cancelled','skipped'].includes(t.state)&&(!assessment?
      <button className="muted" onClick={()=>perform('cancel')}>取消任务</button>:
      t.source==='logic-pre-v1'&&<button className="muted" onClick={()=>{
        if(window.confirm('退出后无法重做本次前测，已有选择保留但不计分。确定直接练习？'))void perform('cancel')
      }}>退出前测</button>)}
  </article>
}

function OlderTask({task,send,workspace,jump}:{task:Task,send:Send,workspace:boolean,jump?:string}){
  const [load,request]=useState(jump?1:0)
  const [result,save]=useState<{task:Task,data?:Task}>()
  useEffect(()=>{
    if(!load)return
    let active=true
    signed<Pick<Task,'criterion'|'events'>>('coach',JSON.stringify({action:'task_history',task:task.id,rev:task.rev}))
      .then(data=>{if(active)save({task,data:{...task,...data}})})
      .catch(()=>{if(active)save({task})})
    return ()=>{active=false}
  },[task,load])
  useEffect(()=>{if(jump&&result?.data)revealRecord(jump)},[jump,result])
  if(result?.task===task&&result.data)return <TaskCard task={result.data} send={send} workspace={workspace}/>
  const waiting=!!load&&result?.task!==task
  return <article className="task6"><h3>{task.title}</h3>
    {result?.task===task&&<p role="alert">读取失败，请刷新进度或重试。</p>}
    <button className="muted" disabled={waiting} onClick={()=>{save(undefined);request(load+1)}}>
      {waiting?'正在读取…':'展开已验收记录'} · {task.id.slice(0,8)}</button></article>
}

export function Coach({workspace=false}:{workspace?:boolean}){
  const [open,toggle]=useState(workspace),[busy,lock]=useState(false),[failed,warn]=useState(false)
  const {page,here:matches,select:target}=usePage(workspace)
  const [jump,locate]=useState<string>()
  const [offset,move]=useState(0)
  const select=(id?:string)=>{target(id);locate(id);move(0)}
  const [practiceOpen,showPractice]=useState(false)
  const here=(key:Parameters<typeof matches>[0])=>matches(key)&&(workspace||practiceOpen||(key!=='practice'&&key!=='drills'))
  const [model,update]=useState<Model>()
  const [setup,showSetup]=useState<SetupError>()
  const alert=useRef<HTMLDivElement>(null)
  useEffect(()=>{if(setup)alert.current?.scrollIntoView({block:'center'})},[setup])
  const channel=useRef<BroadcastChannel|null>(null)
  const pending=useRef(false)
  const send:Send=async(action,fields={})=>{
    if(pending.current)return false
    pending.current=true
    lock(true)
    try{
      const task=action.startsWith('trial_')?model?.trials?.tag:undefined
      const next=await signed<Model>('coach',JSON.stringify({action,nonce:crypto.randomUUID(),task,...fields}))
      if(action!=='view')channel.current?.postMessage('refresh')
      update(next);warn(false);showSetup(undefined)
      if(workspace&&['first_quick','first_quick_directory','first_directory','first_start'].includes(action))
        requestAnimationFrame(()=>document.querySelector('.first20')?.scrollIntoView({block:'start'}))
      if(workspace&&action.startsWith('first_quick'))location.hash='today'
      if(workspace&&location.hash==='#drills'&&(action==='skill_new'||action==='skill_bind')){
        const id=action==='skill_new'?next.tasks[0]?.id:fields.task
        if(id){select('task-'+id);location.hash='tasks'}
      }
      return true
    }catch(e){
      if(e instanceof SetupError)showSetup(e)
      else warn(true)
      return false
    }finally{pending.current=false;lock(false)}
  }
  const priority=useReviewPriority(workspace&&!failed&&model?.enabled?model.companion:undefined,send)
  useEffect(()=>{
    if(!open)return
    void send('view')
    const bus=new BroadcastChannel('ahp-local-coach')
    channel.current=bus
    const sync=()=>{if(!document.hidden)void send('view')}
    bus.onmessage=sync
    document.addEventListener('visibilitychange',sync)
    return ()=>{bus.close();channel.current=null;document.removeEventListener('visibilitychange',sync)}
  },[open])
  useEffect(()=>{
    if(!workspace||!model?.enabled)return
    const next=model.growth&&!('unavailable' in model.growth)&&model.growth.next
    const times=model.impact?.enabled?model.impact.items.filter(t=>!t.due).map(t=>Date.parse(t.dueAt)):[]
    if(model.routine&&'midnight' in model.routine)times.push(Date.parse(model.routine.midnight))
    else if(page==='weekly'||page==='monthly'){
      const tomorrow=new Date()
      times.push(tomorrow.setHours(24,0,0,0))
    }
    if(next&&next.due&&!next.ready)times.push(Date.parse(next.due))
    const boundary=model.trials?.entries[0]?.next
    if(boundary)times.push(Date.parse(boundary))
    if(model.strategy?.phase==='active'){
      times.push(Date.parse(model.strategy.end))
      const guide=model.strategy.guide
      if(guide&&'until' in guide&&guide.until)times.push(Date.parse(guide.until))
    }
    const advice=model.companion?.coaching
    if(model.companion?.first?.expires)times.push(Date.parse(model.companion.first.expires))
    else if(model.companion?.first?.waitUntil)times.push(Date.parse(model.companion.first.waitUntil))
    if(advice?.until)times.push(Date.parse(advice.until))
    advice?.history.forEach(r=>{
      if(r.until)times.push(Date.parse(r.until))
      if(r.exposure)times.push(Date.parse(r.at)+14*86400000,Date.parse(r.at)+28*86400000)
    })
    if(model.fieldwork)times.push(Date.parse(model.fieldwork.midnight))
    const recall=model.drills&&'recall' in model.drills&&model.drills.recall?.next
    if(recall)times.push(Date.parse(recall))
    const now=Date.now()
    const due=times.reduce((first,t)=>t>now?Math.min(first,t):first,Infinity)
    if(!Number.isFinite(due))return
    // A 30-day gap is longer than the browser's signed 32-bit timeout.
    const timer=window.setTimeout(()=>{
      if(!document.hidden)void send('view')
    },Math.min(due-now+500,2_000_000_000))
    return ()=>window.clearTimeout(timer)
  },[workspace,model,page])
  useEffect(()=>{
    if(!open||!model?.companion||failed)return
    const trial=trialActive(model)
    if(!trial&&!model.companion.enabled)return
    if(workspace&&!['today','tasks'].includes(page)&&!(page==='settings'&&trial)&&
       !(['settings','impact'].includes(page)&&model.companion.coaching?.enabled))return
    let stopped=false
    const timer=window.setInterval(async()=>{
      if(document.hidden||pending.current)return
      try{
        const fresh=await signed<Companion>('coach',JSON.stringify({action:'companion_poll'}))
        if(!stopped&&!pending.current&&JSON.stringify(fresh)!==JSON.stringify(model.companion)){
          if(model.strategy?.phase==='active'&&page==='impact')void send('view')
          else update(old=>old===model?{...old,companion:fresh}:old)
        }
      }catch{if(!stopped&&!pending.current)warn(true)}
    },trial?3500:15000)
    return ()=>{stopped=true;window.clearInterval(timer)}
  },[open,workspace,page,model,failed])
  const tasks=model?.tasks??[]
  const visible=(t:Task)=>t.source!=='drill-v1'&&here(training(t)?'practice':'tasks')
  const history=tasks.filter(t=>ended(t)&&visible(t))
  const found=jump?history.findIndex(t=>jump.split('-')[1]===t.id):-1
  const start=30*Math.floor((found>=0?found:Math.min(offset,Math.max(0,history.length-1)))/30)
  const turn=(n:number)=>{locate(undefined);move(n);document.getElementById('past-tasks')?.scrollIntoView()}
  const plans=model?.plans?.filter(p=>here(p.id==='reasoning-v1'?'practice':'tasks'))
  const refresh=<button className="muted" onClick={()=>send('view')}>刷新进度</button>
  return <div className={'coach6'+(workspace&&model?.enabled?' layout8':'')}>
    {workspace?(!!model?.enabled&&<Navigation page={page} model={model}/>):<div className="coachHead"><div><small>AHP 6.0　 /　 本机训练</small><h2>成长教练</h2>
      <p>在实际工作中核对结果、减少返工。测评和练习均可跳过。</p></div>
      <button aria-expanded={open} onClick={()=>toggle(!open)}>{open?'收起教练':'打开成长教练'}</button></div>}
    {open&&<fieldset disabled={busy}>
      {workspace&&<div className="bar8"><h1 id="title8" tabIndex={-1}>{model?.enabled?pageTitle(page):'本机成长教练'}</h1>{refresh}</div>}
      {failed&&<p role="alert">本地服务不可用或进度已变化。请刷新核对，避免重复提交。</p>}
      {setup&&<div role="alert" ref={alert} className="setupIssue">
        <strong>尚未接入，未开始试用</strong>
        <p>请检查{setup.external?'用户':'项目'}级配置中的{setup.issues.map(k=>({
          server:'工具配置',hook:'启动命令',skill:'指导文件',manifest:'安装清单',tools:'工具响应'
        }[k]??'配置')).join('、')}。<a href="dashboard.html?workspace=1&status=1" target="_blank" rel="noreferrer">检查接入 ↗</a></p>
        <p>首次安装在 backend 目录运行 <code>{setup.external?'.\\.venv\\Scripts\\python.exe register_global.py install':'.\\.venv\\Scripts\\python.exe register_coach.py --project'}</code>。</p>
        <p>旧版启动命令可用 <code>{setup.external?'register_global.py repair-hook':'register_coach.py --repair-hook'}</code> 修复。请在 Codex 审核命令后重试。</p>
      </div>}
      {!model&&busy&&<p>读取本机状态…</p>}
      {model&&(!model.enabled?<div><p>从实际任务开始，自动整理验收、返工和恢复记录。可结合已配对画像提供建议。答题可选，任务和记录只保存在本机。Codex 对话引导与观察需另行授权。</p>
        {workspace&&model.entry&&!failed&&<StartWork key={model.entry.version} entry={model.entry} send={send}/>}
        {workspace&&<p>也可以只启用本机训练。此按钮不会授权 Codex 记录任务。</p>}
        <button className={workspace?'muted':''} onClick={()=>send('enable')}>同意并启用本机训练</button>
        {model.hub?.history&&<HistoryPanel hub={model.hub} send={send} readonly/>}</div>:<>
        {workspace&&!failed&&(here('today')||here('settings'))&&<FirstWork model={model} send={send} select={select}/>}
        {workspace&&!failed&&(here('partner')||here('today'))&&!(model.partner?.enabled&&model.partner.locked)
          &&!tasks.some(t=>t.source.startsWith('logic-')&&!ended(t))&&<DotDemo compact={here('today')}/>}
        {workspace&&here('today')&&<Today model={model} select={select} failed={failed} priority={priority}/>}
        {workspace&&here('memory')&&model.memory&&<LongTerm data={model.memory} send={send} select={select}/>}
        {workspace&&here('routine')&&<Routine data={model.routine} send={send} select={select}/>}
        {workspace&&(here('weekly')||here('monthly'))&&!failed&&
          <Weekly key={page} monthly={page==='monthly'} model={model} send={send}/>}
        {workspace&&here('experiment')&&!failed&&<Experiments data={model.trials} send={send} select={select}/>}
        {!workspace&&<p><a href="dashboard.html?workspace=1#today" target="_blank" rel="noreferrer">查看实战轨迹 ↗</a>　<a href="dashboard.html?workspace=1#tasks" target="_blank" rel="noreferrer">处理实际任务 ↗</a></p>}
        <div hidden={!here('focus')}>{model.focus&&<Focus workspace={workspace} data={model.focus} tasks={tasks} send={send}/>}</div>
        <div hidden={!here('partner')}>{model.partner&&<Partner workspace={workspace} data={model.partner} share={model.share} send={send}/>}</div>
        {workspace&&here('impact')&&!failed&&model.strategy&&<Strategy data={model.strategy} send={send} select={select}/>}
        {workspace&&here('impact')&&!failed&&!!model.workReviews?.length&&<WorkReview records={model.workReviews} select={select}/>}
        {workspace&&here('impact')&&!failed&&model.companion?.coaching?.enabled&&<AdviceReview data={model.companion} send={send} select={select}/>}
        <div hidden={!here('impact')}>{model.impact&&<Impact workspace={workspace} data={model.impact} tasks={tasks} send={send}/>}</div>
        {!workspace&&<button className="muted" aria-expanded={practiceOpen} onClick={()=>showPractice(!practiceOpen)}>{practiceOpen?'收起可选练习':'显示可选练习'}</button>}
        <div hidden={!here('practice')}>{model.growth&&<Growth data={model.growth} start={plan=>send('assess',{plan})}/>}</div>
        <div hidden={!here('drills')}>{model.drills&&<Drills workspace={workspace} data={model.drills} tasks={tasks} send={send}/>}</div>
        {workspace&&here('tasks')&&!failed&&model.receipt&&<WorkReview key={model.receipt.task} records={[model.receipt]} instant remembered={!!model.workReviews} select={select}/>}
        {model.companion&&<div hidden={!here('tasks')}><Inbox data={model.companion} send={send}
          priorityId={priority.current?.item.id} returnToPriority={()=>select('priority35')}/></div>}
        {tasks.filter(t=>t.source!=='drill-v1'&&!ended(t)).map(t=><div key={t.id} hidden={!visible(t)}><TaskCard task={t} workspace={workspace} send={send}/></div>)}
        <div hidden={!here('tasks')}><Goal send={send}/></div>
        {!!plans?.length&&<h3>可选建议</h3>}
        <div className="plans6">{model.plans?.map(p=><div key={p.id} hidden={!plans?.includes(p)}><Goal plan={p} send={send}/></div>)}</div>
        {!!history.length&&<details id="past-tasks" open><summary>已结束和已跳过 · {history.length}</summary>
          {history.length>30&&<div><button className="muted" disabled={!start} onClick={()=>turn(start-30)}>上一页</button>
            {start+1}–{Math.min(history.length,start+30)} / {history.length}
            <button className="muted" disabled={start+30>=history.length} onClick={()=>turn(start+30)}>下一页</button></div>}
          {history.slice(start,start+30).map(t=>t.archived?
            <OlderTask key={t.id} task={t} workspace={workspace} send={send} jump={jump?.split('-')[1]===t.id?jump:undefined}/>:
            <TaskCard key={t.id} task={t} workspace={workspace} send={send}/>)}</details>}
        <div hidden={!here('settings')}>
        {model.fieldwork&&<Dialogue data={model.fieldwork} send={send}/>}
        {model.companion&&<Permissions data={model.companion} send={send} tracking={model.fieldwork?.settings.mode==='track'}/>}
        {model.companion&&<Contextual data={model.companion} send={send} workspace={workspace} select={select}/>}
        {model.hub&&<GlobalAccess hub={model.hub} enabled={!!model.companion?.enabled} send={send}/>}
        <details open={workspace} className="access6"><summary>Codex 连接与教练偏好 · {model.share?'已授权':'未授权'}</summary>
          <p>只在 AHP 本机保存偏好。允许读取后，推理示例的题目、进度、反馈和偏好可进入 Codex 对话。不会共享专项练习、私人引文或手填任务。需先注册本项目工具。</p>
          <label>教练偏好<select value={model.mode} onChange={e=>send('preference',{value:e.target.value})}>
            <option value="quiet">仅主动要求时提问</option><option value="counter">先问一个替代解释</option><option value="check">先问如何检验预测</option>
          </select></label>
          <label>Codex 授权<select value={['off','read','answer'][model.share]} onChange={e=>send('bridge',{value:e.target.value})}>
            <option value="off">不共享</option><option value="read">只读训练摘要</option><option value="answer">允许摘要及记录示例作答</option>
          </select></label>
          <p>这里管理推理示例和伙伴卡片。切换为不共享时，也会关闭对话引导。</p>
          {!!model.share&&<><p>只在本项目新会话启动时附加偏好。安静模式不附加。需在 Codex 中审核启动钩子。撤销只影响后续访问。</p>
            <button className="muted" onClick={()=>send('hook',{value:model.hooks?'off':'on'})}>{model.hooks?'停用启动提示':'允许启动提示'}</button></>}
        </details>
        <button className="muted" onClick={()=>send('disable')}>关闭教练并保留进度</button>
        </div>
      </>)}
      {!workspace&&refresh}
      {model&&(!model.enabled||here('settings'))&&<button className="muted" onClick={()=>{if(window.confirm('删除全部成长记录、跨项目草稿和同步副本并关闭教练？原画像和聊天记录不会受影响。'))void send('erase',{value:'erase-growth'})}}>清除成长记录</button>}
    </fieldset>}
  </div>
}
