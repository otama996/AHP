import {tr,en,term} from './locale'
import {useState} from 'react'
import type {Report,Metric} from './Reports'
import {Behavior} from './Behavior'
import {Joint} from './Joint'
import {Portrait} from './Portrait'

export type Definitions=Record<string,Record<string,string>>
const next:Record<string,string>={
  '认知行为':'选一个最小样例，先写出成功和失败各应看到什么，再用同一个入口复测。',
  '情绪与沟通':'把反馈拆成实际看到的现象、它造成的影响、你期待的变化。请对方复述最后一项。',
  '知识结构':'选一个你熟悉的机制，用自己的话解释它何时有效，再举出一个失效条件。',
  '金融素养':'比较同一笔假设支出在不同期限下的现金流，写出计算过程和可能出现亏损的条件。',
  '逻辑表现':'选一个最近的判断，写出另一种可能解释，再找一条能区分两者的证据。',
  '人格与心理':'下一次做选择时，记下备选项、放弃它的理由和事后结果。跨情境再看是否反复出现。'
}
const value=(v:number|null)=>v===null?tr("证据不足","Insufficient data"):v+tr(" 分"," pts")
const unique=(a:(number|string)[])=>new Set(a).size

function experiment(metric:Metric,name:string){
  const rows=metric.strength.rows
  if(name==='逻辑表现'&&metric.evidence.some(e=>e.indicator==='论证结构'&&e.direction==='反例'))
    return '重新看这条反例。把绝对判断改成一个可以被推翻的假设，明确哪种观察会让你改口。若原句是在求证，先核对上下文。'
  if(name==='知识结构'&&rows['知识深度'].yes>=3)
    return '从你描述过的机制中选一个，写出正常触发、边界和失效各一个例子。换个项目后再检查规则能否复用。'
  if(name==='情绪与沟通'&&rows['沟通方式'].yes>=3&&!rows['情绪表达'].n)
    return '你已多次说清修改要求。下次遇到分歧时，补充你最担心的影响，再确认对方听到的重点和你一致。'
  if(name==='认知行为'&&rows['问题解决'].yes>=3)
    return '把原本留到交付后的检查提前写进第一条要求。指定入口、一个可观察结果和一个不该发生的结果，先在最小样例上核验。'
  if(name==='人格与心理'&&rows['开放性相关行为'].yes>=2)
    return '你多次尝试替代方案。下次切换路径前先写明保留原方案的条件，结束后再看更换是否解决了最初的问题。'
  return next[name]
}

export function Radar({names,index,choose,report,preview}:{names:string[],index:number,choose:(i:number)=>void,report?:Report,preview?:(number|null)[]}){
  const point=(i:number,r:number)=>[220+Math.sin(i*Math.PI/3)*r,148-Math.cos(i*Math.PI/3)*r]
  const scores=preview??names.map(n=>report?.dimensions[n].strength.index??null)
  return <svg viewBox="0 0 440 296" aria-label={tr("六维证据强度","Six dimensions")}>
    {[110,88,66,44,22].map(r=><polygon key={r} points={names.map((_,i)=>point(i,r).join(',')).join(' ')} fill="#f6faf9" stroke="#c6dad9"/>)}
    {names.map((name,i)=>{
      const [x,y]=point(i,110),[tx,ty]=point(i,134)
      return <g key={name} onClick={()=>choose(i)} style={{cursor:'pointer'}}>
        <path d={'M220 148 L'+x+' '+y} stroke={index===i?'#218578':'#cbdddd'} strokeDasharray="4 3"/>
        <text x={tx} y={ty+5} textAnchor={i%3===0?'middle':i<3?'start':'end'} fill={index===i?'#007568':'#52686a'} fontSize={en?12:14} fontWeight="600">{term(name)}</text>
        {(report||preview)&&<text x={tx} y={ty+(i===3? -10:20)} textAnchor={i%3===0?'middle':i<3?'start':'end'} fontSize="13" fill="#0b655f">{scores[i]??'—'}</text>}
      </g>
    })}
    {scores.map((s,i)=>{
      const j=(i+1)%6,t=scores[j]
      if(s===null||t===null)return null
      const [x1,y1]=point(i,1.1*s),[x2,y2]=point(j,1.1*t)
      return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#13897c" strokeWidth="2"/>
    })}
    {scores.every(s=>s!==null)&&<polygon points={scores.map((s,i)=>point(i,1.1*s!).join(',')).join(' ')} fill="#00766830" stroke="#007668" strokeWidth="2"/>}
    {scores.map((s,i)=>s===null?null:<circle key={i} cx={point(i,1.1*s)[0]} cy={point(i,1.1*s)[1]} r={i===index?7:5} fill="#007668" onClick={()=>choose(i)} style={{cursor:'pointer'}}><title>{term(names[i])} · {s}{tr(' 分',' pts')}</title></circle>)}
    {scores.every(s=>s===null)&&<text x="220" y="153" fill="#35605d" textAnchor="middle" fontSize="13">{tr("未评分","Unscored")}</text>}
  </svg>
}


