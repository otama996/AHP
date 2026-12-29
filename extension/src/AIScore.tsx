import {tr,en,locale,term} from './locale'
import {useEffect,useRef,useState} from 'react'
import {Radar} from './Profile'
import {signed} from './Reports'
import {desktop} from './desktop'
import {DesktopReview,type Readiness} from './DesktopReview'

type Value=number|null
type Snapshot={growth?:number,credibility?:number,covered?:number,capacity?:number,labelled?:number,
  growthDelta?:Value,formula?:string,created?:string|null,score:Value,sample?:number,reviewed?:number,
  dimensions:Record<string,{score:Value,chats:number,counts:Record<string,number>,counter?:Record<string,number>,confidence?:string,growth?:number,credibility?:number,included?:boolean}>}
export type PeriodScore=Snapshot&{model:string,analysis:string,previous:Value,delta:Value,changes:Record<string,number>,sources:string[],
  progress:string,basis:string,updates:number,updated:string|null}
type State={enabled:boolean,synced?:boolean,review?:Readiness,archived?:(Snapshot&{source:string})[],current?:Snapshot&{analysis:string},
  history?:Record<string,{label:string,items:Snapshot[]}>}
const points=(v:Value)=>v===null?tr("证据不足","Insufficient data"):v+tr(" 分"," pts")
const change=(v:Value)=>v===null?'—':(v>0?'+':'')+points(v)
const count=(s:Snapshot)=>Object.values(s.dimensions).filter(d=>d.included??(d.score!==null)).length
export function useScores(){
  const [state,set]=useState<State>()
  const [error,warn]=useState(false)
  const ticket=useRef(0)
  const [source,select]=useState('')
  async function refresh(){
    const id=++ticket.current
    try{
      const next=await signed<State>('score',JSON.stringify({action:'view'}))
      if(id===ticket.current){set(next);warn(false)}
    }catch{if(id===ticket.current){set(undefined);warn(true)}}
  }
  useEffect(()=>{
    void refresh()
    const bus=new BroadcastChannel('ahp-local-coach')
    const read=()=>{if(!document.hidden)void refresh()}
    bus.onmessage=read
    document.addEventListener('visibilitychange',read)
    if(desktop)window.addEventListener('focus',read)
    return ()=>{bus.close();document.removeEventListener('visibilitychange',read);window.removeEventListener('focus',read);ticket.current++}
  },[])
  useEffect(()=>{
    if(!desktop||state?.review?.status!=='running')return
    const timer=setTimeout(()=>{if(!document.hidden)void refresh()},3000)
    return ()=>clearTimeout(timer)
  },[state])
  return {state,error,refresh,source,select}
}
export type Scores=ReturnType<typeof useScores>

