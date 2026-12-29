import type {JointData} from './Joint'
import './questions.css'

export type Question={id:string,topic:string,why:string,pair:string|null,sides:string,prompt:string,options:string[]}
export type Answers=Record<string,number>
export type QuizData={source:'Quiz',questions:Question[],preferences:{pattern:string,axes:{pair:string,lead:string|null,name:string,terms:string[]}[]}}
export type Survey={data:JointData,answers:Answers,set:(v:Answers)=>void}

export function direction(data:JointData|QuizData,answers:Answers,pair:string){
  const items=data.questions.filter(q=>q.pair===pair)
  const values=items.map(q=>q.sides[answers[q.id]]).filter(Boolean)
  if(new Set(values).size>1)return '情境不同'
  if(values.length===2)return values[0]
  return values.length&&items.some(q=>answers[q.id]===undefined)?'待补一题':'待确认'
}

export function typeCode(data:JointData|QuizData,answers:Answers){
  return data.preferences.axes.map(a=>{
    const side=direction(data,answers,a.pair)
    return a.lead||(side.length===1?side:'?')
  }).join('')
}

export function PersonalQuestions({data,answers,set}:Survey){
  const candidate=typeCode(data,answers)
  const possible=data.preferences.alternatives.filter(t=>[...candidate].every((x,i)=>x==='?'||x===t[i]))
  const count=Object.keys(answers).length
  const update=(q:Question,i:number)=>{
    const next={...answers}
    if(next[q.id]===i)delete next[q.id]
    else next[q.id]=i
    set(next)
  }
  const personal=data.questions.filter(q=>!q.pair&&answers[q.id]!==undefined)
  return <>
    {!!data.questions.length&&<details className="ask5" id="personal51">
      <summary>补充人格线索　{count} / {data.questions.length} 题　·　可跳过</summary>
      <p>请按真实经历选择，再次点击可撤销。每组 MBTI 两个情境的回答同向才补入字母。其他回答只补充行为说明。刷新或切换报告会清除选择，导出的 PDF 会包含当前回答。</p>
      <progress value={count} max={data.questions.length}/>
      {data.questions.map((q,i)=><section key={q.id}>
        <small>{i+1} / {data.questions.length}　{q.topic} · {q.why}</small><h3>{q.prompt}</h3>
        {[...q.options,'视情况而定'].map((t,j)=><button key={t} aria-pressed={answers[q.id]===j}
          onClick={()=>update(q,j)}>{t}</button>)}
      </section>)}
      <button className="clear5" onClick={()=>set({})}>清除回答</button>
    </details>}
    <div className="result5" aria-live="polite"><b>{candidate===data.preferences.pattern?'对话基线':'结合自述后'}　{candidate}</b>
      <p>{possible.length>1?'仍有 '+possible.length+' 种组合，暂不排序。':'这是待确认的组合。'}
      {data.preferences.ask.map(k=>k+' '+direction(data,answers,k)).join(' · ')}</p>
      {personal.map(q=><p key={q.id}>{q.topic}自述 · {q.options[answers[q.id]]??'视情况而定'}</p>)}
      <details><summary>查看候选组合</summary>{possible.join('　')}</details>
    </div>
    <div className="download51"><span>综合评分与分析置信度保持不变。PDF 含当前自述，未答题可留空。</span>
      <button onClick={()=>window.print()}>打印 / 保存 PDF</button></div>
  </>
}
