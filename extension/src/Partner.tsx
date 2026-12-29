import {useEffect} from 'react'
import './partner.css'

type Guide = {title:string,style:string,opening:string,action:string,criterion:string}
type Active = Guide & {task:string,state:string}
type Offer = Guide & {token:string,why:string,styleReason:string}
type Review = {title:string,style:string,response:string,at:string,task:string,editable:boolean}
export type PartnerData = {enabled:false,rev:number}|{
  enabled:true,rev:number,locked:boolean,style:string,sharedUntil:string|null,expiresIn:number,history:Review[],
  excluded:string[],active?:Active,offer?:Offer|null
}
type Send=(action:string,fields?:Record<string,string|number>)=>Promise<boolean>
const outcomes:Record<string,string>={helpful:'有帮助',unhelpful:'不合适',skip:'未评价'}
const status:Record<string,string>={active:'进行中',paused:'已暂停',interrupted:'已中断',review:'待验收',done:'已完成',cancelled:'已取消'}
const date=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false})

function Card({guide:g}:{guide:Guide}){
  return <div className="cardP">
    <div className="lessonHead"><h3>{g.title}</h3><span>{g.style}</span></div>
    <div className="openingP">{g.opening}</div>
    {g.action!==g.opening&&<p>{g.action}</p>}
    <p><b>完成条件</b>　{g.criterion}</p>
  </div>
}

export function Partner({data:d,share,send,workspace}:{data:PartnerData,share:number,send:Send,workspace?:boolean}){
  useEffect(()=>{
    if(!d.enabled||!d.expiresIn)return
    const timer=window.setTimeout(()=>void send('view'),d.expiresIn*1000+200)
    return ()=>window.clearTimeout(timer)
  },[d])
  const act=(op:string,value='',plan='')=>send('partner_'+op,{rev:d.rev,value,plan})
  const clear=()=>{if(window.confirm('清除伙伴偏好、排除项、反馈和授权？已加入的普通任务、专注记录及评分会保留。'))
    void act('clear','erase-partner')}
  if(!d.enabled)return <details className="partnerOpt" open={workspace}>
    <summary>个性化智能伙伴 · 未启用</summary>
    <p>启用后，本机将结合联合画像的建议、推理测评、返工和已启用的专注记录，每次推荐一个小任务。伙伴会记住你的选择和反馈。默认不与 Codex 共享。</p>
    <button onClick={()=>act('enable')}>启用本机伙伴</button>
    {d.rev>0&&<button className="muted" onClick={clear}>清除伙伴记忆</button>}
  </details>
  const a=d.active,o=d.offer
  const finished=a&&(a.state==='done'||a.state==='cancelled')
  return <section className="partner6" aria-label="个性化智能伙伴">
    <div className="lessonHead"><h3>个性化智能伙伴</h3><small>本机建议　/　{d.locked?'测评中':a?status[a.state]:'待选择'}</small></div>
    {d.locked?<p>独立测评期间不提供指导。完成或退出测评后再来查看。</p>:a?<div>
      <Card guide={a}/>
      {finished?<div className="responseP">
        {a.state==='done'&&<>
          <h4>这种指导方式对你有帮助吗？</h4>
          <p>反馈用于调整后续建议，不计入评分。</p>
          <button onClick={()=>act('feedback','helpful',a.task)}>对我有帮助</button>
          <button className="muted" onClick={()=>act('feedback','unhelpful',a.task)}>不太适合我</button>
        </>}
        <button className="muted" onClick={()=>act('feedback','skip',a.task)}>{a.state==='cancelled'?'返回伙伴建议':'跳过评价'}</button>
      </div>:<>
        <p>任务 {a.task.slice(0,8)} · 在{workspace?<a href="#tasks">任务清单</a>:'下方任务卡'}继续、提交或取消。完成后可反馈这次指导是否有用。</p>
        {a.state==='active'&&<details className="shareP">
          <summary>在 Codex 中个性化追问 · {d.sharedUntil?'已授权':'未共享'}</summary>
          <p>仅共享上方这张卡片的标题、指导方式、开场语、行动和完成条件，可能进入云端对话。不会附带推荐依据、评分、反馈或任务文本。撤权只影响后续读取。</p>
          {!share?<p>需先在{workspace?<a href="#settings">授权与数据</a>:'下方「Codex 连接与教练偏好」'}允许读取摘要，之后再单独授权这张卡片。</p>:
            d.sharedUntil?<><p>有效至 {date(d.sharedUntil)}。在本项目新会话中发送</p>
              <code>$ahp-coach 请按已共享的伙伴练习指导我，一次只问一个问题。</code>
              <button className="muted" onClick={()=>act('revoke')}>撤销本次共享</button></>:
            <button onClick={()=>act('share','',a.task)}>允许读取这张卡片 24 小时</button>}
        </details>}
      </>}
    </div>:o?<div>
      <Card guide={o}/>
      <div className="basisP"><b>为什么推荐</b><p>{o.why} {o.styleReason}</p></div>
      <button onClick={()=>act('adopt','',o.token)}>加入我的任务</button>
      <button className="muted" onClick={()=>act('exclude','',o.token)}>不再推荐这项</button>
    </div>:<p>当前可用建议已排除。可在下方恢复，或等待新的训练记录。</p>}
    <details className="memoryP">
      <summary>偏好与伙伴记忆 · 最近 {d.history.length} 次复盘</summary>
      <label>下次指导方式<select value={d.style} onChange={e=>act('style',e.target.value)}>
        <option value="auto">自动调整</option><option value="brief">直接给步骤</option>
        <option value="ask">先问一个问题</option><option value="example">先举例子</option>
      </select></label>
      <p>手动选择优先。自动模式会参考教练偏好和最近五次复盘。已加入的任务保留原来的指导方式。</p>
      {d.excluded.length>0&&<div>已排除　{d.excluded.join('、')} <button className="muted" onClick={()=>act('restore')}>恢复已排除建议</button></div>}
      {d.history.map(r=><div className="entry6" key={r.task}>
        <b>{r.title} · {outcomes[r.response]}</b><p>{r.style}　{date(r.at)}</p>
        {r.editable&&<label>修正这次评价<select value={r.response} onChange={e=>act('correct',e.target.value,r.task)}>
          <option value="helpful">有帮助</option><option value="unhelpful">不合适</option>
          <option value="skip">不计入指导方式偏好</option>
        </select></label>}
      </div>)}
      <p>停用会撤销共享，保留本机记忆。清除会删除伙伴记录，保留已创建的普通任务。</p>
      <button className="muted" onClick={()=>act('disable')}>停用伙伴</button>
      <button className="muted" onClick={clear}>清除伙伴记忆</button>
    </details>
  </section>
}
