type Evidence = {
  task:string, rev:number, at:string, origin:string, skill:string, prompt:string,
  choice:string, expected:string, explanation:string, passed:boolean
}
type Point = {
  code:string, label:string, at:string, score:number, first:number, transfer:boolean, evidence:Evidence[]
}
type Next = {code:string, label:string, due:string|null, ready:boolean}
export type GrowthData = {unavailable:true} | {
  version:string, points:Point[], practice:Point|null, next:Next|null, delta:number|null,
  completed:number, hasBaseline:boolean, prePending:boolean,
  skills:{skill:string,series:boolean[],reviewPasses:number}[], previousDelta:number|null,
  advice:{source:string, skill:string, text:string}|null
}

const date = (iso:string)=>new Date(iso).toLocaleString('zh-CN',{hour12:false})
const change = (n:number)=>n>0?'+'+n:String(n)

function Review({point:p}:{point:Point}){
  return <details className="evidence6">
    <summary>{p.label} · {p.score} 分　{date(p.at)}</summary>
    {p.evidence.map((e,i)=><div key={e.skill} className="entry6">
      <b>{i+1}　{e.skill} · {e.passed?'首答通过 +20':'未独立通过 +0'}</b>
      <p>{e.prompt}</p>
      <div>首次记录　{e.choice}</div>
      {!e.passed&&<div>正确答案　{e.expected}</div>}
      <p>{e.explanation}</p>
      <small>{date(e.at)} · {e.origin==='codex'?'Codex':'本机'} · 任务 {e.task.slice(0,8)} / 记录 {e.rev}</small>
    </div>)}
  </details>
}

function Trend({points}:{points:Point[]}){
  const x=(i:number)=>32+i*244/(points.length-1)
  const y=(score:number)=>108-score*.8
  return <svg className="trend6" role="img" viewBox="0 0 308 146"
    aria-label={'各轮得分，按测评顺序排列。'+points.map(p=>p.label+' 得分 '+p.score+' 分').join('，')}>
    {[0,50,100].map(v=><line key={v} x1="17" x2="291" y1={y(v)} y2={y(v)} stroke="#c6dcd8" strokeDasharray="3 4"/>)}
    <polyline fill="none" stroke="#08756b" strokeWidth="2.5" strokeLinejoin="round"
      points={points.map((p,i)=>x(i)+','+y(p.score)).join(' ')}/>
    {points.map((p,i)=><g key={p.code} textAnchor="middle" fill="#164c48" fontSize="12">
      <circle cx={x(i)} cy={y(p.score)} r="4" fill="#007668"/>
      <text x={x(i)} y={y(p.score)-10} fontWeight="bold">{p.score}</text>
      <text x={x(i)} y="134">{p.label}</text>
    </g>)}
  </svg>
}

export function Growth({data,start}:{data:GrowthData,start:(plan:string)=>void}){
  if('unavailable' in data)return <p role="alert">成长记录缺少可核验的证据，已暂停计分。请保留记录，核对作答过程。</p>
  const {points,practice,next,delta,completed,advice}=data
  const recent=points.at(-1)
  return <section className="growth6" aria-label="推理成长评分">
    <div className="lessonHead"><h3>推理成长评分</h3><small>已完成复测 {completed} / 3</small></div>
    <div className="growthBody6">
      <div>
        <div className="metrics6">
          <div><small>{recent?.label??'当前测评'}</small><strong>{recent?.score??'—'}<span> / 100</span></strong></div>
          <div><small>{data.hasBaseline?'较训练前测':completed?'较首次复测':'分数变化'}</small>
            <strong>{delta===null?'—':change(delta)}<span> 分</span></strong></div>
          {points.length>2&&data.previousDelta!==null&&<div><small>较上一轮</small>
            <strong>{change(data.previousDelta)}<span> 分</span></strong></div>}
        </div>
        {recent&&<p>独立答对 {recent.first} / 5　·　迁移题{recent.transfer?'通过':'未通过'}</p>}
        {next?.due===null&&<p>先做 5 题，留下训练前的参考分。也可以直接练习，开始训练后不再提供前测。</p>}
        {!recent&&!practice&&!next&&<p>{data.prePending?'前测尚未完成，不计分。':'尚无独立测评，完成指导练习后将安排复测。'}</p>}
        {practice&&<p>指导练习首次独立通过 {practice.first} / 5（{practice.score}%） · 迁移题{practice.transfer?'首答通过':'辅助完成'}。练习不计入测评曲线。</p>}
        {!data.hasBaseline&&practice&&<p>没有训练前测，首次复测将作为后续比较起点。</p>}
        {points.length===1&&<p>已记录一个测评点，再完成一次复测即可比较。</p>}
      </div>
      {points.length>1&&<Trend points={points}/>}
    </div>
    {advice&&<div className="advice6"><b>{advice.source}建议 · {advice.skill}</b><p>{advice.text}</p></div>}
    {completed>0&&<details className="matrix6"><summary>分项对照 · 迁移题复测通过 {data.skills.at(-1)?.reviewPasses} / {completed}</summary>
      <table aria-label="各轮测评分项对照"><thead><tr><th scope="col">推理环节</th>
        {points.map(p=><th key={p.code} scope="col">{p.label}</th>)}</tr></thead>
        <tbody>{data.skills.map(s=><tr key={s.skill}><th scope="row">{s.skill}</th>
          {s.series.map((passed,i)=><td key={points[i].code} className={passed?'pass6':'miss6'}>{passed?'对':'错'}</td>)}
        </tr>)}</tbody></table>
      <p>每个环节每轮只有一道题。对照表用于定位下一步练习，不能据此判断稳定能力。</p>
    </details>}
    {next&&<div className="lessonHead next6">
      <div>{next.due?<><b>{next.label} · {next.ready?'可开始':'尚未开放'}</b><p>开放时间　{date(next.due)}（本机时间）</p></>:
        <b>可选前测 · 每题一次，完成后查看解析</b>}</div>
      {next.ready&&<button onClick={()=>start(next.code)}>{next.due?'开始'+next.label:'开始训练前测'}</button>}
    </div>}
    {completed===3&&<p>本版三轮复测已完成。保留各轮记录，下一步可在真实任务中验证。</p>}
    <details className="rules6"><summary>评分规则与证据 · {points.length} 次测评</summary>
      <p>每套 5 题，每题答对得 20 分，完整提交后更新。不同轮次使用不同题目。曲线按轮次排列，差值比较最近测评和首个测评。没有数据时显示“—”。</p>
      <p>指导练习按每题最早记录计算，包括取消过的练习。看提示或答错后重试不增加独立通过率。复测依次间隔至少 1、7、30 天，到期后刷新进度。</p>
      <p>复测次数只表示证据覆盖。题目难度未经等值校准，分差不能证明长期能力变化。综合评分和分析置信度保持独立。版本 {data.version}</p>
      {points.slice().reverse().map(p=><Review key={p.code} point={p}/>)}
      {practice&&<Review point={practice}/>}
    </details>
  </section>
}
