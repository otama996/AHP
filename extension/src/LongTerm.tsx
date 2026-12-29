import {useState} from 'react'
import type {Send} from './Coach'
import './longTerm.css'

type WindowData={start:string,end:string,total:number,hits:number,days:number,enough:boolean}
type Evidence={ref:string,task:string|null,ignored:boolean,detail:string,date:string,period:number,hit:boolean}
type Card={key:string,title:string,meaning:string,windows:WindowData[],delta:number|null,tip:string|null,
  refs:Evidence[],groups:{id:string,total:number,hits:number}[]}
export type Memory={tag:string,enabled:number,activity:number,paused?:boolean,cards:Card[]}
type Act=(op:string,task?:string,value?:string)=>Promise<boolean>
type Select=(id?:string)=>void

function Observation({card:c,act,select}:{card:Card,act:Act,select:Select}){
  const [index,pick]=useState(5)
  const [limit,more]=useState(12)
  const w=c.windows[index]
  const refs=c.refs.filter(r=>r.period===5-index)
  const ignored=refs.filter(r=>r.ignored).length
  const trend=c.delta===null?'暂不判断变化':c.delta===0?'与上一段持平':
    '比上一段'+(c.delta>0?'上升 ':'下降 ')+Math.abs(c.delta)+' 个百分点'
  return <article data-topic={c.key}>
    <div className="heading16"><h3>{c.title}</h3><small>{index===5?'近 28 天':'历史区间'}</small></div>
    <div>{c.meaning}</div>
    <div className="value16"><strong>{w.total?w.hits+' / '+w.total:'—'}</strong>
      <span>{w.total?Math.round(w.hits*100/w.total)+'% · '+w.days+' 天有记录':'暂无记录'}<br/>
        {index===5?trend:w.start+' 至 '+w.end}</span></div>
    <div className="bars16" role="group" aria-label={c.title+'的六个时间段'}>
      {c.windows.map((b,i)=><button key={b.start} aria-pressed={i===index}
        aria-label={b.start+' 至 '+b.end+'，'+(b.total?b.hits+' / '+b.total:'暂无记录')}
        onClick={()=>{pick(i);more(12)}}>
        <span>{b.total?b.hits+'/'+b.total:'—'}</span>
        <i><b style={{height:b.total?(b.hits*100/b.total)+'%':'0%'}}/></i>
        {b.start.slice(5).replace('-','/')}</button>)}
    </div>
    <small>{w.start} 至 {w.end} · 选取上方日期可切换区间</small>
    {index===5&&c.groups.length>0&&<p>本期已归属项目　{c.groups.map(g=><span key={g.id}>#{g.id}　{g.hits}/{g.total}　</span>)}</p>}
    {index===5&&c.tip&&<p className="tip16"><b>下次试试　</b>{c.tip}</p>}
    {refs.length>0&&<details key={index}><summary>核对依据 · {refs.length} 条{ignored?'，已排除 '+ignored+' 条':''}</summary>
      <p>排除仅影响这项观察，可以恢复。原始任务和评分会保留。</p>
      {refs.slice(0,limit).map(r=><div className="row16" key={r.ref}>
        <div>{r.date}　{r.detail}{r.ignored?' · 已排除':''}
          {r.task&&<><br/><a href="#tasks" onClick={()=>select('task-'+r.task)}>任务 {r.task.slice(0,8)} ↗</a></>}</div>
        <button className="muted" onClick={()=>act(r.ignored?'restore':'ignore',c.key,r.ref)}>{r.ignored?'恢复计入':'排除这条'}</button></div>)}
      {refs.length>limit&&<button className="muted" onClick={()=>more(limit+12)}>查看更多依据</button>}
    </details>}
    {!!c.refs.length&&<button className="muted" onClick={()=>{
      if(confirm('忘记「'+c.title+'」所有区间的观察和纠错？只会统计此后的新记录，原始资料保留，对应情境建议记录和反馈会清除。'))void act('forget',c.key,'forget-topic')
    }}>忘记这项观察</button>}
  </article>
}

export function LongTerm({data:d,send,select}:{data:Memory,send:Send,select:Select}){
  const act:Act=(op,task='',value='')=>send('memory_'+op,{plan:d.tag,task,value})
  return <div className="memory16">
    <section>
      <small>本机可见　 /　 {d.enabled?'已开启':'已关闭'}</small>
      <h2>从实际工作中看变化</h2>
      <p>按 28 天一段回看近 168 天的实际任务和已授权的专注计时。开启后，转入的 Codex 任务会保留项目编号。旧伴随任务缺少归属，跳过统计。</p>
      <p>不读取对话正文，不改变综合评分，仅在单独授权情境式教练时向 Codex 提供行动建议。未记录某种行为，也可能只是当时没有记录。</p>
      <p>开启后可在「成长复盘」逐轮核对近 28 天的已验收任务。排除返工依据会同时隐藏整项复盘，其他观察按各自授权和纠错更新。</p>
      <p>同类情况反复出现时，「成长复盘」会给出一项优先建议。可自行开始 14 天观察，关闭长期记忆会清除当前策略。</p>
      {!d.enabled?<button onClick={()=>act('enable')}>开启本机长期记忆</button>:<>
        <p>只有相邻两段各有至少 5 条记录，且各覆盖至少 3 天，才显示变化。返工、计时和切换都不能直接证明能力或专注度。</p>
        {d.paused&&<p>全局接入已暂停，跨项目资料暂不参与统计。</p>}
        <p>情境建议可在「授权与数据」中单独开启。关闭或清除长期记忆会停用情境建议，删除相关提示记录和反馈。</p>
        <button className="muted" onClick={()=>act('disable')}>关闭并保留纠错</button>
      </>}
      {d.tag&&<button className="muted" onClick={()=>{
        if(confirm('清除所有长期记忆的项目关联和纠错并关闭？重新开启后只统计新的记录。原任务、计时和同步副本保留。'))void act('clear','','erase-memory')
      }}>清除长期记忆</button>}
    </section>
    {!!d.enabled&&<>
      <div className="cards16">{d.cards.map(c=><Observation key={c.key} card={c} act={act} select={select}/>)}</div>
      <section><h3>可选来源 · 项目切换</h3>
        <p>仅从已有同步副本读取发言时间和项目编号。统计同一天内相隔不超过 30 分钟的相邻发言，不启动同步。并行工作也会产生切换。</p>
        <button className="muted" onClick={()=>act('activity','',d.activity?'off':'on')}>{d.activity?'停止使用发言时间':'允许使用发言时间和项目编号'}</button>
      </section>
    </>}
  </div>
}

export function MemoryHint({data}:{data:Memory}){
  const c=data.cards.find(c=>c.tip)
  if(!c)return null
  const w=c.windows[5]
  return <div className="tip16"><b>{c.title} · 近 28 天 {w.hits}/{w.total}</b>
    <p>{c.tip}</p><a href="#memory">核对长期记忆 →</a></div>
}
