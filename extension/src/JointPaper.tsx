import type {ReactNode} from 'react'
import type {Report} from './Reports'
import {direction,typeCode,type Answers} from './PersonalQuestions'
import './jointPaper.css'

function CoverRadar({report}:{report:Report}){
  const metrics=Object.entries(report.dimensions)
  const values=metrics.map(([,m])=>m.strength.index)
  const point=(i:number,r:number)=>[340+Math.sin(i*Math.PI/3)*r,242-Math.cos(i*Math.PI/3)*r]
  const vertex=(i:number)=>point(i,(values[i]??0)*1.72)
  return <svg className="coverRadar" viewBox="0 0 680 486" role="img" aria-label="六维证据强度雷达图">
    {[100,80,60,40,20].map((r,i)=><polygon key={r} points={metrics.map((_,j)=>point(j,r*1.72).join(',')).join(' ')}
      fill={i%2?'#fff':'#f3f8f8'} stroke="#c9dddc" strokeWidth="1.3"/>)}
    {metrics.map(([name],i)=>{
      const [x,y]=point(i,172),[tx,ty]=point(i,i===0?209:199)
      const anchor=i===0||i===3?'middle':i<3?'start':'end'
      return <g key={name}>
        <line x1="340" y1="242" x2={x} y2={y} stroke="#afc8c8" strokeDasharray="4 3"/>
        <text x={tx} y={ty-6} textAnchor={anchor} fontSize="18" fontWeight="600" fill="#1b3b48">{name}</text>
        <text x={tx} y={ty+20} textAnchor={anchor} fontSize={values[i]===null?16:23} fontWeight="bold"
          fill={values[i]===null?'#915f2b':'#09695f'}>{values[i]??'证据不足'}</text>
      </g>
    })}
    {values.map((v,i)=>{
      const j=(i+1)%6
      if(v===null||values[j]===null)return null
      const a=vertex(i),b=vertex(j)
      return <g key={i}><polygon points={'340,242 '+a.join(',')+' '+b.join(',')} fill="#30bb9c" fillOpacity=".3"/>
        <path d={'M'+a.join(' ')+' L'+b.join(' ')} stroke="#007767" strokeWidth="4"/></g>
    })}
    {[20,40,60,80,100].map(r=><text key={r} fill="#496973" fontSize="12" x="332" textAnchor="end" y={246-r*1.72}>{r}</text>)}
    {values.map((v,i)=>v===null?null:<circle key={i} cx={vertex(i)[0]} cy={vertex(i)[1]} r="6.5" fill="#007767" stroke="#fff" strokeWidth="2.5"/>)}
  </svg>
}

type PrintProps={report:Report,answers:Answers,footer:(n:number)=>ReactNode}

