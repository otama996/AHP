import {tr,en,locale} from './locale'
import {useEffect,useRef,useState} from 'react'
import type {Model,Send} from './Coach'
import {ProposalPicker,type Proposal} from './Experiments'
import {ConsentRequired,signed} from './Reports'
import {desktop,exportReport} from './desktop'
import './weekly.css'
import {PeriodAnalysis,scoreLines,type PeriodScore} from './AIScore'

type Entry={id:number,day:string,kind:keyof typeof sections,detail:string,task:string|null,rev:number|null}
type Advice={section:string,label:string,reason:string,action:string,page:string,refs:number[]}
type Day={day:string,activity:number,seconds:number,tasks:number,future:boolean,
  messages:number,started:number,tested:number,delivered:number,changes:number}
type Training={tests:{label:string,score:number,ref:number}[],lessons:number,rounds:number,
  fresh:number,independent:number,hinted:number,repeats:number,recalled?:number,retained?:number,unavailable:boolean}
type Focus={seconds:number,blocks:number,interruptions:number,rate:number|null,returns:number,median:number|null}
type Metric=keyof typeof metrics
type Measure={n:number,value:number|null,yes?:number}
type Sample=Record<Metric,Measure>&{refs:number[]}
type Group={label:string,before:Sample|null,after:Sample,delta:Partial<Record<Metric,number>>,status:string}
type Work={total:number,once:number,reported:number,groups:Group[],linked:number,used:number,
  followed:number,alone:number,pending:number}
type Summary={days:number,completed:number,first:number,reworked:number,revisions:number,seconds:number|null}
type Report={version:string,start:string,end:string,asOf:string,closed:boolean,basis:string,goal:number|null,
  ai?:PeriodScore,
  usage:{status:string,syncedAt:string|null,days:number|null,threads:number|null,messages:number|null},
  output:{started:number,tested:number,delivered:number,changes:number,pending:number},
  quality:{accepted:number,firstRate:number|null,checkRate:number|null,known:number},
  summary:Summary,prior:Summary|null,
  previous:string|null,following:string|null,chart:Day[],days:number,training:Training,focus:Focus|null,
  field?:{completed:number,first:number,returned:number,conversations:number},
  work:Work|null,locked:boolean,actions:Advice[],refs:Entry[],proposals?:Proposal[]}

