import {useState} from 'react'
import type {Report} from './Reports'
import {Clarify} from './Clarify'
import './portrait.css'
import {JointPages} from './JointPaper'
import type {Answers} from './PersonalQuestions'

type Action={action:string,chats:number,contexts:string[],refs:number[],checks:{context:string,peak:number,remaining:number,repeatable:boolean}[]}
type Topic={name:string,refs:number[],counts:Record<string,number>,chats:number}
type Week={title:string,trigger:string,task:string,check:string}
export type Overview={version:string,headline:string,recurring:Action[],pairs:number[][],gaps:{title:string,detail:string,task:string,refs:number[]}[],topics:Topic[],weeks:Week[],planId:string}
type Data={report:Report,info:Overview}
const papers=[
  ['书面语言与人格','Moreno 等 · 23 项研究','语言指标和大五人格的综合相关系数约为 0.26–0.30，文本类型会影响结果。这里仅列相关行为。','https://doi.org/10.1016/j.paid.2021.110818'],
  ['助手对话的局限','Peters 等 · 预印本','在该研究的普通助手情境下，平均相关系数为 0.117。不能把任务指令当成人格测验。','https://arxiv.org/abs/2405.13052'],
  ['不同情境下的行为','Fleeson · 三项经验取样研究','同一个人在不同时间和场景下会有明显变化。这里检查去掉高频场景后是否仍有证据。','https://pubmed.ncbi.nlm.nih.gov/11414368/'],
  ['把意图落到行动','Sheeran 等 · 642 项检验','把触发条件与行动配对、预演计划与较大的干预效果有关。四周路线为每个动作设置触发时机。','https://doi.org/10.1080/10463283.2024.2334563'],
  ['记录目标进展','Harkin 等 · 138 项研究','跟踪进展平均有助于实现目标。这里提供本地勾选，完成记录不参与评分。','https://pubmed.ncbi.nlm.nih.gov/26479070/']
]

function References({report,ids}:{report:Report,ids:number[]}){
  return <div className="quoteList">{ids.map(i=>{
    const e=report.behavior!.cases[i]
    return <blockquote key={i}>{e.quote}<small>会话 {e.chat} · 消息 {e.item} · {e.context} · {e.action}</small></blockquote>
  })}</div>
}
function Highlights({info,report}:Data){
  const [index,set]=useState(0)
  const current=info.recurring[index]
  if(!current)return <p>未达到跨场景复现门槛。请结合下方原句核对单个场景。</p>
  return <div className="patterns4">
    <div><h3>可复用的做法</h3><p>选择一项，查看支持它的情境和原句。</p>
      {info.recurring.map((r,i)=><button type="button" key={r.action} onClick={()=>set(i)} aria-pressed={index===i}>
        <b>{r.action}</b><i><u style={{width:100*r.chats/info.recurring[0].chats+'%'}}/></i><span>{r.chats} 个会话</span>
      </button>)}
    </div>
    <div className="stress" key={current.action}>
      <h3>{current.action} · {current.contexts.length} 类场景</h3>
      <p>{current.contexts.join('　/　')}</p>
      <b>{current.checks.every(c=>c.repeatable)?'移除最高频场景后仍可重复':'对场景选择敏感'}</b>
      <p>去掉「{current.checks[0].context}」的记录，仍有 {current.checks[0].remaining} 个会话，{current.checks[0].repeatable?'仍满足':'不再满足'}跨场景复现条件。</p>
      <details><summary>复核 {current.refs.length} 条依据及移除结果</summary>
        {current.checks.map(c=><p key={c.context}>去掉{c.context}（涉及 {c.peak} 个会话），剩 {c.remaining} 个会话 · {c.repeatable?'可重复':'待复核'}</p>)}
        <References report={report} ids={current.refs}/>
      </details>
    </div>
  </div>
}