export function AIScore({api}:{api:Scores}){
  const {state,error,source,select,refresh}=api
  const [version,setVersion]=useState(0)
  const [index,choose]=useState(0)
  const history=state?.history??{},keys=Object.keys(history)
  const selected=history[source]?source:keys.length===1?keys[0]:''
  const items=history[selected]?.items
  useEffect(()=>{setVersion(0);choose(0)},[selected,items?.[0]?.created])
  const current=items?.[version]??state?.current
  const names=Object.keys(current?.dimensions??{})
  const active=names[index],metric=current?.dimensions[active]
  const previous=items?.[version+1]
  const modern=current?.growth!=null
  const comparable=previous?.formula===current?.formula
  const gain=modern&&comparable&&previous?.growth!=null?current.growth!-previous.growth:null
  return <>
    {error&&<p role="alert">{tr("暂时无法读取评分。请检查本机报告授权和服务版本。","Unable to read scores. Check local permissions and the service version.")}<button onClick={refresh}>{tr("重新读取评分","Refresh score")}</button></p>}
    {current&&metric?<section className="aiScore" aria-label={tr("AI 评分","AI score")}>
      <div className="scoreBanner scoreSummary">
        <div className="growthTotal">
          <small>{tr("成长积分","Growth points")}</small>
          <strong>{current.growth?.toLocaleString(locale)??'—'}</strong>
          <small>{!modern?tr("旧版未记录","Not recorded"):gain==null?tr("累计 · 不设上限","Lifetime · No cap"):
            tr("较上一版 ","Since last review ")+(gain>0?'+':'')+gain.toLocaleString(locale)}</small>
        </div>
        <div className="overall">
          <small>{modern?tr("能力表现","Performance"):tr("旧版综合评分","Legacy score")}</small>
          <strong>{current.score??tr("证据不足","Insufficient data")}{current.score!==null&&<small> / 100</small>}</strong>
          <small>{tr("计入 ","Based on ")}{count(current)} / 6 {tr("个维度","dimensions")}</small>
        </div>
        <div className="credibility">
          <small>{tr("证据可信度","Evidence reliability")}</small>
          <strong>{current.credibility==null?'—':current.credibility+'%'}</strong>
          <small>{modern?<>{tr("覆盖 ","Coverage ")}{current.covered} / {current.capacity}</>:tr("旧版未记录","Not recorded")}</small>
        </div>
        <div className="scoreFilters">
          {keys.length===1?<strong className="sourceName">{term(history[selected].label)}</strong>:
            <select aria-label={tr("AI 评分来源","Score source")} value={selected} onChange={e=>select(e.target.value)}>
              <option value="">{tr("全部来源","All sources")}</option>
              {keys.map(k=><option key={k} value={k}>{term(history[k].label)}</option>)}
            </select>}
          <small>{tr("评分历史","Score history")}</small>
          {items?<select aria-label={tr("AI 评分历史","Score history")} value={version} onChange={e=>setVersion(Number(e.target.value))}>
            {items.map((item,i)=><option key={i} value={i}>{item.created?new Date(item.created).toLocaleString(locale,{hour12:false}):tr("当前范围","Current selection")} · {item.growth==null?tr("旧版 ","Legacy "):""}{points(item.score)}</option>)}
          </select>:<p>{tr("选择单一来源查看","Select one source to view history")}</p>}
        </div>
      </div>
      {!!current.sample&&<div className="sampleLine"><span>{en?'Codex reviewed '+current.sample+' excerpts from '+current.reviewed+' chats. ':<>Codex 已复核 {current.reviewed} 个会话中的 {current.sample} 条用户片段。</>}
        {modern?(en?current.labelled+' chats with labels.':current.labelled+' 个会话有标注。'):tr("旧版记录沿用当时的算法。","This record uses the earlier formula.")}</span>
        <a href="#leaderboard">{tr("查看能力表现排行榜 →","View performance rankings →")}</a></div>}
      {modern&&<details className="scoreRules"><summary>{tr("三项数据怎么算？","How these metrics work")}</summary>
        <p>{tr("成长积分按可见的复核记录累计。同一会话每项指标只算一次，支持 +1，反例 −1，两者并存 0。对应行为有明确的额外标注时，独立解决复杂问题 +5，跨领域知识迁移 +8，主动发现并纠正错误 +10，经验证的原创方案 +20。同一指标只取最高档。积分可以为负，排除或删除证据后会重新计算。",
          "Growth counts each indicator once per chat. Support earns 1, a counterexample loses 1 and mixed evidence earns 0. Explicit labels replace the base award with 5 for independent complex problem solving, 8 for cross-domain transfer, 10 for correcting an error or 20 for a verified original solution. Only the highest tier per indicator counts. Totals can be negative. Removing evidence changes the total.")}</p>
        <p>{tr("能力表现取达标维度的平均分。每个维度需覆盖至少 3 个会话，且其中至少 2 项指标各出现在至少 2 个会话中。计入的维度变化时，总分不直接比较。","Performance averages eligible dimensions. Each needs at least 3 chats and 2 indicators each observed in at least 2 chats. Changes in coverage make totals incomparable.")}</p>
        <p>{tr("证据可信度反映样本覆盖程度。22 项指标各取最多 6 个方向明确的会话，支持或反例均可，混合证据不计。合计除以 132 得到覆盖率。这个百分比不能代表评分正确的概率。","Reliability measures evidence coverage. Each of 22 indicators contributes up to 6 chats with clear support or counterevidence. Mixed votes are excluded. The total divided by 132 measures coverage, not the probability that the score is correct.")}</p>
      </details>}
      <section className="grid">
        <article className="radar"><h2>{tr("六维行为证据","Evidence by dimension")}</h2>
          <Radar names={names} index={index} choose={choose} preview={names.map(k=>current.dimensions[k].score)}/>
        </article>
        <article className="metricDetail">
          <nav aria-label={tr("选择评分维度","Select a dimension")}>{names.map((n,i)=><button key={n} aria-pressed={i===index} onClick={()=>choose(i)}>{term(n)}</button>)}</nav>
          <h2>{term(active)} · <span>{points(metric.score)}</span></h2>
          <p>{metric.chats} {tr("个会话 ·","chats ·")} {Object.keys(metric.counts).length} {tr("项指标","indicators")}{metric.confidence&&tr(" · 置信度"," · Confidence: ")+term(metric.confidence)}
          {previous&&comparable&&metric.score!==null&&previous.dimensions[active].score!==null&&
            tr(" · 较上一版 "," · Change: ")+change(Number((metric.score-previous.dimensions[active].score!).toFixed(1)))}</p>
          {metric.growth!=null&&<p className="metricPoints">{tr("成长积分 ","Growth points ")}{metric.growth.toLocaleString(locale)}　·　{tr("证据可信度 ","Evidence reliability ")}{metric.credibility}%
            {metric.included===false&&tr(" · 未计入能力表现"," · Excluded from performance")}</p>}
          <div className="evidenceRows">
            {Object.entries(metric.counts).map(([name,n])=><div key={name}>
              <span>{term(name)}</span>
              <meter aria-label={term(name)+tr("会话覆盖"," chat coverage")} value={n} max={Math.max(1,metric.chats,n)}/>
              <span>{n} {tr("个会话","chats")}{metric.counter?.[name]?tr(" · 含反例 "," · counterexamples: ")+metric.counter[name]+tr(" 个",""):''}</span>
            </div>)}
          </div>
          <p>{tr("单项维度分至少需要 3 个会话和 2 项指标。AI 识别可能有误，分数只描述样本中的行为证据。","Each dimension needs at least three chats and two indicators. Scores describe the sample. AI reviews can make mistakes.")}</p>
          <details><summary>{tr("评分方法与局限","Scoring and limitations")}</summary>
            <p>{tr("Codex 阅读你指定来源的用户消息片段，标注实际出现的行为。每个会话每项指标最多一票，支持计 1，反例计 0，两者都有计 0.5。","Codex reviews selected message excerpts. Each chat gets one vote per indicator. Supporting evidence scores 1, counterevidence 0 and mixed evidence 0.5.")}</p>
            <p>{tr("指标分为 100 × 支持票值之和 ÷（有证据的会话数 + 2）。维度分取已覆盖指标均值。分数受话题和抽样量影响，不能用于能力排名或心理诊断。","Each indicator uses 100 × the sum of votes divided by the number of chats with evidence plus two. Each dimension averages its covered indicators. Topic and sample size affect scores. Do not use them for ability ranking or diagnosis.")}</p></details>
        </article>
      </section>
    </section>:!desktop&&state&&<article className="firstReview"><h2>{tr("Codex 抽样复核","Codex sample review")}</h2>
      <p>{tr("暂无复核结果。","No reviews yet. ")}{!state.enabled&&<>{tr("请先在","Enable local reports in ")}<a href="#settings">{tr("授权与数据","Settings")}</a>{tr("中启用本机报告。",". ")}</>}{tr("在此项目的 Codex 会话中发起复核后，评分会显示在这里。","Request a review in this project’s Codex chat to see your score.")}</p>
    </article>}
    {desktop&&state&&<DesktopReview enabled={state.enabled} review={state.review} current={!!current}
      insufficient={state.current?.score===null} refresh={refresh}/>}
    {!desktop&&state&&<details className="sourceInfo aiRefresh" open={!current}>
      <summary>{tr("如何更新 Codex 抽样评分","How to update your score")}</summary>
      <p><b>{tr("Codex 对话","Codex chats")}</b>　{!state.synced&&<>{tr("先在","Sync in ")}<a href="#settings">{tr("授权与数据","Settings")}</a>{tr("中同步对话。",". ")}</>}{tr("在本项目的 Codex 会话中发送「用 Codex 抽样复核我的聊天记录，更新评分和周月报」。","Ask Codex in this project to review a sample of your chats and update your score and reports.")}</p>
      <p><b>{tr("ChatGPT 导出文件","ChatGPT exports")}</b>　{tr("在同一项目里请 Codex 复核指定的 conversations*.json 文件，并提供文件路径。两种来源都由 Codex 评分。","Ask Codex to review your conversations*.json files and provide their full paths.")}</p>
      <p>{tr("后续复核会在已有评分基础上合并新增或修改的对话证据。选中的用户片段会进入当前 Codex 会话。日常同步和查看报告不会发起复核。","Reviews merge new or modified evidence. Selected excerpts enter the current Codex chat. Routine sync and viewing reports never start a review.")}</p>
      <button className="muted" onClick={refresh}>{tr("重新读取评分","Refresh score")}</button>
    </details>}
    {!!state?.archived?.length&&<details className="sourceInfo">
      <summary>{tr("旧版自动评分存档","Archived scores")}</summary>
      <p>{tr("只供查阅，不参与当前评分和周月报。","For reference only. Excluded from current scores and reports.")}</p>
      {state.archived.map((item,i)=><details key={i}>
        <summary>{item.source==='codex'?tr("Codex 对话","Codex chats"):tr("ChatGPT 文件","ChatGPT files")} · {item.created&&new Date(item.created).toLocaleString(locale)} · {points(item.score)}</summary>
        {Object.entries(item.dimensions).map(([name,metric])=><p key={name}>{term(name)} · {points(metric.score)}</p>)}
      </details>)}
    </details>}
  </>
}

