import {useState} from 'react'
import type {BehaviorData} from './Behavior'
import './clarify.css'

type Option={label:string,note:string}
type Question={kind:string,title:string,why:string,prompt:string,ref:number,options:Option[]}
export type Followup={key:string,questions:Question[]}
type Answer={choice:number|null,text:string}
const blank=():Answer=>({choice:null,text:''})
const present=(a:Answer)=>a.choice!==null||a.text.trim().length>0

function restore(id:string,questions:Question[]):Answer[]|null{
  try{
    const saved=JSON.parse(localStorage.getItem(id)??'null')
    if(!Array.isArray(saved)||saved.length!==questions.length)return null
    if(saved.some((v,i)=>typeof v?.text!=='string'||v.text.length>400||
      (v.choice!==null&&(!Number.isInteger(v.choice)||!questions[i].options[v.choice]))))return null
    return saved
  }catch{return null}
}

export function Clarify({data,behavior}:{data:Followup,behavior:BehaviorData}){
  const questions=data.questions
  const id='ahp.clarify.'+data.key
  const [saved,setSaved]=useState(()=>restore(id,questions))
  const [answers,setAnswers]=useState<Answer[]>(()=>saved??questions.map(blank))
  const [step,setStep]=useState(saved?questions.length:-1)
  const [problem,setProblem]=useState(false)
  const [discard,setDiscard]=useState(false)
  const count=answers.filter(present).length
  const q=questions[step],a=answers[step]
  const evidence=q&&behavior.cases[q.ref]
  const changed=JSON.stringify(saved)!==JSON.stringify(answers)
  function edit(v:Answer){
    setAnswers(rows=>rows.map((x,i)=>i===step?v:x))
  }
  function save(){
    try{
      if(count)localStorage.setItem(id,JSON.stringify(answers))
      else localStorage.removeItem(id)
      setSaved(count?answers:null)
      setProblem(false)
    }catch{setProblem(true)}
  }
  function clear(){
    try{
      if(saved)localStorage.removeItem(id)
      setAnswers(questions.map(blank));setSaved(null);setProblem(false);setDiscard(false);setStep(-1)
    }catch{setProblem(true)}
  }
  if(!questions.length)return null
  return <article className="clarify" id="clarify">
    <div className="qTitle"><h2>补充说明</h2><small aria-live="polite">{step<0?'可选 · '+questions.length+' 题':'已回答 '+count+' / '+questions.length}</small></div>
    <p>根据初评中的疑点提问。回答只作为个人自述，不改变原分数，不上传，也不加入打印报告。</p>
    {step===-1&&<button onClick={()=>setStep(0)}>{count?'继续补充':'开始回答'}</button>}
    {q&&<section key={q.kind}>
      <small>第 {step+1} 题　·　{q.title}</small>
      <blockquote>{evidence.quote}<small>{evidence.context} · 会话 {evidence.chat} · 消息 {evidence.item}</small></blockquote>
      <p>{q.why}</p>
      <h3 aria-live="polite">{q.prompt}</h3>
      <div className="qOptions">{q.options.map((o,i)=><button key={o.label} aria-pressed={a.choice===i}
        onClick={()=>edit({...a,choice:a.choice===i?null:i})}>{o.label}</button>)}</div>
      <textarea aria-label="补充说明文字" maxLength={400} autoComplete="off" spellCheck={false} value={a.text}
        placeholder="也可以直接用自己的话说明，最多 400 字。请勿填写密码等敏感信息。"
        onChange={e=>edit({...a,text:e.target.value})}/>
      <div className="qActions">
        {step>0&&<button className="ghost" onClick={()=>setStep(step-1)}>上一题</button>}
        <button className="ghost" onClick={()=>{edit(blank());setStep(step+1)}}>跳过此题</button>
        <button disabled={!present(a)} onClick={()=>setStep(step+1)}>{step+1===questions.length?'查看补充结果':'下一题'}</button>
      </div>
      <p>尚未保存的修改只在本页有效。跳过会清空本题的当前回答。刷新或切换报告会丢失未保存的内容。</p>
    </section>}
    {step===questions.length&&<>
      <h3>{count?'我的补充画像 · 自述':'已跳过 · 初评保持原样'}</h3>
      {questions.map((question,i)=>{
        const answer=answers[i]
        if(!present(answer))return null
        const option=answer.choice===null?null:question.options[answer.choice]
        return <section className="qResult" key={question.kind}>
          <b>{question.title} · {question.prompt}</b>
          <details><summary>核对原句</summary><blockquote>{behavior.cases[question.ref].quote}</blockquote></details>
          {option&&<div>{option.label}</div>}
          {answer.text.trim()&&<div className="answerText">{answer.text}</div>}
          <p>{option?.note??'保留你的补充文字，未自动推断含义。'}</p>
        </section>
      })}
      {(count>0||saved)&&<p role="status">{!changed?'已在当前浏览器保存，可随时清除。':saved?'有未保存的修改。重新保存后会替换上次的自述。':'尚未保存。选择保存后，回答将以明文留在当前浏览器，同一浏览器的使用者可能看到。'}</p>}
      <div className="qActions">
        <button className="ghost" onClick={()=>{setDiscard(false);setStep(0)}}>{count?'修改回答':'重新回答'}</button>
        {count>0&&changed&&<button onClick={save}>保存到本机</button>}
        {!!(count||saved)&&!discard&&<button className="ghost" onClick={()=>setDiscard(true)}>清除回答</button>}
        {discard&&<><button onClick={clear}>确认清除本报告回答</button><button className="ghost" onClick={()=>setDiscard(false)}>取消</button></>}
      </div>
    </>}
    {problem&&<p role="alert">无法更改浏览器存储。请检查本机权限，原有记录可能仍在。</p>}
  </article>
}