function MapPanel({info,report}:Data){
  const [topic,set]=useState(0)
  const current=info.topics[topic]
  if(!current)return <article><h2>知识能力地图</h2><p>没有附领域标签的知识引文，暂不绘制分布。</p></article>
  const refs=report.dimensions['知识结构'].evidence
  const links=current.refs.map(i=>refs[i])
  const other=[...new Set(links.flatMap(e=>e.domains??[]))].filter(k=>k!==current.name)
  return <article id="knowledge4">
    <h2>知识能力地图</h2>
    <p>每格是涉及该指标的不同会话数。空白表示没观察到，领域可以重叠，颜色深浅只表示记录多少。</p>
    <div className="map4">
      <div className="matrix">
        <div><span>领域 · 会话</span><span>广度</span><span>深度</span><span>关联</span></div>
        {info.topics.map((t,i)=><button key={t.name} onClick={()=>set(i)} aria-pressed={i===topic}>
          <span>{t.name} · {t.chats}</span>
          {Object.entries(t.counts).map(([key,n])=><span key={key} title={key} className={'heat h'+Math.min(n,3)}>{n||'—'}</span>)}
        </button>)}
      </div>
      <div className="examples" key={current.name}>
        <h3>{current.name} · {current.chats} 个会话</h3>
        <p>{other.length?'同一引文还涉及 '+other.join('、'):'未标注关联领域。'}</p>
        <div className="quoteList">{links.map((e,i)=><blockquote key={i}>{e.quote}
          <small>{e.indicator} · {e.direction} · 会话 {e.chat} · 消息 {e.item}</small></blockquote>)}</div>
      </div>
    </div>
  </article>
}

function Growth({info}:{info:Overview}){
  const id='ahp.practice.'+info.planId
  const [failed,warn]=useState(false)
  const [mask,set]=useState(()=>{
    try{const n=Number(localStorage.getItem(id));return Number.isInteger(n)&&n>=0&&n<16?n:0}
    catch{return 0}
  })
  const done=info.weeks.filter((_,i)=>mask&(1<<i)).length
  function toggle(i:number){
    const next=mask^(1<<i)
    set(next)
    try{if(next)localStorage.setItem(id,String(next));else localStorage.removeItem(id);warn(false)}
    catch{warn(true)}
  }
  if(!info.weeks.length)return null
  return <article id="practice4">
    <div className="goalTitle"><h2>四周成长路线</h2><b aria-live="polite">已完成 {done} / 4</b></div>
    <div className="meter"><i style={{width:done*25+'%'}}/></div>
    <p>{failed?'此浏览器禁止保存，勾选只在本次打开期间有效。':'按验收条件勾选。仅在当前浏览器保存这份报告的完成状态，不改变评分。'}</p>
    <div className="weekGrid">{info.weeks.map((w,i)=><section key={w.title} className={mask&(1<<i)?'checked':''}>
      <small>第 {i+1} 周</small><h3>{w.title}</h3>
      <p><b>{w.trigger}</b>，{w.task}</p><p>验收 · {w.check}</p>
      <button aria-pressed={!!(mask&(1<<i))} onClick={()=>toggle(i)}>{mask&(1<<i)?'✓ 已完成':'标记完成'}</button>
    </section>)}</div>
  </article>
}

export function Portrait({report,answers}:{report:Report,answers:Answers}){
  const info=report.portrait
  if(!info||!report.behavior||(!report.joint&&!report.behavior.cases.length))return null
  const lead=info.recurring[0]
  return <div className="v4" key={info.planId}>
    <div className="jump4">
      {report.joint&&<a href="#type5">MBTI</a>}<a href="#overview4">综合画像</a>{!!report.followup?.questions.length&&<a href="#clarify">补充说明</a>}<a href="#knowledge4">知识地图</a><a href="#practice4">成长路线</a>
      <a href="#audit4">行为复核</a><a href="#radar4">六维评分</a><a href="#papers4">研究依据</a>
      <button onClick={()=>{document.body.classList.add('summaryPrint');try{window.print()}finally{document.body.classList.remove('summaryPrint')}}}>{report.joint?'打印 / 保存 PDF':'打印摘要'}</button>
    </div>
    <article id="overview4">
      <small>综合画像　/　{report.source??'ChatGPT'}　·　{report.behavior.chats} 个有标注的会话</small>
      <h2>{info.headline}</h2>
      {lead&&<p>「{lead.action}」在 {lead.chats} 个会话、{lead.contexts.length} 类场景中出现。仅统计排除反例引文后仍能跨场景重复的动作。</p>}
      <Highlights info={info} report={report}/>
      {info.pairs.length>0&&<details className="pairList"><summary>前两项在 {info.pairs.length} 个会话中共同出现 · 查看原句对照</summary>
        <p>同一会话内各举一例，无法据此确定先后关系或任务结果。</p>
        {info.pairs.map((pair,i)=><References key={i} report={report} ids={pair}/>)}
      </details>}
    </article>
    {!!info.gaps.length&&<article className="gaps4"><h2>潜在盲点与证据缺口</h2>
      <div>{info.gaps.map(g=><section key={g.title}><h3>{g.title}</h3><p>{g.detail}</p>
        <b>{g.task}</b>{g.refs.length>0&&<details><summary>查看 {g.refs.length} 个会话的引文</summary>
          <References report={report} ids={g.refs}/></details>}</section>)}</div>
    </article>}
    {report.followup&&<Clarify key={report.followup.key} data={report.followup} behavior={report.behavior}/>}
    <MapPanel info={info} report={report}/>
    <Growth info={info}/>
    <article id="papers4"><details><summary>心理学研究依据 · 5 篇文献</summary>
      <p>这些研究用于设计检查方式，未验证 AHP 的量表、门槛或个人结论。只有主动打开论文链接时才访问外部网站。</p>
      {papers.map(([label,by,why,href])=><section key={href}><a href={href} rel="noreferrer noopener" target="_blank">{label} ↗</a>　{by}<p>{why}</p></section>)}
    </details></article>
    <PrintReview report={report} info={info} answers={answers}/>
  </div>
}