const sections={training:tr("训练","Training"),work:tr("任务验收","Accepted tasks"),focus:tr("专注计时","Focus timer"),prior:tr("上期样本","Previous samples"),transfer:tr("实战复用","Reuse"),plan:tr("成长计划","Plan"),dialog:tr("对话行为","Chat behavior")}
const metrics={minutes:tr("耗时中位数","Median time"),turns:tr("AI 轮数中位数","Median AI turns"),once:tr("首次验收通过","First-pass acceptance"),checked:tr("独立核验","Independent verification")}
// Translate fixed report phrases only. Keep identifiers and unfamiliar labels intact.
const reportTerms:Record<string,string>={
  '开发与调试':'Development and debugging','学习与研究':'Study and research','写作与规划':'Writing and planning','其他':'Other',
  '独立完成':'Independent','先自行尝试，再用 AI':'Self first, then AI','先参考 AI，再动手':'AI first',
  '完成方式未填':'Approach missing','已独立核验':'Independently verified','未核验':'Unverified','核验未填':'Verification missing',
  '用户给出了可检查的通过条件':'Specified a testable acceptance criterion',
  '用户比较了不同解释或提出了区分方法':'Compared explanations or proposed a test',
  '用户报告了实际核验结果':'Reported a verification result','用户限定了修订范围和保留项':'Defined the revision scope and what to keep',
  '用户回到原任务并完成了下一步':'Resumed the task and completed the next step',
  '两组各需至少三项同类、同完成方式的耗时记录。':'Both groups need three timed tasks with the same category and approach.',
  '耗时或核验记录不足，暂不解读效率变化。':'Too few timing or verification records to compare efficiency.',
  '目前记录的耗时中位数没有下降。':'Median time has not decreased.',
  '耗时较短，记录中的首次验收与独立核验比例均未下降。任务难度可能不同。':'Time decreased with no drop in first-pass acceptance or verification. Task difficulty may vary.',
  '先核对验收质量':'Check acceptance quality first','提前写出验收条件':'Define acceptance criteria in advance',
  '提前验证最不确定的一步':'Test the most uncertain step first',
  '先列出一个必须通过的反例，再记录独立核验结果。':'Define a counterexample to test and record independent verification.',
  '下次先交一个小样，核对关键条件后再批量处理。':'Check a small sample against the criteria before processing the full batch.',
  '先用小样对照原条件，只改未通过的部分，再核对已经通过的部分。':'Test a sample against the original criteria, fix the failures and recheck the rest.'
}
function reportLabel(text:string):string{
  if(!en)return text
  if(reportTerms[text])return reportTerms[text]
  if(/^仅展示本[周月]记录/.test(text))return 'Only this period is shown. No comparison is available.'
  if(/^耗时较短，但/.test(text))return 'Time decreased but '+[
    text.includes('首次')?'first-pass acceptance':'',text.includes('独立')?'verification':''
  ].filter(Boolean).join(' and ')+' fell. Check revisions and verification records.'
  return text.replace(/^(\d+) 项(?:已验收)?任务发生过返工。$/, '$1 tasks required revisions.')
    .replace(/。与前一([周月])相比，/,(_,unit)=>'. Compared with last '+(unit==='月'?'month':'week')+', ')
    .replace(/(首次验收通过率|独立核验比例)下降 ([\d.]+) 个百分点([，。])/g,(_,key,n,end)=>
      (key==='首次验收通过率'?'first-pass acceptance':'verification')+' fell by '+n+' percentage points'+(end==='，'?', ':'.'))
    .split(' · ').map(part=>reportTerms[part]??part.replace(/^返工 (\d+) 次$/,'$1 revisions')
      .replace(/^(\d+) 分钟$/,'$1 min').replace(/^(\d+) 轮$/,'$1 turns')
      .replace(/^(独立完成|先自行尝试，再用 AI|先参考 AI，再动手)\./,(_,name)=>reportTerms[name]+'.')).join(' · ')
}

const day=(iso:string)=>iso.slice(5).replace('-','/')
const minutes=(n:number)=>n>0&&n<60?'<1':Math.floor(n/60)
const ratio=(k:number,n:number)=>n?k+' / '+n:'—'
function value(m:Measure,key:Metric){
  if(!m.n)return '—'
  if(en)return m.yes===undefined?m.value+(key==='minutes'?' min':' turns')+' ('+m.n+' tasks)':m.value+'% ('+m.yes+' / '+m.n+')'
  return m.yes===undefined?m.value+(key==='minutes'?' 分钟':' 轮')+'（'+m.n+' 项）':
    m.value+'%（'+m.yes+' / '+m.n+'）'
}
function diff(v:number|undefined,k:Metric){
  return v===undefined?'—':(v>0?'+':'')+v+(k==='turns'?tr(' 轮',' turns'):k==='minutes'?tr(' 分钟',' min'):tr(' 个百分点',' pp'))
}

function Samples({groups,inspect,unit}:{groups:Group[],inspect:(refs:number[])=>void,unit:string}){
  const [key,set]=useState('')
  const g=groups.find(g=>g.label===key)??groups[0]
  if(!g)return <p>{tr("完成任务后，在成长复盘中填写类别和完成方式，即可按同类任务核对。","Add the category and approach in your review to compare similar tasks.")}</p>
  return <>
    <label>{tr("同类任务","Similar tasks")}<select value={g.label} onChange={e=>set(e.target.value)}>
      {groups.map(group=><option key={group.label} value={group.label}>{reportLabel(group.label)}</option>)}
    </select></label>
    <table className="compare12">
      <thead><tr><th>{tr("指标","Metric")}</th>{g.before&&<th>{tr('前一'+unit,unit==='月'?'Previous month':'Previous week')}</th>}<th>{tr('所选'+unit,unit==='月'?'Selected month':'Selected week')}</th>{g.before&&<th>{tr("变化","Change")}</th>}</tr></thead>
      <tbody>{(Object.keys(metrics) as Metric[]).map(k=><tr key={k}>
        <th scope="row">{metrics[k]}</th>
        {g.before&&<td>{value(g.before[k],k)}</td>}<td>{value(g.after[k],k)}</td>
        {g.before&&<td>{diff(g.delta[k],k)}</td>}
      </tr>)}</tbody>
    </table>
    <p>{reportLabel(g.status)}</p>
    <button className="muted" onClick={()=>inspect([...(g.before?.refs??[]),...g.after.refs])}>{tr("查看任务样本","View samples")}</button>
  </>
}