export function JointPages({report,answers,footer}:PrintProps){
  const data=report.joint!
  const {preferences:p,coverage:c,questions,overall,confidence}=data
  const candidate=typeCode(data,answers)
  const selected=Object.keys(answers).length
  const blocks=[questions.filter(q=>q.pair),questions.filter(q=>!q.pair)].filter(b=>b.length)
  return <>
    <section className="front51">
      <div className="mast51"><b>AHP　/　5.1</b><span>ChatGPT　＋　Codex　　{report.created.slice(0,10)}</span></div>
      <h1>我的综合行为画像</h1>
      <div className="hero51">
        <div><span>AHP 综合评分</span><div><b>{overall.score??'待定'}</b>{overall.score!==null&&' / 100'}</div>
          <span>{overall.count} / 6 个维度可计分</span></div>
        <div><span>分析置信度</span><div><b>{confidence.level}</b></div>
          <span>{confidence.supported} / 6 维达到中等或以上</span></div>
        <div><span>MBTI　·　{candidate===p.pattern?'对话线索':'结合自述'}</span><div><b>{candidate}</b></div>
          <span>{candidate.includes('?')?'问号表示方向未定':'探索性组合，待确认'}</span></div>
      </div>
      <h3>六维雷达图 <span>每格 20 分　 /　缺失维度留空</span></h3>
      <CoverRadar report={report}/>
      <div className="bottom51"><b>{report.portrait!.headline}</b>
        <p>复核了 {c.reviewed} 条不同文本，其中 {report.behavior!.chats} 个会话有行为标注。综合评分反映证据强度，分析置信度反映证据覆盖和稳定性。两者都不能用于能力排名。</p>
        <p>已回答 {selected} / {questions.length} 道补充题。自述仅补充偏好和行为说明，原始评分保持不变。</p>
      </div>{footer(1)}
    </section>
    <section>
      <small>AHP　 /　 5.1　　 计分依据</small><h2>综合评分与分析置信度</h2>
      <p>本机 {c.g+c.c} 条文本，全文去重后 {c.unique} 条。复核 ChatGPT {c.g} 条及 Codex 抽样 {c.sample} 条，去重后共 {c.reviewed} 条。</p>
      <h3>六维证据强度</h3>
      <div className="sheetRow sourceGrades"><b>维度</b><b>ChatGPT</b><b>Codex</b><b>综合 / 来源</b><b>置信度</b></div>
      {Object.entries(report.dimensions).map(([k,m])=><div key={k} className="sheetRow sourceGrades"><b>{k}</b>
        <span>{m.parts!.ChatGPT.index??'不足'}</span><span>{m.parts!.Codex.index??'不足'}</span>
        <span>{m.strength.index??'暂缓计分'}　{m.strength.index!==null&&(Object.values(m.parts!).every(s=>s.index!==null)?'两端等权':'单端达标')}</span><span>{m.strength.level}</span></div>)}
      <div className="sheetBox"><b>AHP 综合评分　{overall.score??'待定'}</b>
        <p>每端需有 3 个会话和 2 项指标。先平均达标来源的分数，再平均 {overall.count} 个可计分维度。</p>
        <b>分析置信度　{confidence.level}</b>
        <p>按证据覆盖与稳定性分级。单端达标记为低，两端达标取较低等级。至少 {confidence.majority} 项为高则整体为高，否则至少 {confidence.majority} 项为中或高则为中，其余为低，全部缺失时为不足。等级不代表准确率，也不影响评分。</p></div>
      <h3>MBTI 偏好　 /　 对话基线 {p.pattern}</h3>
      {p.axes.map(a=><div key={a.pair} className="line51">
        <div><b>{a.name}　{a.pair[0]} {a.terms[0]}　/　{a.pair[1]} {a.terms[1]}</b>
          <span>{a.n} 个会话　·　{a.status}</span></div>
        <div><span>{a.percent===null?'—':a.percent+'%'}</span>
          <div className={'axisBar'+(a.percent===null?' unknown':'')}><i style={{width:(a.percent??0)+'%'}}/></div>
          <span>{a.percent===null?'—':Number((100-a.percent).toFixed(1))+'%'}</span></div>
      </div>)}
      <p>占比仅描述有标注的会话。两端各至少两个会话、均偏向同侧且平均占比达到 60% 才展示字母。任务分布会影响观察，这些线索不能替代正式测评。</p>
      {footer(2)}
    </section>
    {blocks.map((block,i)=><section className={'quiz51 '+(block.length>6?'dense51':block.length<=5?'room51':'')} key={i}>
      <small>AHP　 /　 5.1　　 人格补充　　{selected} / {questions.length} 已答</small>
      <h2>{block[0].pair?'用真实经历补充 MBTI 线索':'大五人格与行为方式'}</h2>
      <p>每题可选 A、B 或「视情况而定」，也可留空。{block[0].pair?'在交互报告中作答后重新保存 PDF，首页会显示更新的组合。':'回想最近一次真实经历，选择更像当时做法的选项。'}</p>
      {!block[0].pair&&<div className="traits51">{Object.entries(report.dimensions['人格与心理'].strength.rows).slice(0,5).map(([name,r])=>
        <div key={name}>{name.replace('相关行为','')}<b>{r.n?r.n+' 个会话':'缺少引文'}</b></div>)}</div>}
      {block.map((q,j)=><div className="item51" key={q.id}>
        <small>{String((i?blocks[0].length:0)+j+1).padStart(2,'0')}　{q.topic} · {q.why}</small>
        <b>{q.prompt}</b>
        <p>A　{q.options[0]}　　 B　{q.options[1]}</p>
        <span>{['已选 A','已选 B','视情况而定'][answers[q.id]]??'未答'}</span>
      </div>)}
      {block[0].pair&&<div className="sheetBox">
        <b>结合自述　{candidate}</b>
        <p>{p.ask.map(pair=>pair+' '+direction(data,answers,pair)).join('　 /　 ')}</p>
        <p>每组两次选择方向相同才补入字母。如果回答相反或仍有缺失，则保留问号。其他情境只说明本人选择的做法，不推断人格高低。</p>
      </div>}
      {!block[0].pair&&<p>上方统计各项行为出现的对话数。自述单独保留，不会添加会话数量或改变原始评分。</p>}
      {!block[0].pair&&block.length<=5&&<div className="sheetBox"><b>如何理解这些回答</b>
        <p>主动搭话描述的是社交行为，独处或交流后能否恢复精力则是另一回事。两种答案可以同时成立。</p>
        <p>如果你在工作和生活中的反应不同，可以分别回想一次具体经历，再看哪些做法会随场景变化。</p>
      </div>}
      {footer(i+3)}
    </section>)}
  </>
}