function periodMetrics(a:PeriodScore){
  if(!a.sample)return ''
  if(a.growth==null)return tr('旧版记录未保存积分和可信度。','Growth and reliability were not recorded in this version.')
  const diff=a.growthDelta
  const delta=diff==null?'':' ('+tr('较','vs ')+term(a.basis)+' '+(diff>0?'+':'')+diff+')'
  return tr('成长积分 ','Growth points ')+a.growth.toLocaleString(locale)+delta+
    tr(' · 能力表现 ',' · Performance ')+(a.score==null?tr('证据不足','Insufficient data'):a.score+' / 100')+
    tr(' · 证据可信度 ',' · Evidence reliability ')+a.credibility+'%'
}

function periodText(a:PeriodScore){
  if(en){
    const title='Cumulative Codex score'+(a.sample?' · '+points(a.score):'')
    const results=Object.entries(a.dimensions).filter(([,d])=>d.score!==null)
      .map(([name,d])=>[term(name),points(d.score),[d.confidence?term(d.confidence)+' confidence':'',
        name in a.changes?(a.changes[name]?change(a.changes[name]):'Unchanged')+' since '+term(a.basis):''].filter(Boolean).join(' · ')])
    const caveat=a.sample?'Reviewed '+a.sample+' excerpts from '+a.reviewed+' chats · '+a.sources.map(term).join(' + ')+
      ' · '+count(a)+' / 6 dimensions scored. Weekly and monthly reports share the same cumulative score.':''
    let progress=!a.updated?(a.sample?'Showing visible evidence. No matching historical version is available.':
      'No score was available at the end of this period. Later reviews do not change this report.'):
      !a.updates?'No new review. The starting score carries forward.':
      a.basis==='期初'?'Score updates this period: '+a.updates+'.':
      a.basis?'No starting score. Versions saved this period: '+a.updates+'.':'First cumulative score. No earlier score to compare.'
    if(a.basis)progress+=a.delta===null?' Scores cannot be compared across different formulas, sources, dimensions or insufficient evidence.':
      ' '+points(a.previous)+' → '+points(a.score)+' ('+(a.delta?change(a.delta):'unchanged')+').'
    if(a.updated)progress+=' Last review '+new Date(a.updated).toLocaleString(locale)+'.'
    return {title,results,caveat,progress,analysis:englishAnalysis(a.analysis)}
  }
  const title='Codex 累计评分'+(a.sample?' · '+points(a.score):'')
  const results=Object.entries(a.dimensions).filter(([,d])=>d.score!==null)
    .map(([name,d])=>[name,points(d.score),[d.confidence?'置信度'+d.confidence:'',
      name in a.changes?'较'+a.basis+(a.changes[name]?' '+change(a.changes[name]):'持平'):''].filter(Boolean).join(' · ')])
  const caveat=a.sample?'累计复核 '+a.sample+' 条用户片段，覆盖 '+a.reviewed+' 个会话。来源为 '+a.sources.join(' + ')+'。可计分 '+count(a)+' / 6 个维度。周报和月报共用累计评分。':''
  return {title,results,caveat,progress:a.progress,analysis:a.analysis}
}