function highlights({usage:u,output:o,quality:q}:Report){
  const rate=(n:number|null)=>n===null?'—':n+'%'
  if(en){
    const state=({paused:'Sync paused',failed:'Last sync failed',running:'Syncing'} as Record<string,string>)[u.status]
    return [
      ['Activity',[u.days===null?'No synced activity':u.days+' active days · '+u.threads+' chats · '+u.messages+' messages',
        state,u.syncedAt&&'Last sync '+u.syncedAt].filter(Boolean).join(' · ')],
      ['Output','Created '+o.started+' · Self-tests '+o.tested+' · Delivered '+o.delivered+' · Revisions '+o.changes+' · Pending '+o.pending],
      ['Quality','Accepted '+q.accepted+' · First pass '+rate(q.firstRate)+' · Independent verification '+rate(q.checkRate)+' ('+q.known+' recorded)']
    ]
  }
  const status=({paused:'同步已暂停',failed:'最近同步失败',running:'正在同步'} as Record<string,string>)[u.status]
  const activity=u.days===null?'暂无已同步的活动统计':'活跃 '+u.days+' 天 · '+u.threads+' 个会话 · 用户消息 '+u.messages+' 条'
  return [
    ['使用活跃度',activity+(status?'（'+status+'）':'')+(u.syncedAt?' · 最近同步 '+u.syncedAt:'')],
    ['工作产出','创建 '+o.started+' 项 · 自测 '+o.tested+' 次 · 交付 '+o.delivered+' 项 · 返工 '+o.changes+' 次 · 仍待验收 '+o.pending+' 项'],
    ['成果质量','本人验收 '+q.accepted+' 项 · 首次通过率 '+rate(q.firstRate)+' · 独立核验率 '+rate(q.checkRate)+'（已填 '+q.known+' 项）']
  ]
}

function download(r:Report,unit:string,compact:boolean){
  const lines=[tr('# AHP 成长'+unit+'报 · ','# AHP '+(unit==='月'?'monthly':'weekly')+' report · ')+r.start+tr(' 至 ',' to ')+r.end,'',
    (r.closed?tr("已结束","Completed"):tr("进行中","In progress"))+tr(' · 截至 ',' · As of ')+new Date(r.asOf).toLocaleString(locale,{hour12:false}),'',
    ...highlights(r).map(([title,line])=>'- **'+title+'**　'+line),'',
    ...(r.ai?[...scoreLines(r.ai).map(line=>'- '+line),'']:[]),
    tr("工作产出按发生日统计，交付按任务去重。下表按本人验收日统计返工。","Output is counted by event date. Deliveries count once per task. Revisions below use the acceptance date."),'']
  if(compact){
    lines.push(tr("| 时段 | 验收 | 首次通过 | 返工任务 | 返工次数 |","| Period | Accepted | First pass | Revised tasks | Revisions |"),'|---|---:|---:|---:|---:|')
    for(const [label,s] of [[tr("本期","Selected"),r.summary],[tr("上期","Previous"),r.prior]] as const){
      if(s)lines.push('| '+[label,s.completed,s.first,s.reworked,s.revisions].join(' | ')+' |')
    }
  }else{
    lines.push('| 时段 | 工作台活跃天数 | 验收 | 首次通过 | 返工任务 | 返工次数 | 专注分钟 |','|---|---:|---:|---:|---:|---:|---:|')
    const row=(title:string,s:Summary)=>lines.push('| '+[title,s.days,s.completed,s.first,s.reworked,s.revisions,
      s.seconds===null?'—':minutes(s.seconds)].join(' | ')+' |')
    row(tr("本期","Selected"),r.summary)
    if(r.prior)row(tr("上期","Previous"),r.prior)
    lines.push('','计时只包含已结束的记录。','',
      '对话行为 '+(r.field?.conversations??'—')+' 条。专项练习 '+r.training.rounds+' 轮。')
    if(r.focus)lines.push('专注 '+r.focus.blocks+' 段，手动中断 '+r.focus.interruptions+' 次。')
  }
  if(r.work){
    if(!compact)lines.push('已填写复盘 '+ratio(r.work.reported,r.work.total)+' 项。')
    for(const g of r.work.groups){
      lines.push('','## '+reportLabel(g.label),'',tr('| 指标 | 本期 | 上期 | 变化 |','| Metric | Selected | Previous | Change |'),'|---|---:|---:|---:|')
      for(const k of Object.keys(metrics) as Metric[])lines.push('| '+[metrics[k],value(g.after[k],k),
        g.before?value(g.before[k],k):'—',diff(g.delta[k],k)].join(' | ')+' |')
      lines.push('',reportLabel(g.status))
    }
  }
  if(r.actions.length)lines.push('',tr('## 下一步建议','## Next steps'),'',...r.actions.map(a=>'- '+reportLabel(a.label)+tr('。','. ')+reportLabel(a.reason)+tr('',' ')+reportLabel(a.action)))
  lines.push('',tr('## 每日记录','## Daily activity'),'',tr('| 日期 | 用户消息 | 创建 | 自测 | 交付 | 返工 | 验收 |','| Date | Messages | Created | Self-tests | Delivered | Revisions | Accepted |')+(compact?'':' 工作台记录 | 专注分钟 |'),
    '|---|---:|---:|---:|---:|---:|---:|'+(compact?'':'---:|---:|'),
    ...r.chart.filter(d=>!d.future).map(d=>'| '+[d.day,r.usage.days===null?'—':d.messages,d.started,d.tested,
      d.delivered,d.changes,d.tasks,...(compact?[]:[d.activity,r.focus?minutes(d.seconds):'—'])].join(' | ')+' |'))
  const text=lines.join('\n')+'\n'
  if(desktop)return exportReport(unit==='月',r.start,text)
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}))
  link.download='AHP-'+(unit==='月'?'monthly':'weekly')+'-'+r.start+'.md'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}

