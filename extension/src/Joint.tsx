import {PersonalQuestions,type Survey,type Question} from './PersonalQuestions'
import type {Report} from './Reports'
import './joint.css'

type Ref={chat:string,item:string,source:string,reason:string,quote:string,start:number,end:number,revision:number}
type Axis={pair:string,name:string,terms:string[],n:number,lead:string|null,status:string,percent:number|null,
  sources:Record<string,{n:number,percent:number}>,refs:Ref[][],question:string,options:string[]}
type Preferences={pattern:string,axes:Axis[],alternatives:string[],ask:string[]}
export type JointData={
  confidence:{level:string,counts:Record<string,number>,supported:number,majority:number},
  overall:{score:number|null,count:number},questions:Question[],
  coverage:{g:number,c:number,sample:number,unique:number,reviewed:number,overlap:number,periods:Record<string,number>},
  duplicates:{source:string,chat:string,item:string,quote:string,kept:string}[],
  patterns:{action:string,refs:number[][],shared:boolean}[],preferences:Preferences
}
const sources=['ChatGPT','Codex']
const part=(p:number)=>Number(p.toFixed(1))+'%'

function Clues(props:Survey){
  const data=props.data.preferences
  return <article id="type5">
    <div className="jointHead"><div><small>工作场景中的偏好线索</small><h2>MBTI 四组倾向</h2></div><b>{data.pattern}</b></div>
    <p>只统计有偏好标注的引文。条形表示相关会话的分布，两端有记录时各占一半。问号表示方向未定。任务要求也会影响选择，这些线索无法替代正式测评。</p>
    <div className="axes5">{data.axes.map(a=><section key={a.pair}>
      <h3>{a.name}　{a.lead||'待定'} <small>{a.status}</small></h3>
      <div className="ends5">{a.terms.map((t,i)=><span key={t}>{a.pair[i]} {t} {a.percent===null?'—':part(i?100-a.percent:a.percent)}</span>)}</div>
      <div className={'axisBar'+(a.percent===null?' unknown':'')}><i style={{width:(a.percent??0)+'%'}}/></div>
      {a.n?<details><summary>{a.n} 个会话 · 展开两侧依据</summary>
        {sources.map(s=><p key={s}>{s} · {a.sources[s]?a.sources[s].n+' 个会话，'+a.pair[0]+' 占 '+part(a.sources[s].percent):'无记录'}</p>)}
        {a.refs.map((group,i)=><div key={i}><b>{a.pair[i]}　{a.terms[i]} · {group.length} 段</b>
          {group.map((e,j)=><blockquote key={j}>{e.quote}<small>{e.reason} · {e.source} 会话 {e.chat} / 消息 {e.item} · v{e.revision} [{e.start}, {e.end})</small></blockquote>)}
        </div>)}</details>:<p>没有直接材料，保留两种可能。</p>}
    </section>)}</div>
    <details><summary>怎样判断方向？</summary><p>同一会话每组只算一次，两侧都出现时各计一半。每端至少两个会话，两端均偏向同侧，平均占比达到 60% 才标出字母。阈值用于探索，百分比不表示人格概率。大五人格单独观察。</p>
      <a href="https://scholars.duke.edu/publication/1458465" target="_blank" rel="noreferrer">McCrae 与 Costa 对类型边界的研究</a></details>
    <PersonalQuestions {...props}/>
  </article>
}