// Localize only the generated suggestions. Never send excerpts to a translation service.
function englishAnalysis(text:string){
  return text
    .replace('未找到足够明确的本人行为描述。下次可以记录自己采取的步骤和验证结果。','No clear description of your actions was found. Record the steps you took and how you verified the result.')
    .replace(/^(.+?)的累计证据强度变化 (\S+) 分。/,(_,name,v)=>term(name)+' evidence changed by '+v+' points. ')
    .replace('可比维度的证据强度持平。','Evidence stayed level in comparable dimensions. ')
    .replace(/提及「(.+?)」的会话从 (\d+) 个变为 (\d+) 个。/,(_,k,n,m)=>term(k)+' appeared in '+m+' chats, previously '+n+'. ')
    .replace(/「(.+?)」仍出现在 (\d+) 个会话中。/,(_,k,n)=>term(k)+' still appears in '+n+' chats. ')
    .replace(/^(.+?)的「(.+?)」出现在 (\d+) 个会话中。/,(_,name,k,n)=>term(name)+' · '+term(k)+' appeared in '+n+' chats. ')
    .replace('能力表现需要至少 3 个会话，且同一维度至少 2 项指标各有 2 个会话。','Performance needs at least three chats and two indicators repeated across chats in one dimension. ')
    .replace('每个维度至少需 3 个会话、2 项指标，暂不计分。','Scoring needs three chats and two indicators per dimension. ')
    .replace('下次把问题拆成两个可测试的步骤，记下预期结果和实际差异。','Break a problem into two testable steps and compare the results with your expectations.')
    .replace('下次沟通时，先复述对方的顾虑，再说明自己的感受和具体诉求。','Summarize the other person’s concerns before describing how you feel and what you need.')
    .replace('挑一个用过的方法，解释它为什么有效，再举出一个失效条件。','Explain why one method worked and give an example of when it would fail.')
    .replace('选一个虚构的预算方案，分别说明现金流变化和最坏情况下的损失。','Use a fictional budget to describe cash flow changes and the worst possible loss.')
    .replace('为一个结论找出另一种解释，再记录能区分两者的证据。','Find another explanation and record evidence that distinguishes the two.')
    .replace('做下一次选择时，记下备选方案和取舍理由，事后回看落实情况。','Write down your options and reasons for choosing one. Revisit the outcome later.')
    .replace(/本期还有 (\d+) 项交付待验收。可先选一项，对照原要求复测并记下结果。/,' Deliveries awaiting review: $1. Check one against the original requirements and record the result.')
}

export function scoreLines(a:PeriodScore){
  const {title,results,caveat,progress,analysis}=periodText(a)
  return [title,periodMetrics(a),progress,...results.map(([name,v,d])=>name+' '+v+(d?tr('（',' (')+d+tr('）',')'):'')),
    analysis&&tr('分析与建议 · ','Analysis and suggestions · ')+analysis,caveat].filter(Boolean)
}

export function PeriodAnalysis({ai}:{ai:PeriodScore}){
  const {title,results,caveat,progress,analysis}=periodText(ai)
  return <article className="aiPeriod"><h2>{title}</h2>
    {!!ai.sample&&<p className="periodMetrics">{periodMetrics(ai)}</p>}
    <p className="scoreProgress">{progress}</p>
    {!!results.length&&<div className="aiMetrics">{results.map(([name,value,diff])=>
      <div key={name}>{name}<strong>{value}</strong><small>{diff}</small></div>)}</div>}
    {analysis&&<p><b>{tr("分析与建议","Analysis and suggestions")}　</b>{analysis}</p>}
    {caveat&&<small>{caveat}</small>}
  </article>
}