function MonthGrid({report:r,inspect,compact}:{report:Report,inspect:(ids:number[])=>void,compact:boolean}){
  const [selected,pick]=useState('')
  const d=r.chart.find(item=>item.day===selected)
  const ids=d?r.refs.filter(e=>e.day===d.day&&e.kind!=='prior').map(e=>e.id):[]
  const pad=(new Date(r.start+'T12:00:00').getDay()+6)%7
  return <>
    <div className="monthGrid" role="group" aria-label={tr("每日完成记录","Daily activity")}>
      {(en?['Mon','Tue','Wed','Thu','Fri','Sat','Sun']:Array.from('一二三四五六日',s=>'周'+s)).map(s=><small key={s}>{s}</small>)}
      {r.chart.map((item,i)=><button key={item.day} disabled={item.future} aria-pressed={selected===item.day}
        aria-label={en?item.day+(item.future?', upcoming':(r.usage.days===null?'':', messages '+item.messages)+', delivered '+item.delivered+', accepted '+item.tasks):item.day+'，'+(item.future?'尚未到达':(r.usage.days===null?'':'用户消息 '+item.messages+' 条，')+'交付 '+item.delivered+' 项，验收 '+item.tasks+' 项')}
        style={!i?{gridColumnStart:pad+1}:undefined}
        className={(!compact&&(item.activity||item.seconds))||item.tasks||item.messages||item.started||item.tested||item.delivered||item.changes?'logged':''} onClick={()=>pick(item.day)}>
        <span>{i+1}</span><b>{item.future?'—':(r.usage.days!==null?item.messages:compact?item.delivered:item.activity)||'·'}</b>
      </button>)}
    </div>
    <p aria-live="polite">{d?<>{day(d.day)}　{en?<>{r.usage.days!==null&&<>Messages {d.messages} · </>}Created {d.started} · Self-tests {d.tested} · Delivered {d.delivered} · Revisions {d.changes} · Accepted {d.tasks}</>:<>{r.usage.days!==null&&<>{tr("用户消息","Messages")} {d.messages} 条 · </>}
      创建 {d.started} 项 · 自测 {d.tested} 次 · 交付 {d.delivered} 项 · 返工 {d.changes} 次 · 验收 {d.tasks} 项
      {!compact&&<> · 工作台记录 {d.activity} 条{r.focus&&<> · 计时 {minutes(d.seconds)} 分钟</>}</>}
      </>}{!!ids.length&&<button onClick={()=>inspect(ids)}>{tr("查看当天依据","View records")}</button>}</>:
      en?'Bold figures show daily '+(r.usage.days!==null?'messages':compact?'deliveries':'records')+'. Select a date for details.':'加粗数字为每日'+(r.usage.days!==null?'用户消息数':compact?'交付数':'工作台记录数')+'。选择日期查看当天记录。'}</p>
  </>
}

