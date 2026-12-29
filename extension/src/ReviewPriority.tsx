import {useEffect,useMemo,useState} from 'react'
import type {Companion} from './Companion'
import type {Send} from './Coach'

const reasons={
  gap:['同一会话有未匹配的回复结束信号','这份草稿仍在进行中。回复可能属于其他工作，可对照原会话确认是否已有交付。'],
  revision:['修订交付后尚无本轮本人核验记录','对照本轮修订要求，复查改动和一项应保持不变的结果。'],
  untested:['交付前未记本轮自测','可先看交付中有没有可复现的步骤和预期结果。未记录不代表没有做过。'],
  waiting:['自测记录已满 24 小时，尚无交付记录','可对照原会话确认是否已有结果。若工作仍在进行，直接略过即可。']
} as const
export type ReviewEntry={draft:string,reason:keyof typeof reasons,step:number}

// Per open page and revision only. Navigation and read-only refresh must not change the queue.
export function useReviewPriority(data:Companion|undefined,send:Send){
  const [skipped,setSkipped]=useState<string[]>([])
  const entries=useMemo(()=>{
    if(!data?.enabled||data.muted||!data.reviewQueue)return []
    const drafts=new Map(data.drafts.map(x=>[x.id,x]))
    return data.reviewQueue.flatMap(({draft,reason,step})=>{
      const item=drafts.get(draft)
      if(!item?.linked||!item.progress||step!==item.events.length||!Object.hasOwn(reasons,reason))return []
      const control=data.reviewControls?.[draft]
      return [{item,kind:data.kinds[item.kind],round:item.progress.round,step,reason,control,
        token:[data.tag,item.id,item.rev,reason,control?.version].join(':')}]
    })
  },[data])
  useEffect(()=>{
    const keys=new Set(entries.map(e=>e.token))
    setSkipped(old=>old.every(k=>keys.has(k))?old:old.filter(k=>keys.has(k)))
  },[entries])
  const deferred=entries.filter(e=>e.control?.until)
    .sort((a,b)=>a.control!.until!.localeCompare(b.control!.until!))
  const left=entries.filter(e=>!e.control?.until&&!skipped.includes(e.token))
  const current=left[0]
  const decide=(entry:typeof entries[number])=>{
    if(!entry.control)return
    void send(entry.control.until?'companion_restore':'companion_defer',{
      task:entry.item.id,rev:entry.item.rev,plan:entry.control.version,value:entry.reason,
    })
  }
  return {current,remaining:left.length,hidden:entries.length-left.length-deferred.length,deferred,decide,
    skip:()=>setSkipped(old=>[...old,current.token]),restore:()=>setSkipped([])}
}
export type Priority=ReturnType<typeof useReviewPriority>

export function ReviewPriority({queue,select}:{queue:Priority,select:(id:string)=>void}){
  const {current,remaining,hidden,deferred}=queue
  if(!current&&!hidden&&!deferred.length)return null
  return <section className={'priority35'+(!current?' quiet36':'')} aria-label="优先复查" id="priority35" tabIndex={-1}>
    <div className="row15"><strong>优先复查</strong><small>{remaining?'可查看 '+remaining+' 项':hidden&&!deferred.length?'本页已全部略过':'暂无其他优先项'}</small></div>
    {current&&<>
      <small>{current.kind} · {current.item.id.slice(0,6)} · 第 {current.round} 轮 · {new Date(current.item.events[current.step-1].at)
        .toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</small>
      <b>{reasons[current.reason][0]}</b>
      <p>{reasons[current.reason][1]}</p>
      <div className="jump35">
        <a href="#tasks" onClick={()=>select('step-'+current.item.id+'-'+current.step)}>
          查看第 {current.step} 步 · {current.item.events[current.step-1].label} →</a>
        <button className="muted" onClick={queue.skip}>暂时略过</button>
        {current.control&&<button className="muted" onClick={()=>queue.decide(current)}>24 小时后再看</button>}
      </div>
    </>}
    {hidden>0&&<button className="muted" onClick={queue.restore}>恢复已略过的 {hidden} 项</button>}
    {deferred.length>0&&<details className="deferred36">
      <summary>已延后 {deferred.length} 项 · 查看或提前恢复</summary>
      {deferred.map(entry=><div className="row15" key={entry.token}>
        <div>{entry.kind} · {entry.item.id.slice(0,6)} · 第 {entry.round} 轮
          <small>{reasons[entry.reason][0]}</small>
          <small>预计 <time dateTime={entry.control!.until!}>{new Date(entry.control!.until!)
            .toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</time> 恢复</small>
        </div>
        <button className="muted" onClick={()=>queue.decide(entry)}>提前恢复</button>
      </div>)}
    </details>}
    {(current||hidden>0)&&<small>略过仅限本页。{(current?.control||deferred.length>0)&&'延后保存在本机，有新步骤会重新判断。'}均不代表验收。</small>}
  </section>
}
