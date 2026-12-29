import {useState} from 'react'
import {direction,typeCode,type QuizData,type Answers} from './PersonalQuestions'
import './quiz.css'

export function Quiz({data}:{data:QuizData}){
  const {questions,preferences}=data
  const [answers,setAnswers]=useState<Answers>({})
  const [index,move]=useState(0)
  const count=Object.keys(answers).length
  const active=questions[index]
  const code=typeCode(data,answers)
  const personal=questions.filter(q=>!q.pair&&answers[q.id]!==undefined)
  function select(i:number){
    if(!active)return
    const next={...answers,[active.id]:i}
    setAnswers(next)
    const pending=questions.findIndex((q,j)=>j>index&&next[q.id]===undefined)
    const first=questions.findIndex(q=>next[q.id]===undefined)
    move(pending>=0?pending:first<0?questions.length:first)
  }
  return <main className="quizApp">
    <div className="quizBrand"><b>AHP</b>　个人画像　/　补充测试
      <button disabled={!count} onClick={()=>{setAnswers({});move(0)}}>清除回答</button></div>
    <div className="quizLayout">
      <article className="quizTask">
        <div className="quizMeta" aria-live="polite">已回答 {count} / {questions.length}　·　即时倾向 {code}</div>
        <div className="quizTrack"><i style={{width:(questions.length?count/questions.length*100:100)+'%'}}/></div>
        {active?<div key={active.id}>
          <div className="quizMeta">第 {index+1} 题　/　{active.topic} · {active.why}</div>
          <h1 aria-live="polite">{active.prompt}</h1>
          {[...active.options,'视情况而定'].map((option,i)=><button key={i} className="quizOption"
            aria-pressed={answers[active.id]===i} onClick={()=>select(i)}>
            <b>{'ABC'[i]}</b>{option}</button>)}
        </div>:<div className="quizDone"><h1>{count===questions.length?'补充测试完成':'当前结果'}</h1>
          <p>{code.includes('?')?'部分偏好仍未确定，可回看相关题目。':'各组已有方向，请结合实际经历理解这个组合。'}</p>
          <p>选择下方题号可以回看或修改答案。</p></div>}
        <nav aria-label="切换题目">{questions.map((q,i)=><button key={q.id} className={answers[q.id]!==undefined?'done':''}
          aria-current={i===index?'step':undefined} onClick={()=>move(i)}>{i+1}</button>)}</nav>
        <div className="quizActions">
          <button disabled={index===0} onClick={()=>move(index-1)}>← 上一题</button>
          {active&&<button onClick={()=>move(index+1)}>跳过本题 →</button>}
        </div>
      </article>
      <article className="quizResult" aria-live="polite">
        <div className="quizCode"><span>MBTI 倾向　/　即时结果</span><strong>{code}</strong>
          <span>对话基线　{preferences.pattern}</span></div>
        {preferences.axes.map((a,i)=>{
          const status=direction(data,answers,a.pair)
          return <div className="quizAxis" key={a.pair}><span>{a.name}　{a.pair}</span>
            <b>{code[i]==='?'?status:a.terms[a.pair.indexOf(code[i])]+' · '+(a.lead?'对话':'自述')}</b></div>
        })}
        {!!personal.length&&<h3>我的行为自述</h3>}
        {personal.map(q=><p key={q.id}><b>{q.topic}</b>　{q.options[answers[q.id]]??'视情况而定'}</p>)}
        <p>同一组的两次选择同向时才补入字母，问号表示暂时无法确定。此结果供自我观察，不能替代正式测评。</p>
      </article>
    </div>
    <p className="quizFoot">本机离线运行 · 本页不含聊天原句。答案仅在当前页面有效，刷新或关闭后清除。自述不改变原始评分和分析置信度。</p>
  </main>
}
