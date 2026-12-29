import type {Send} from './Coach'
import './experiments.css'

type Plan={title:string,method:string,page:string,action:string,metric:string,rule:string,week:string|null}
export type Proposal=Plan&{token:string,section:string|null,preview:string}
type Ref={at:string,detail:string,task:string|null,rev:number|null}
type Sample={value:number|null,unit:string,count:string,enough:boolean,refs:Ref[],
  quality?:{once:number|null,checked:number|null,turns:number|null}}
type Result={before:Sample,after:Sample,delta:number|null,status:string,extra:string|null}
const options={yes:'已采用',no:'未采用',skip:'跳过'}
type Mark=keyof typeof options
type Trial={number:number,start:string,end:string,next?:string,active:boolean,cancelled:boolean,day:number,
  slots:(Mark|null)[],used:number,notice?:string,spec?:Plan,result?:Result}
export type Trials={rev:number,tag:string,entries:Trial[],clockError:boolean,unavailable?:boolean}
type Select=(id?:string)=>void
const stamp=(iso:string)=>new Date(iso).toLocaleString('zh-CN',{hour12:false,minute:'2-digit',hour:'2-digit',
  year:'numeric',month:'2-digit',day:'2-digit'})
const amount=(n:number|null,unit:string)=>n===null?'—':n+unit

export function ProposalPicker({options:list,period,selected,pick,send,rev}:{
  options:Proposal[],period:string,selected:string,pick:(key:string)=>void,send:Send,rev:number}){
  const p=list.find(item=>item.token===selected)??list[0]
  const start=async()=>{
    if(await send('trial_start',{plan:period,value:p.token,rev}))location.hash='experiment'
  }
  return <>
    <label>要尝试的方法<select value={p.token} onChange={e=>pick(e.target.value)}>
      {list.map(o=><option key={o.token} value={o.token}>{o.week?'周报建议':'自行选择'} · {o.title}</option>)}
    </select></label>
    <p>{p.action}</p>
    <b>观察指标　{p.metric}</b><p>{p.rule}</p>
    <p role="status">{p.preview}</p>
    <p>从现在起试行七天。与开始前七天比较，至少记录三天采用才显示差值。一次只试一种方法。</p>
    <p>仅在本机保存方案、时间和选择。随时可以停止或清除。不会开启通知、共享给 Codex 或调整评分。</p>
    <button onClick={start}>开始七天实验</button>
  </>
}

function Measure({label,data:s}:{label:string,data:Sample}){
  return <div>
    <small>{label}</small>
    <strong>{amount(s.value,s.unit)}</strong>
    <span>{s.count}{!s.enough&&' · 记录不足'}</span>
    {s.quality&&<p>首次通过 {amount(s.quality.once,'%')} · 独立核验 {amount(s.quality.checked,'%')}
      <br/>AI 对话中位数 {amount(s.quality.turns,' 轮')}</p>}
    {s.refs.length>0&&<details><summary>核对 {s.refs.length} 条记录</summary>
      {s.refs.map((r,i)=><div key={i}><small>{stamp(r.at)} {r.task&&' · '+r.task+' / '+r.rev}</small>
        <div>{r.detail}</div></div>)}
    </details>}
  </div>
}

function Outcome({data:r,plan:p}:{data:Result,plan:Plan}){
  return <section className="result13">
    <h2>{p.metric}</h2>
    <p>{p.rule}</p>
    <div className="periods13">
      <Measure label="开始前七天" data={r.before}/>
      <Measure label="实验期间" data={r.after}/>
    </div>
    <div className="outlook13" role="status">
      {r.delta!==null&&<strong>变化　{r.delta>0?'+':''}{r.delta}{r.after.unit==='%'?' 个百分点':r.after.unit}</strong>}
      <b>{r.status}</b>
      {r.extra&&<p>{r.extra}</p>}
    </div>
    <p>按当前可见的记录重新计算，补录和删除会影响结果。任务难度、题目差异和自报习惯也会影响变化，无法据此确定因果。</p>
  </section>
}