function Recap({report:r,unit,compact}:{report:Report,unit:string,compact:boolean}){
  const cols=[['days',tr("工作台活跃天数","Active days")],['completed',tr("验收任务","Accepted tasks")],['first',tr("首次通过","First pass")],['reworked',tr("返工任务","Revised tasks")],['revisions',tr("返工次数","Revisions")]] as const
  return <section><h2>{tr("工作小结","Work summary")}</h2>
    <p>{en?<>Accepted {r.summary.completed} tasks. {r.summary.reworked} needed revisions, with {r.summary.revisions} revisions in total.</>:<>共验收 {r.summary.completed} 项，{r.summary.reworked} 项有返工，共返工 {r.summary.revisions} 次。</>}</p>
    {r.prior?<><table className="recap12" aria-label={tr("已结束的两期对比","Completed periods")}>
      <thead><tr><th>{tr("指标","Metric")}</th><th>{tr('前一'+unit,unit==='月'?'Previous month':'Previous week')}</th><th>{tr('所选'+unit,unit==='月'?'Selected month':'Selected week')}</th><th>{tr("变化","Change")}</th></tr></thead>
      <tbody>{cols.filter(([key])=>!compact||key!=='days').map(([key,label])=>{
        const old=r.prior![key],next=r.summary[key]
        return <tr key={key}><th scope="row">{label}</th><td>{old}</td><td>{next}</td><td>{next>old?'+':''}{next-old}</td></tr>
      })}</tbody>
    </table><p>{tr("仅对照已结束时段的记录总量。任务类型、天数和记录覆盖范围可能不同。","Totals cover completed periods only. Task mix, period length and data coverage may differ.")}</p></>:
      <p>{r.closed?tr("没有更早的可比较记录。","No earlier records to compare."):tr("本期仍在进行，结束后再与前一期比较。","A comparison with the previous period will be available when this period ends.")}</p>}
  </section>
}

type PeriodProps={monthly:boolean}&({model:Model,send:Send}|{model?:never,send?:never})