function PrintReview({report,info,answers}:Data&{answers:Answers}){
  const b=report.behavior!
  const joint=report.joint
  const offset=joint?2+new Set(joint.questions.map(q=>!!q.pair)).size:0
  const footer=(page:number)=><div className="folio"><span>AHP　/　{report.source??'ChatGPT'}　·　仅供个人复核</span><span>0{page}　/　0{offset+2}</span></div>
  return <div className={joint?'paper jointPaper':'paper'}>
    {joint&&<JointPages report={report} answers={answers} footer={footer}/>}
    <section><small>AHP　 /　 {report.joint?'5.1':'04'}　　 {report.source??'ChatGPT'}　 ·　 {report.created.slice(0,10)}</small>
      <h2>{info.headline}</h2>
      <p>依据 {b.chats} 个会话的 {b.cases.length} 段去重引文。短句和任务分布会影响观察，不能据此判断稳定人格。</p>
      <h3>跨场景重复出现的做法</h3>
      {info.recurring.map(r=><div className="sheetRow" key={r.action}><b>{r.action}</b>
        <span>{r.chats} 个会话</span><span>{r.contexts.length} 类场景</span>
        <span>{r.checks.every(c=>c.repeatable)?'移除最高频场景后仍可重复':'对场景选择敏感'}</span></div>)}
      <h3>值得继续核实的地方</h3>
      {info.gaps.map(g=><div className="sheetBox" key={g.title}><b>{g.title}</b><p>{g.detail}</p><p>{g.task}</p></div>)}
      <h3>六维证据强度</h3>
      <div className="sixPrint">{Object.entries(report.dimensions).map(([k,m])=><div key={k}>{k}<b>{m.strength.index??'证据不足'}</b></div>)}</div>
      <p>分数描述支持证据的方向和重复程度，无法据此作人群排名。{joint?'各平台的达标情况见第 2 页。':'原句和计算方法见本地交互报告。'}</p>{footer(offset+1)}
    </section>
    <section><small>AHP　 /　 {report.joint?'5.1':'04'}　　 个人练习单</small><h2>从知识记录到四周练习</h2>
      <h3>涉及会话较多的领域</h3>
      {info.topics.slice(0,5).map(t=><div key={t.name} className="sheetRow topicPrint"><b>{t.name}</b><span>{t.chats} 个会话</span><span>广度 {t.counts['知识广度']}　 深度 {t.counts['知识深度']}　 关联 {t.counts['跨领域关联']}</span></div>)}
      <p>每项按不同会话计数，零条只说明缺少材料。不同领域可重叠。</p>
      <h3>每周完成一次检查</h3>
      {info.weeks.map((w,i)=><div key={w.title} className="sheetBox"><b>□　第 {i+1} 周　{w.title}</b>
        <p>{w.trigger}，{w.task}</p><p>验收 · {w.check}</p></div>)}
      <p>参考 Sheeran 等的执行意图研究与 Harkin 等的进展监测研究。完成记录不参与评分。</p>{footer(offset+2)}
    </section>
  </div>
}