function Run({entry:t,send,rev,select}:{entry:Trial,send:Send,rev:number,select:Select}){
  const p=t.spec
  const stop=()=>{
    if(window.confirm('提前停止本次实验？将保留计划与选择，不再比较结果。'))void send('trial_stop',{rev})
  }
  return <div className="run13">
    <section className="hero13">
      <small>{t.active?'第 '+(t.day+1)+' 天　/　共 7 天':t.cancelled?'已提前停止':'七天观察已结束'}
        {p?.week?'　·　来自 '+p.week+' 起的周报':''}</small>
      <h2>{p?.title??'成长实验'}</h2>
      <p>{t.notice??p?.action}</p>
      <small>{stamp(t.start)} 开始{!t.cancelled&&'　至　'+stamp(t.end)}</small>
      {p&&<><div className="slots13">{t.slots.map((s,i)=>
        <div key={i} aria-current={t.active&&i===t.day?'step':undefined} className={s??''}>
          <span>第 {i+1} 天</span><b>{s?options[s]:i>t.day?'—':'未记录'}</b>
        </div>)}</div>
        <div className="foot13"><span>已采用 {t.used} 天　·　至少采用 3 天才比较</span>
          {t.active&&<a href={'#'+p.page} onClick={()=>select(p.page==='drills'?'track-'+p.method:undefined)}>
            {{focus:'前往计时',drills:'前往专项',tasks:'查看任务',impact:'前往复盘',routine:'查看计划'}[p.page]} →</a>}</div></>}
    </section>
    {t.active&&p&&<section className="mark13">
      <h2>这一天采用了这个方法吗？</h2>
      <p>每 24 小时一格，当前可修改至 {stamp(t.next!)}。漏记或跳过不会扣分。</p>
      {(Object.keys(options) as Mark[]).map(k=><button key={k} aria-pressed={t.slots[t.day]===k}
        className={t.slots[t.day]===k?'':'muted'} disabled={t.slots[t.day]===k}
        onClick={()=>send('trial_mark',{rev,plan:String(t.day),value:k})}>{options[k]}</button>)}
    </section>}
    {t.result&&p&&<Outcome data={t.result} plan={p}/>}
    {t.active&&<div><button className="muted" onClick={stop}>提前停止实验</button></div>}
  </div>
}

export function Experiments({data,send,select}:{data?:Trials,send:Send,select:Select}){
  const [current,...past]=data?.entries??[]
  const run=(t:Trial)=><Run key={t.number} entry={t} rev={data!.rev} send={send} select={select}/>
  const clear=()=>{
    if(window.confirm('删除本项目全部实验方案与每日选择？训练、计时和任务记录会保留。'))
      void send('trial_clear',{rev:data!.rev,value:'erase-trials'})
  }
  return <div className="experiments13">
    {current&&run(current)}
    {data?.unavailable&&<p role="alert">实验记录未通过校验，暂停比较。原任务仍可使用，请在数据管理中核对。</p>}
    {!current?.active&&!data?.clockError&&!data?.unavailable&&<section className="welcome13">
      <h2>{current?'再试一种方法':'一次只改变一个做法'}</h2>
      <p>从周报选择一种工作方法，观察实际任务的验收与返工情况。连续七天记录是否采用，再和之前七天的同类记录比较。</p>
      <a href="#weekly">去周报选择实验 →</a>
    </section>}
    {past.length>0&&<section><h2>过往实验</h2>{past.map(t=><details key={t.number}>
      <summary>{stamp(t.start)}　{t.spec?.title??'成长实验'} · {t.cancelled?'提前停止':'已结束'}</summary>
      {run(t)}
    </details>)}</section>}
    <details className="privacy13"><summary>统计口径与数据管理</summary>
      <p>实验按起点划分七个连续 24 小时。专项、任务和计时段只比较在对应时段内开始并完成的记录。节奏按完成时间、回访按到期时间归组。</p>
      <p>本机保存方案、记录时间与每日选择。实验不更改评分。停用教练或对应的计时、效果评估会停止相关实验，清除对应模块时也会移除依赖它的实验。</p>
      {data&&<button className="muted" onClick={clear}>清除全部实验</button>}
    </details>
  </div>
}