function Indicator({name,text,metric}:{name:string,text:string,metric?:Metric}){
  const row=metric?.strength.rows[name]
  const refs=metric?.evidence.filter(e=>e.indicator===name)??[]
  return <div><dt>{name}{row&&<span>{row.n?row.n+' 个会话':'未观察到'}</span>}</dt><dd>{text}</dd>
    {row&&row.n>0&&<dd>
      <div className="meter"><i style={{width:row.points+'%'}}/></div>
      <details><summary>强度 {row.points}　·　支持 {row.yes}　反例 {row.no}　并存 {row.mixed}</summary>
        {refs.map((e,i)=><blockquote key={i}>{e.quote}<small>会话 {e.chat} · {e.direction}</small></blockquote>)}
      </details>
    </dd>}
  </div>
}

function Reading({metric,name}:{metric:Metric,name:string}){
  const {rows,n,index,covered,sensitivity:s,level}=metric.strength
  const ranked=Object.entries(rows).sort((a,b)=>b[1].yes-a[1].yes)
  const [lead,count]=ranked[0]
  const weak=Object.entries(rows).filter(([,r])=>r.n===1).map(([k])=>k)
  const missing=Object.entries(rows).filter(([,r])=>!r.n).map(([k])=>k)
  const positive=metric.evidence.find(e=>e.indicator===lead&&e.direction==='支持')
  const contrary=metric.evidence.find(e=>e.direction==='反例')
  return <article className="reading">
    <div className="split"><h2>{name} · {value(index)}</h2><span>覆盖置信度 {level}</span></div>
    <p>{n} 个会话 · {covered}/{metric.indicators} 项指标 · {metric.parts?Object.entries(metric.parts).map(([s,p])=>s+' '+(p.index??'未达标')).join(' / '):'原支持率 '} {metric.parts?'':metric.score===null?'未计分':metric.score+'%'}</p>
    <section className="insights">
      <div><h3>反复出现的行为</h3>
        {count.yes>=2?<><p>有 {count.yes} 个会话支持「{lead}」，这里只计单向支持的会话。</p>
          {positive&&<blockquote>{positive.quote}<small>会话 {positive.chat}</small></blockquote>}</>:<p>尚无跨会话重复的单向支持证据。</p>}</div>
      <div><h3>反例与判断边界</h3>
        {contrary?<blockquote>{contrary.quote}<small>会话 {contrary.chat} · {contrary.indicator} · 反例</small></blockquote>:<p>未标出直接反例，可能受提问方式和取样影响。</p>}
        {!!weak.length&&<p>仅在一个会话观察到{weak.join('、')}。</p>}
        {!!missing.length&&<p>尚缺{missing.join('、')}的直接材料。</p>}
        {s.low!==null&&<p>逐次去掉一个会话，可计分范围为 {s.low}–{s.high} 分。</p>}
        {s.lost>0&&<p>有 {s.lost} 次移除后，原有计分来源不再全部满足门槛。</p>}
      </div>
      <div><h3>下次可以试试</h3><p>{experiment(metric,name)}</p></div>
    </section>
  </article>
}

