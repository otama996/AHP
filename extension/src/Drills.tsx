import type {Task,Send} from './Coach'
import './drills.css'
import {ApplySkill} from './Transfer'

type Question={skill:string,prompt:string,options:string[],fresh:boolean,hint:string|null}
type Answer={skill:string,prompt:string,choice:string,expected:string,correct:boolean,fresh:boolean,
  hinted:boolean,why:string,action:string,rev:number,at:string}
type Source={track:string,index:number,skill:string,at:string,due:string,task:string,rev:number,
  outcome:'miss'|'hint'|'pass',stage:number}
type Group={track:string,label:string,token:string,due:number,basis:Source[]}
type Calendar={due:number,next:string|null,items:Source[],groups:Group[],clockError:boolean}
export type Round={track:string,label:string,reason:string,version:string,total:number,answers:Answer[],current:Question|null,
  review?:{version:string,basis:Source[]}}
type Option={track:string,label:string,skills:string[],reason:string,newCount:number,remaining?:number,token:string,
  stats:{fresh:number,independent:number,hints:number,repeats:number,completed:number}}
type Ready={locked:false,pre:boolean,active:string|null,options:Option[],recall?:Calendar,capacity?:number}
export type DrillData=Ready|{locked:true}|{unavailable:true}

const isIndependent=(a:Answer)=>a.fresh&&a.correct&&!a.hinted
const time=(at:string)=>new Date(at).toLocaleString('zh-CN',{hour12:false,month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})
const reasons={miss:'上次答错',hint:'提示后答对',pass:'独立答对'}
const recallScore=(d:Round)=>d.answers.filter(a=>a.correct&&!a.hinted).length+' / '+d.total
function result(a:Answer){
  return (a.fresh?'新题':'复习')+(a.hinted?' · 用过提示':' · 无提示')+(a.correct?' · 答对':' · 答错')
}

function Evidence({task:t}:{task:Task}){
  const d=t.drill!
  const first=d.answers.filter(isIndependent).length
  const fresh=d.answers.filter(a=>a.fresh).length
  return <details className="log9">
    <summary>{d.label} · {t.state==='cancelled'?'已取消':t.state==='done'?'已完成':'本轮记录'} · 已答 {d.answers.length} / {d.total}
      {fresh>0?' · 新题无提示答对 '+first+' / '+fresh:''}</summary>
    <p>{d.reason}</p>
    {d.answers.map((a,i)=><div className="entry6" key={a.rev}>
      <b>{i+1}. {a.skill}　{result(a)}</b>
      {d.review&&<div>复习依据　{d.review.basis[i].task} / 记录 {d.review.basis[i].rev} · {time(d.review.basis[i].due)} 到期</div>}
      <p>{a.prompt}</p>
      <div>选择　{a.choice}</div>
      {!a.correct&&<div>答案　{a.expected}</div>}
      <p>{a.why}</p><div>应用　{a.action}</div>
      <small>{new Date(a.at).toLocaleString('zh-CN')} · 任务 {t.id.slice(0,8)} / 记录 {a.rev} · {d.version}</small>
    </div>)}
  </details>
}

function Exercise({task:t,send}:{task:Task,send:Send}){
  const d=t.drill!,q=d.current,last=d.answers.at(-1)
  const act=(action:string,value='')=>send(action,{task:t.id,rev:t.rev,value})
  const step=d.answers.length
  return <div className="round9" id={'task-'+t.id} tabIndex={-1}>
    <div className="lessonHead"><b>{d.label}{d.review?' · 到期复习':''}</b><small>{q?'第 '+(step+1)+' / '+d.total+' 题':t.state==='paused'?'已暂停':'已中断'}</small></div>
    <progress value={step} max={d.total}/>
    {last&&<div className="feedback9" role="status">
      <b>上一题 · {result(last)}</b>
      {!last.correct&&<p>参考答案　{last.expected}</p>}
      <p>{last.why}</p>
    </div>}
    {q?<div key={step} className="question9">
      <small>{q.skill} · {q.fresh?'新题':'复习题'}</small>
      <h3 aria-live="polite">{q.prompt}</h3>
      <p>每题点选一次即提交。看过提示的题目单独记录。</p>
      {q.options.map((o,i)=><button key={i} onClick={()=>act('answer',String(i))}>
        <b>{'ABC'[i]}</b>{o}</button>)}
      {q.hint&&<p role="status">提示　{q.hint}</p>}
    </div>:<p>恢复后将继续第 {step+1} 题。</p>}
    {q?<>{!q.hint&&<button className="muted" onClick={()=>act('hint')}>给我一个提示</button>}
      <button className="muted" onClick={()=>act('pause')}>暂停专项</button>
      <button className="muted" onClick={()=>act('interrupt')}>记录专项中断</button></>:
      <button onClick={()=>act('resume')}>继续专项</button>}
    <button className="muted" onClick={()=>{
      if(window.confirm('结束本轮？已作答的记录仍保留，已见题目将标记为复习。'))void act('cancel')
    }}>取消本轮</button>
    {step>0&&<Evidence task={t}/>}
  </div>
}