function Overview({report,choose,model,send}:{report:Report,choose:(iso:string)=>void}&PeriodProps){
  const compact=!model
  const r=compact?{...report,
    actions:report.actions.filter(a=>a.section==='work'||a.section==='field'),
    refs:report.refs.filter(e=>['work','prior','dialog'].includes(e.kind))}:report
  const monthly=r.basis==='month',unit=monthly?'月':'周'
  const [exporting,saving]=useState(false)
  const [notice,notify]=useState('')
  async function saveReport(){
    saving(true);notify('')
    try{
      if(await download(r,unit,compact))notify(tr(unit+'报已保存','Report saved'))
    }catch{notify(tr("保存失败。请选择可写入的目录，并使用 .md 扩展名。","Could not save. Choose a writable folder and use the .md extension."))}
    finally{saving(false)}
  }
  const [proposal,pick]=useState('')
  const picker=useRef<HTMLDetailsElement>(null)
  const running=model?.trials?.entries[0]?.active||model?.trials?.clockError||model?.trials?.unavailable
  function review(token:string){
    pick(token)
    if(picker.current){
      picker.current.open=true
      picker.current.focus()
      picker.current.scrollIntoView({block:'center'})
    }
  }
  const {training:t,focus:f,work:w}=r
  const source=useRef<HTMLDetailsElement>(null)
  const [filter,set]=useState<number[]>([])
  const inspect=(ids:number[])=>{
    set(ids)
    const el=source.current
    if(el){el.open=true;el.focus();el.scrollIntoView({block:'start'})}
  }
  const refs=filter.length?r.refs.filter(e=>filter.includes(e.id)):r.refs
  return <div className="weekly12">
    <div className="dates12">
      <div><small>{monthly?tr("自然月","Calendar month"):r.basis==='routine'?tr("计划周","Scheduled week"):tr("自然周","Calendar week")}　·　{r.closed?tr("已结束","Completed"):tr('本'+unit+'进行中','In progress')}</small>
        <h2>{r.start}{tr(' 至 ',' to ')}{r.end}</h2></div>
      <div><button className="muted" disabled={!r.previous} onClick={()=>r.previous&&choose(r.previous)}>{tr('上一'+unit,monthly?'Previous month':'Previous week')}</button>
        <button className="muted" disabled={!r.following} onClick={()=>r.following&&choose(r.following)}>{tr('下一'+unit,monthly?'Next month':'Next week')}</button>
        {r.closed&&<button onClick={()=>choose('current')}>{tr('查看本'+unit,monthly?'This month':'This week')}</button>}
        <button className="muted" disabled={exporting} onClick={saveReport}>{tr('导出'+unit+'报',monthly?'Export monthly report':'Export weekly report')}</button></div>
    </div>
    {notice&&<p role="status">{notice}</p>}
    {r.ai&&<PeriodAnalysis ai={r.ai}/>}
    <section className="overview12">
      <dl className="periodHighlights">
        {highlights(r).map(([title,detail])=><div key={title}><dt>{title}</dt><dd>{detail}</dd></div>)}
      </dl>
      {!compact&&<div className="counts12">
        <div><small>{tr("工作台活跃天数","Active days")}</small><strong>{r.days}<span>{r.goal?' / '+r.goal:' 天'}</span></strong></div>
        <div><small>{tr("对话行为","Chat behavior")}</small><strong>{r.field?.conversations??'—'}<span> 条</span></strong></div>
        <div><small>{tr("专注计时","Focus timer")}</small><strong>{f?minutes(f.seconds):'—'}<span> 分钟</span></strong></div>
        <div><small>真实任务验收</small><strong>{r.field?.completed??w?.total??'—'}<span> 项</span></strong></div>
      </div>}
      {monthly?<MonthGrid report={r} inspect={inspect} compact={compact}/>:<table aria-label={tr("每天的完成记录","Daily activity")}><thead><tr><th>{tr("项目","Metric")}</th>{r.chart.map(d=><th key={d.day}>{day(d.day)}</th>)}</tr></thead>
        <tbody>{(['messages','started','tested','delivered','changes','tasks','activity','seconds'] as const)
          .filter(k=>!compact||(k!=='activity'&&k!=='seconds')).map(k=><tr key={k}>
          <th scope="row">{{messages:tr("用户消息","Messages"),started:tr("创建任务","Created"),tested:tr("自测次数","Self-tests"),delivered:tr("交付任务","Delivered"),
            changes:tr("返工次数","Revisions"),activity:tr("工作台记录","Records"),seconds:tr("计时分钟","Minutes"),tasks:tr("任务验收","Accepted tasks")}[k]}</th>
          {r.chart.map(d=>{
            const hidden=d.future||(k==='messages'&&r.usage.days===null)||(k==='seconds'&&!f)||(k==='tasks'&&!w&&!r.field)
            return <td className={!hidden&&d[k]?'record12':''} key={d.day}>{hidden?'—':k==='seconds'?minutes(d[k]):d[k]}</td>
          })}
        </tr>)}</tbody>
      </table>}
      <p>{tr("使用活跃度按 Codex 用户消息统计。工作产出按发生日统计，交付按任务去重。独立核验率只看已填写核验结果的 AI 协作任务。","Activity counts your Codex messages. Output uses event dates and counts each delivered task once. The verification rate includes only AI-assisted tasks with recorded verification results.")}</p>
      <p>{!compact&&'验收、获准的对话行为与练习计入工作台活跃天数。计时按结束日统计。'}{tr("— 表示未启用或缺少样本。","A dash means tracking was off or no samples were available.")}</p>
    </section>
    <Recap report={r} unit={unit} compact={compact}/>
    {(!compact||!r.ai||r.actions.length>0)&&<section>
      <div className="lessonHead"><h2>{tr("下一步建议","Next steps")}</h2><small>{tr("本机规则 · 可核对依据","Local rules · Linked records")}</small></div>
      {!compact&&r.locked?<p>独立测评尚未结束。完成后再查看练习细节和建议。</p>:
        !r.actions.length?<p>{tr('本'+unit+'暂无具体建议。','No suggestions for this period.')}{!compact&&<a href="#routine">查看成长计划</a>}</p>:
        r.actions.map(a=><div className="advice12" key={a.section}>
          <div><h3>{reportLabel(a.label)}</h3><p>{reportLabel(a.reason)}</p><div>{reportLabel(a.action)}</div></div>
          <div><button className="muted" onClick={()=>inspect(a.refs)}>{tr('核对 '+a.refs.length+' 条依据','Review records ('+a.refs.length+')')}</button>
            {!compact&&!running&&r.proposals?.filter(p=>p.section===a.section).map(p=>
              <button key={p.token} onClick={()=>review(p.token)}>试行这个建议</button>)}
            {!compact&&<a href={'#'+a.page}>前往查看 →</a>}</div>
        </div>)}
    </section>}
    {model&&<>
    {running?<a href="#experiment">查看已有成长实验 →</a>:!!r.proposals?.length&&
      <details className="picker13" ref={picker} tabIndex={-1}>
        <summary>设计一个七天实验</summary>
        <ProposalPicker options={r.proposals} period={r.start} selected={proposal} pick={pick} send={send}
          rev={model.trials?.rev??0}/>
      </details>}
    <div className="pair12">
      <section><h2>实战表现</h2>
        {r.field&&<><p>{tr("首次验收通过","First-pass acceptance")}　{ratio(r.field.first,r.field.completed)}</p>
          <p>恢复后完成 {r.field.returned} 项 · 对话行为 {r.field.conversations} 条</p></>}
        <p>对话观察仅作回顾，不计入能力分数。</p>
        <a href="#today">查看十二周轨迹 →</a>
        {!!(t.tests.length||t.lessons||t.rounds||t.unavailable)&&<details><summary>可选测评与训练</summary>
        {t.unavailable&&<p role="alert">部分记录未通过校验，统计可能不完整。</p>}
        {t.tests.length?t.tests.map(p=><button className="muted" key={p.ref} onClick={()=>inspect([p.ref])}>{p.label} · {p.score} 分</button>):<p>本{unit}没有完整的独立测评。</p>}
        <p>推理示例 {t.lessons} 次 · 专项 {t.rounds} 轮</p>
        {!r.locked&&<><p>专项新题无提示答对　{ratio(t.independent,t.fresh)}</p><p>使用提示 {t.hinted} 题 · 复习 {t.repeats} 题</p></>}
        {!r.locked&&!!t.recalled&&<p>其中到期复习无提示答对　{ratio(t.retained??0,t.recalled)}</p>}
        <p>按本{unit}完成的轮次统计，专项不计入独立测评分。</p>
        </details>}
      </section>
      <section><h2>专注与中断</h2>
        {f?<><p>{tr("已结束","Completed")} {f.blocks} 段 · 手动中断 {f.interruptions} 次</p>
          <p>每小时中断　{f.rate===null?'—（累计不足一小时）':f.rate+' 次'}</p>
          <p>恢复 {f.returns} 次 · 用时中位数 {f.median===null?'—':f.median+' 秒'}</p>
          <p>按计时段结束日期归属，计时不能衡量实际注意力。</p></>:<p>未启用本机专注计时。<a href="#focus">查看设置</a></p>}
      </section>
    </div>
    <section><h2>工作效率与实战</h2>
      {w?<><p>{tr("首次验收通过","First-pass acceptance")}　{ratio(w.once,w.total)}　·　已填写复盘　{ratio(w.reported,w.total)}</p>
        {!r.locked&&<p>关联任务 {w.linked} 项，自述使用 {w.used} 项。七天回访中独立复用 {ratio(w.alone,w.followed)}，待回访 {w.pending} 项。</p>}
        <Samples groups={w.groups} inspect={inspect} unit={unit}/>
        <p>只比较两个完整周期内类别与完成方式相同的任务。单项两期各至少三条才显示差值。难度差异和自述偏差都可能影响结果。</p>
        <a href="#impact">查看成长复盘 →</a>
      </>:<p>未启用本机效果评估。<a href="#impact">查看设置</a></p>}
    </section>
    </>}
    {compact&&!!w?.groups.length&&<section><h2>{tr("同类任务对比","Similar task comparison")}</h2>
      <Samples groups={w.groups} inspect={inspect} unit={unit}/>
    </section>}
    <details className="refs12" ref={source} tabIndex={-1}>
      <summary>{tr(unit+'报依据','Report sources')} · {refs.length} / {r.refs.length}{tr(' 条','')}</summary>
      {filter.length>0&&<button className="muted" onClick={()=>set([])}>{tr("显示全部依据","Show all records")}</button>}
      {refs.map(e=><div key={e.id}><b>{day(e.day)} · {sections[e.kind]}</b><span>{reportLabel(e.detail)}</span>
        {e.task&&<small>{tr('任务','Task')} {e.task} / {tr('记录','Record')} {e.rev}</small>}</div>)}
    </details>
    <p>{tr('截至 ','As of ')}{new Date(r.asOf).toLocaleString(locale,{hour12:false})}{tr('。评分沿用已复核的累计结果，活动按所选周期统计。导出的 Markdown 只含统计和建议，请妥善保管。','. Scores are cumulative. Activity covers the selected period. Exported Markdown contains statistics and suggestions. Keep it private.')}</p>
  </div>
}