export function Joint({report,choose,answers,set}:{report:Report,choose:(i:number)=>void}&Pick<Survey,"answers"|"set">){
  const {coverage:c,duplicates,patterns,overall,confidence}=report.joint!
  const shared=patterns.filter(p=>p.shared)
  return <div className="joint5">
    <article>
      <div className="jointHead"><div><small>AHP　/　5.1　　 G · ChatGPT　　 C · Codex</small><h2>{shared.length?'两个平台上，你都曾反复'+shared.slice(0,2).map(p=>p.action).join('、'):'两端还缺少重复的行为证据'}</h2></div>
        <div>{!!report.joint!.questions.length&&<><a href="#personal51" onClick={()=>document.querySelector<HTMLDetailsElement>('#personal51')?.setAttribute('open','')}>回答补充题 ↓</a>　</>}<a href="#type5">查看 MBTI ↓</a>　<a href="#overview4">成长与复核 ↓</a></div></div>
      <div className="summaryMetrics">
        <section><span>AHP 综合评分</span><div><b>{overall.score??'待定'}</b>{overall.score!==null&&' / 100'}</div>
          <p>{overall.count} / 6 个维度可计分，按证据强度等权平均</p></section>
        <section><span>分析置信度</span><div><b>{confidence.level}</b></div>
          <p>{confidence.supported} / 6 个维度的证据覆盖达到中等或以上</p></section>
      </div>
      <details><summary>为什么是这个置信度？</summary>
        <p>高 {confidence.counts.高} 项 · 中 {confidence.counts.中} 项 · 低 {confidence.counts.低} 项 · 不足 {confidence.counts.不足} 项。</p>
        <p>置信度描述证据覆盖和稳定性，不能解读为结论正确的概率。每项看会话数、指标覆盖、同一会话内的分歧，以及移除一个会话后能否继续计分。两端均达标时取较低等级，仅一端达标记为低。</p>
        <p>六维中至少 {confidence.majority} 项为高时，整体为高。否则至少 {confidence.majority} 项达到中或高时为中，其余为低。全部未达标时显示不足。置信度不参与综合评分，也不衡量 MBTI 的准确性。</p>
      </details>
      <p>已复核 ChatGPT {c.g} 条、Codex {c.sample} / {c.c} 条。去重后共 {c.reviewed} 条已复核文本。Codex 采用会话首、中、尾抽样，短指令可能较多。</p>
      <details><summary>查看去重范围与计分规则</summary>
        <p>本机共 {c.g+c.c} 条自由输入，按全文统一字符、大小写与空白后还剩 {c.unique} 条，其中 {c.overlap} 种文本两端都有。只有已复核的引文进入分析。语义相近的改写仍可能重复。</p>
        <p>同一文本或引文在不同消息重复时优先保留 ChatGPT，排除 {duplicates.length} 段重复引文。每个维度按平台分别计算，双方达标时各占一半，仅一方达标时标明来源。下方行为次数按不同会话计数。</p>
        {duplicates.map((d,i)=><blockquote key={i}>{d.quote}<small>{d.source} · {d.item} 已排除，保留 {d.kept}</small></blockquote>)}
      </details>
      <div className="jointColumns"><section><h3>六维证据强度</h3>
        <div className="compare5"><b>维度</b><b>ChatGPT</b><b>Codex</b><b>综合</b><b>置信度</b></div>
        {Object.entries(report.dimensions).map(([k,m],i)=><a className="compare5" href="#radar4" onClick={()=>choose(i)} key={k}>
          <span>{k}</span>{sources.map(s=><span key={s}>{m.parts![s].index??'—'}</span>)}
          <b>{m.strength.index??'—'}{Object.values(m.parts!).filter(p=>p.index!==null).length===1?'*':''}</b><span>{m.strength.level}</span></a>)}
        <p>* 仅一端达标　— 证据不足。点击维度查看指标。</p></section>
        <section><h3>跨平台行为 · {shared.length} 项重复出现</h3>
          {patterns.map(p=><details key={p.action}><summary>{p.action}　{p.refs[0].length} / {p.refs[1].length}　{p.shared?'双端重复':'待核实'}</summary>
            {p.refs.map((group,j)=><div key={j}><b>{sources[j]}</b>{group.map(i=>{
              const e=report.behavior!.cases[i]
              return <blockquote key={i}>{e.quote}<small>{e.context} · 会话 {e.chat} / 消息 {e.item} · v{e.revision} [{e.start}, {e.end})</small></blockquote>
            })}</div>)}</details>)}
          <p>依次为 ChatGPT / Codex 会话数。两端各至少两次，排除含反例的引文。</p>
        </section></div>
    </article>
    <Clues data={report.joint!} answers={answers} set={set}/>
  </div>
}