function Recall({calendar:r,send}:{calendar:Calendar,send:Send}){
  if(r.clockError)return <p role="alert">系统时间早于已有答题记录。请核对本机时间后再刷新进度。</p>
  if(!r.items.length)return null
  return <section className="recall14" aria-label="间隔复习">
    <div className="headline14">
      <div><small>间隔复习　·　已安排 {r.items.length} 题</small>
        <h2>{r.due?r.due+' 道题已到期':'当前没有到期题'}</h2></div>
      {r.next&&<span>下次到期　{time(r.next)}</span>}
    </div>
    {r.groups.map(g=><div className="group14" key={g.track} id={'recall-'+g.track} tabIndex={-1}>
      <div><b>{g.label}　·　{g.due} 题到期</b>
        <div>{g.basis.map(c=><span key={c.index}>{c.skill} · {reasons[c.outcome]}</span>)}</div>
      </div>
      <button onClick={()=>send('drill',{plan:g.track,value:g.token})}>复习{g.track==='ai'?' ':''}{g.label}（{g.basis.length} 题）</button>
    </div>)}
    <details><summary>查看安排与答题依据</summary>
      <p>每轮最多三题，每种技能一道。答错后约 1 天复习，提示后答对约 2 天，首次独立答对约 3 天。到期后独立答对，间隔逐步延长到 7、14、30 天。提前答对不会推迟复习。</p>
      {r.items.map((c,i)=><div className="item14" key={c.track+c.index}>
        <b>{i<r.due?'已到期':'待复习'}　{time(c.due)}</b>
        <span>{c.skill} · {reasons[c.outcome]}</span><small>{time(c.at)}　任务 {c.task} / 记录 {c.rev}</small>
      </div>)}
    </details>
  </section>
}

function Menu({data,send}:{data:Ready,send:Send}){
  const start=(o:Option)=>{
    if(data.pre&&!window.confirm('尚未做推理前测。开始专项练习后将跳过前测，即使取消本轮也无法补做。确定直接练习？'))return
    void send('drill',{plan:o.track,value:o.token})
  }
  return <>
    <p>自由练习每轮 3 题。优先安排新题，答错或使用提示后会优先练习同一技能的其他情境。</p>
    {data.pre&&<p className="pre9">想留下训练前的参考分，请先完成推理前测。直接练习将跳过前测。</p>}
    <div className="cards9">{data.options.map((o,i)=><div key={o.track} id={'track-'+o.track} tabIndex={-1}>
      <small>{i===0?'本轮推荐':'可选方向'} · {o.newCount} 道新题</small>
      <h2>{o.label}</h2>
      <div>{o.skills.join(' · ')}</div><p>{o.reason}</p>
      <button disabled={data.recall?.clockError} onClick={()=>start(o)}>练习{o.track==='ai'?' ':''}{o.label}</button>
    </div>)}</div>
    <div className="stats9">
      <h3>专项记录</h3>
      <p>新题按首次作答统计，使用提示后答对只计入分母。复习题另计，取消本轮保留已提交的答案。</p>
      {data.options.map(({track,label,stats:s,remaining})=><div key={track}>
        <b>{label}{remaining!==undefined&&<small>　剩 {remaining} 道新题</small>}</b><span>新题无提示答对　{s.fresh?s.independent+' / '+s.fresh:'—'}</span>
        <span>用提示 {s.hints} 题　复习 {s.repeats} 题　完成 {s.completed} 轮</span>
      </div>)}
    </div>
  </>
}

function Summary({d}:{d:Round}){
  const next=d.answers.find(a=>!a.correct||a.hinted)??d.answers.at(-1)!
  const fresh=d.answers.filter(a=>a.fresh).length
  const last=d.answers.at(-1)!
  return <div className="feedback9" role="status">
    <small>最近完成 · {d.label}</small>
    <h3>{d.review?'到期复习无提示答对 '+recallScore(d):fresh?'新题无提示答对 '+d.answers.filter(isIndependent).length+' / '+fresh:'本轮全部为复习题'}</h3>
    <p>最后一题 · {result(last)}　{!last.correct&&'参考答案为「'+last.expected+'」。'}{last.why}</p>
    <b>下一次实操 · {next.skill}</b><p>{next.action}</p>
  </div>
}

export function Drills({workspace,data,tasks,send}:{workspace:boolean,data:DrillData,tasks:Task[],send:Send}){
  if('unavailable' in data)return <p role="alert">专项记录校验未通过。已暂停出题和统计，原记录保留。</p>
  if(data.locked)return <p>独立测评尚未结束，暂时隐藏专项题目和解析。{workspace&&<a href="#practice">返回推理训练</a>}</p>
  const active=tasks.find(t=>t.id===data.active)
  const past=tasks.filter(t=>t.drill&&t!==active)
  const previous=past[0]
  const body=<section className="drills9" aria-label="专项练习题库">
    {!active&&data.recall&&<Recall calendar={data.recall} send={send}/>}
    {active?<Exercise task={active} send={send}/>:<>
      {previous?.state==='done'&&<Summary d={previous.drill!}/>}
      <ApplySkill tasks={tasks} send={send}/>
      <Menu data={data} send={send}/>
    </>}
    {!!past.length&&<details className="history9" open={!active}><summary>作答与解析 · {past.length} 轮</summary>
      {past.map(t=><Evidence task={t} key={t.id}/>)}</details>}
    <p>共 {(data.capacity??10)*data.options.length} 道本机情境题，仅用于练习。结果不改变联合画像、推理测评分或真实任务统计，也不共享给 Codex。</p>
  </section>
  return workspace?body:<details open={!!active}><summary>专项练习 · 逻辑推理、AI 使用效率与独立验证</summary>{body}</details>
}