function Patterns({report}:{report:Report}){
  const refs=report.dimensions['人格与心理'].evidence
  const five=Object.keys(report.dimensions['人格与心理'].strength.rows).slice(0,5)
  return <section className="grid traits">
    <article><h2>大五人格相关行为</h2><p>数字仅表示相关会话数。普通助手对话多为任务指令，无法据此判定人格高低。<a href="https://arxiv.org/abs/2405.13052" rel="noreferrer noopener" target="_blank">研究依据</a></p>
      {five.map(k=>{
        const data=refs.filter(e=>e.indicator===k)
        return <details key={k}><summary>{k.replace('相关行为','')}<span>{data.length?unique(data.map(e=>e.chat))+' 个会话':'缺少证据'}</span></summary>
          {data.length?data.map((e,i)=><blockquote key={i}>{e.quote}<small>会话 {e.chat} · {e.direction}</small></blockquote>):<p>当前场景没有足够的直接描述。</p>}
        </details>
      })}
    </article>
    <article><h2>思考与决策</h2>
      {['问题解决','批判性思维','决策风格'].map(k=>{
        const data=Object.values(report.dimensions).flatMap(m=>m.evidence).filter(e=>e.indicator===k)
        return <div key={k}><h3>{k}</h3>{data.length?<blockquote>{data[0].quote}<small>会话 {data[0].chat} · {data[0].direction} · 共涉及 {unique(data.map(e=>e.chat))} 个会话</small></blockquote>:<p>暂缺相关记录。</p>}</div>
      })}
    </article>
  </section>
}

export function Profile({report,dimensions,index,choose}:{report?:Report,dimensions:Definitions,index:number,choose:(n:number)=>void}){
  const [answers,set]=useState<Record<string,number>>({})
  return <>
    {report?.joint&&<Joint report={report} choose={choose} answers={answers} set={set}/>}
    {report&&<Portrait report={report} answers={answers}/>}
    {report&&<div id="audit4"><Behavior data={report.behavior}/></div>}
    <ScoreDetails report={report} dimensions={dimensions} index={index} choose={choose}/>
    {report&&<Patterns report={report}/>}
  </>
}

export function ScoreDetails({report,dimensions,index,choose}:{report?:Report,dimensions:Definitions,index:number,choose:(n:number)=>void}){
  const names=Object.keys(dimensions),active=names[index]
  return <>
    <section className="grid" id="radar4">
      <article className="radar"><h2>六维画像 <label>{report?'证据强度':'尚未分析'}</label></h2>
        <Radar names={names} index={index} choose={choose} report={report}/>
        <p>分数衡量行为在样本中出现的次数和方向。缺少证据的维度留空。没有人群排名或综合能力总分。</p>
        {report&&<details className="method"><summary>分数怎么算？</summary>
          <p>同会话同指标只投一票，支持计 1，反例计 0，两者都有计 0.5。每项强度为支持票数 ÷（有记录的会话数 + 2）× 100。举例来说，只有支持票时，1 个会话为 33.3 分，6 个为 75 分。</p>
          <p>维度分取已观察指标的等权平均。至少有 3 个不同会话且覆盖 2 项指标才显示。常数 2 是小样本折减参数，未经人群校准。置信度表示覆盖情况。移除会话后的范围用于检查敏感性。</p>
          <p>{report.joint?'先分别计算两端维度分，再对达标平台等权平均。单项展示各有记录平台的平均值。移除会话时保持原有平台集合。':'原支持率按每个会话内的平均票值计算，再对会话等权平均。两种口径不可直接比较。'}版本 {report.method}</p>
        </details>}
      </article>
      <article><h2>观察指标</h2>
        <nav>{names.map((n,i)=><button key={n} aria-pressed={index===i} onClick={()=>choose(i)}>{n}</button>)}</nav>
        <dl key={active}>{Object.entries(dimensions[active]).map(([k,v])=><Indicator name={k} text={v} metric={report?.dimensions[active]} key={k}/>)}</dl>
        {!report&&<p>以上是分析标准，尚未对你的行为作出判断。</p>}
      </article>
    </section>
    {report&&<Reading metric={report.dimensions[active]} name={active}/>}
  </>
}

