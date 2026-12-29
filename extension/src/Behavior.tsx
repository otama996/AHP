import {useState} from 'react'
import './behavior.css'

type Case={chat:number|string,item:number|string,quote:string,context:string,action:string,facts:string[],revision:number,start:number,end:number}
type Scale={name:string,anchors:string[],bins:number[][],total:number,cumulative:number[],repeated:(number|null)[]}
type Pattern={action:string,chats:number,contexts:string[],lost:number,refs:number[],repeatable:boolean}
export type BehaviorData={version:string,cases:Case[],scales:Scale[],cross:Pattern[],unique:number,ambiguous:number,chats:number,
  checks:{minimum:number,candidates:number,fragile:number}[]}

const tips=[
  '把一个规则说完整。先写触发条件和预期结果，再说明例外，或给出一个能验证规则的测试。',
  '记录自己尝试过的具体操作、实际结果和复测方法。委托助手执行的步骤只作为方案线索。',
  '写出主张和依据，再解释两者怎样联系。最后补上一条会改变结论的条件。'
]

function EvidenceList({refs,cases}:{refs:number[],cases:Case[]}){
  return <div className="anchorQuotes">{refs.map(i=>{
    const e=cases[i]
    return <blockquote key={i}>
      <small>{e.context} · 会话 {e.chat} · 消息 {e.item} · 版本 {e.revision} · 字符 [{e.start}, {e.end})</small>
      {e.quote}<small>{e.action}{e.facts.length?'　/　'+e.facts.join(' · '):''}</small>
    </blockquote>
  })}</div>
}

function Distribution({scale,cases,axis}:{scale:Scale,cases:Case[],axis:number}){
  const [selected,set]=useState(()=>scale.bins.reduce((n,r,i)=>r.length?i:n,-1))
  const repeat=scale.repeated[1]
  const independentlyChecked=scale.bins[2].length>0
  return <section className="distribution">
    <div>
      <h3>{scale.name}</h3>
      <p className="repeat">{repeat?'至少 '+scale.cumulative[repeat-1]+' 个会话达到第 '+repeat+' 档或以上，符合三会话门槛。':'没有任何档位达到三个会话，暂不作重复性判断。'}</p>
      <p>每个会话取单条引文能支持的最高一档。点击有记录的档位查看原句。</p>
      {scale.anchors.map((a,i)=>{
        const count=scale.bins[i].length
        return <button className="anchorBar" key={a} aria-pressed={selected===i} disabled={!count} onClick={()=>set(i)}>
          <span>{i+1}　{a}</span><b>{count?count+' 个会话':'暂无'}</b>
          <i><u style={{width:100*count/(scale.total||1)+'%'}}/></i>
        </button>
      })}
      <details className="thresholds"><summary>门槛变化会影响结论吗？</summary>
        {scale.repeated.map((v,i)=><p key={i}>至少 {i+2} 个会话 · {v?'最高重复到第 '+v+' 档':'证据不足'}</p>)}
        <p>判断重复性时，高档同时满足前面的要求。不同任务的样本量不同，不能据此给能力排名。</p>
      </details>
      <div className="coach">
        {axis===1&&!independentlyChecked&&<b>缺少本人独立完成并验证的完整记录</b>}
        <p>{tips[axis]}</p>
      </div>
    </div>
    <div className="anchorRefs" aria-live="polite">
      {selected>=0?<><b>{scale.anchors[selected]}</b><EvidenceList cases={cases} refs={scale.bins[selected]}/></>:
        <p>没有达到首档要求的引文。不能据此判断能力高低。</p>}
    </div>
  </section>
}

function Cross({data}:{data:BehaviorData}){
  const [selected,set]=useState(0)
  const current=data.cross[selected]
  const [cutoff,choose]=useState(1)
  const check=data.checks[cutoff]
  return <>
    <p>同一动作在不同任务场景中反复出现，才有跨场景线索。至少涉及三个会话，且去掉任一会话后仍覆盖两个场景，才标记为「可重复」。</p>
    {current?<section className="distribution">
      <div>{data.cross.map((p,i)=><button className="anchorBar" key={p.action} aria-pressed={i===selected} onClick={()=>set(i)}>
        <span>{p.action}　{p.chats} 个会话</span><b>{p.repeatable?'可重复':'待复核'}</b>
        <small>{p.contexts.join(' · ')}</small>
      </button>)}</div>
      <div className="anchorRefs" key={selected}>
        <b>{current.action} · {current.contexts.length} 个场景</b>
        <p>逐一移除 {current.chats} 个会话，{current.lost} 次不再满足跨场景条件。</p>
        <EvidenceList cases={data.cases} refs={current.refs}/>
      </div>
    </section>:<p>未找到覆盖不同会话和不同场景的同类动作。</p>}
    <details className="calibration"><summary>比较不同会话门槛</summary>
      <div className="tags">{data.checks.map((x,i)=><button key={x.minimum} aria-pressed={cutoff===i} onClick={()=>choose(i)}>至少 {x.minimum} 个会话</button>)}</div>
      <p aria-live="polite">达到该门槛且跨场景的动作共 {check.candidates} 类，其中 {check.fragile} 类会因移除单个会话而失去跨场景证据。</p>
      <p>此处只比较样本稳定性，不改变已保存的报告。多种任务可能来自同一项目，重复出现无法证明稳定人格。</p>
    </details>
  </>
}

export function Behavior({data}:{data?:BehaviorData}){
  const [axis,choose]=useState(0)
  if(!data?.cases.length)return null
  const stable=data.cross.filter(x=>x.repeatable)
  return <article className="anchors">
    <div className="split"><h2>行为证据复核</h2><span>{data.chats} 个会话 · {data.cases.length}/{data.unique} 段去重引文</span></div>
    <p>{stable.length?'跨场景重复出现的行为包括'+stable.map(x=>x.action).join('、')+'。':'当前跨场景证据较少。'}仅按已有引文判断，不另外计算能力总分。</p>
    <div className="anchorTabs">{[...data.scales.map(s=>s.name),'跨场景一致性'].map((n,i)=>
      <button key={n} onClick={()=>choose(i)} aria-pressed={i===axis}>{n}</button>)}</div>
    {axis===3?<Cross data={data}/>:<Distribution key={axis} axis={axis} cases={data.cases} scale={data.scales[axis]}/>}
    <details className="anchorMethod"><summary>如何理解这些结果？</summary>
      <p>前三项分别看规则的结构、本人参与的步骤和论证要素。每一档须同时满足之前各档。不同引文不能拼成完整过程，未观察到的档位不计零分。数字是会话数，同一会话可在不同项目下出现。</p>
      <p>跨场景按动作汇总。所有标签都依赖语义判断，可能受摘录长度、转述或任务选择影响。重复文字跨会话、同一引文标注冲突的记录已排除，共 {data.ambiguous} 段。量表 {data.version} 仍处于试用期。</p>
      <details><summary>查看全部已标注引文</summary><EvidenceList cases={data.cases} refs={data.cases.map((_,i)=>i)}/></details>
    </details>
  </article>
}