export function Weekly({model,send,monthly}:{model:Model,send:Send,monthly:boolean}){
  return <>
    <div className="periodSwitch" aria-label={tr("报告周期","Period")}>
      <a href="#weekly" aria-current={!monthly?'page':undefined}>{tr("周报","Weekly")}</a>
      <a href="#monthly" aria-current={monthly?'page':undefined}>{tr("月报","Monthly")}</a>
    </div>
    <Period model={model} send={send} monthly={monthly}/>
  </>
}

export function Period(props:PeriodProps){
  const {model,monthly}=props
  const unit=monthly?'月':'周',action=monthly?'monthly':'weekly'
  const [period,select]=useState(model?'':'current')
  const [attempt,retry]=useState(0)
  const [response,save]=useState<{model?:Model,period:string,attempt:number,report?:Report,consent?:boolean}>()
  useEffect(()=>{
    if(model)return
    const refresh=()=>{if(!document.hidden)retry(n=>n+1)}
    const bus=new BroadcastChannel('ahp-local-coach')
    bus.onmessage=refresh
    document.addEventListener('visibilitychange',refresh)
    const midnight=new Date().setHours(24,0,0,0)
    const timer=window.setTimeout(refresh,midnight-Date.now()+500)
    return ()=>{bus.close();document.removeEventListener('visibilitychange',refresh);window.clearTimeout(timer)}
  },[model,attempt])
  useEffect(()=>{
    let valid=true
    signed<Report>('coach',JSON.stringify({action,nonce:crypto.randomUUID(),plan:period}))
      .then(report=>{if(valid)save({model,period,attempt,report})})
      .catch(error=>{if(valid)save({model,period,attempt,consent:error instanceof ConsentRequired})})
    return ()=>{valid=false}
  },[period,model,attempt,action])
  if(!response||response.model!==model||response.period!==period||response.attempt!==attempt)return <p role="status">{tr("正在核对本机记录…","Checking local records…")}</p>
  if(response.consent)return <article><h2>{tr("尚未启用本机报告","Local reports are off")}</h2>
    <p>{tr('启用后可在这里查看'+unit+'报。Codex 对话同步需要单独授权。','Turn on local reports to see this report. Codex sync requires separate permission.')}</p>
    <a href="#settings">{tr("前往授权与数据 →","Open settings →")}</a></article>
  if(!response.report?.summary||!response.report.usage||!response.report.output||!response.report.quality||response.report.version!==action+'-v1')return <div role="alert"><p>{tr(unit+'报暂不可用。请核对本机日期、授权和服务版本后重试。','Report unavailable. Check the local date, permissions and service version.')}</p>
    <button onClick={()=>{select(model?'':'current');retry(attempt+1)}}>{tr('重新读取'+unit+'报','Retry')}</button></div>
  return <Overview key={response.report.start} report={response.report} choose={select} {...props}/>
}
