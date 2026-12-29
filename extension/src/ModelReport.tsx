import {useEffect,useRef,useState} from 'react'
import {signed} from './Reports'
import {tr,term,locale} from './locale'

type Metric = number|null
type Summary = {turns:number,timed:number,seconds:Metric,checked:number,errors:number,errorRate:Metric,
  solved:number,first:number,firstRate:Metric,pending:number,partial:number,unclear:number}
type Row = Summary & {model:string,effort:string}
type Result = {status:'ok',rows:Row[],start:string|null,end:string|null,threads:number,scanned:string,
  total:Summary,skipped:number,stale:number} | {status:'empty'|'disabled'}
type Column = {
  key:'model'|'effort'|'turns'|'errorRate'|'firstRate'|'seconds'
  label:string, note?:string, startDescending?:boolean
}
const columns:Column[]=[
  {key:'model',label:tr('模型','Model')},
  {key:'effort',label:tr('推理档位','Effort')},
  {key:'turns',label:tr('完成轮数','Turns'),startDescending:true},
  {key:'errorRate',label:tr('出错率','Error rate'),note:tr('出错 / 可判','Errors / assessed')},
  {key:'firstRate',label:tr('一次解决率','First-pass rate'),note:tr('解决 / 首轮','Solved / first turns'),startDescending:true},
  {key:'seconds',label:tr('平均耗时','Average time'),note:tr('含工具与等待','Tools and waiting included')}
]
const sorts=columns.flatMap(({key,label,startDescending=false})=>
  [startDescending,!startDescending].map(descending=>({
    key,descending,value:descending===startDescending?key:key+'-reverse',
    label:label+(descending?tr(' ↓ 降序',' ↓ Descending'):tr(' ↑ 升序',' ↑ Ascending'))
  })))
const efforts=['none','minimal','low','medium','high','xhigh','ultra']
const modelNames=new Intl.Collator(locale,{numeric:true})
function sortValue(row:Row,key:Column['key']){
  if(key==='model')return row.model==='未知'?null:row.model
  if(key==='effort'){
    const rank=efforts.indexOf(row.effort)
    return rank<0?null:rank
  }
  return row[key]
}

function rate(value:Metric){
  return value===null?'—':value+'%'
}
function time(value:Metric){
  return value===null?'—':value+tr(" 秒"," s")
}
function Ratio({value,n,total}:{value:Metric,n:number,total:number}){
  return <td><strong>{rate(value)}</strong><small>{total?n+' / '+total:tr("无样本","No samples")}</small></td>
}

export function Comparison({data}:{data:Extract<Result,{status:'ok'}>}){
  const [model,select]=useState('')
  const [sort,setSort]=useState<typeof sorts[number]>()
  const [enough,limit]=useState(false)
  const models=Array.from(new Set(data.rows.map(r=>r.model)))
  const rows=data.rows.filter(r=>(!model||r.model===model)&&(!enough||(r.checked>=10&&r.first>=10)))
  if(sort){
    rows.sort((a,b)=>{
      const x=sortValue(a,sort.key),y=sortValue(b,sort.key)
      if(x===null||y===null)return Number(x===null)-Number(y===null)
      const diff=typeof x==='number'&&typeof y==='number'?x-y:modelNames.compare(String(x),String(y))
      return sort.descending?-diff:diff
    })
  }
  const t=data.total
  const longest=Math.max(1,...rows.map(r=>r.seconds??0))
  return <>
    <div className="lessonHead"><h2>{tr("Codex 历史概览","Codex history")}</h2><small>{data.start??'—'} {tr("至","to")} {data.end??'—'} · {data.threads} {tr("个会话","chats")}</small></div>
    <section className="scoreBanner" aria-label={tr("总体表现","Overall performance")}>
      <div><small>{tr("已完成轮数","Completed turns")}</small><strong>{t.turns}</strong><small>{tr("跳过","Skipped")} {data.skipped} {tr("轮","turns")}</small></div>
      <div><small>{tr("估计出错率","Estimated error rate")}</small><strong>{rate(t.errorRate)}</strong><small>{tr("出错","Errors")} {t.errors} {tr("/ 可判","/ assessed")} {t.checked}</small></div>
      <div><small>{tr("估计一次解决率","Estimated first-pass rate")}</small><strong>{rate(t.firstRate)}</strong><small>{tr("解决","Solved")} {t.solved} {tr("/ 首轮","/ first turns")} {t.first}</small></div>
      <div><small>{tr("平均耗时","Average time")}</small><strong>{time(t.seconds)}</strong><small>{tr("计时","Timed")} {t.timed} {tr("轮","turns")}</small></div>
    </section>
    <p className="modelNote">{tr("依据对话片段估计，包含助手自述的测试结果，未经逐项验收。任务难度和样本量会影响比较。0% 表示可判样本中未发现错误。","Estimates use excerpts, including assistant-reported tests. They are not individually verified. Task difficulty and sample size affect comparisons. A 0% error rate means no errors were found in assessed replies.")}</p>
    <article className="modelPanel">
      <div className="lessonHead">
        <h2>{tr("模型与推理档位","Models and reasoning levels")}</h2>
        <div className="modelFilters">
          <select aria-label={tr("筛选模型","Filter by model")} value={model} onChange={e=>select(e.target.value)}>
            <option value="">{tr("全部模型","All models")}</option>{models.map(m=><option key={m}>{m}</option>)}
          </select>
          <select aria-label={tr("排序方式","Sort by")} value={sort?.value??'default'}
            onChange={e=>setSort(sorts.find(s=>s.value===e.target.value))}>
            <option value="default">{tr("按模型与档位","Model and level")}</option>
            {sorts.map(s=><option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <label><input type="checkbox" checked={enough} onChange={e=>limit(e.target.checked)}/> {tr("两项分母均 ≥ 10","Both sample sizes ≥ 10")}</label>
        </div>
      </div>
      <div className="modelScroll" tabIndex={0} role="region" aria-label={tr("模型表现对照表","Performance comparison")}>
        <table><thead><tr>{columns.map(c=>{
          const direction=sort?.key===c.key?(sort.descending?'descending':'ascending'):undefined
          const next=sorts.find(s=>s.key===c.key&&s!==sort)
          return <th key={c.key} scope="col" aria-sort={direction}>
            <button className="modelSort" type="button" onClick={()=>setSort(next)}
              title={next?.descending?tr('点击降序排列','Sort descending'):tr('点击升序排列','Sort ascending')}>
              {c.label}
              <svg aria-hidden="true" width="10" height="14" viewBox="0 0 10 14" fill="currentColor">
                <path d="M5 1 10 6H0Z"/><path d="M0 8H10L5 13Z"/>
              </svg>
            </button>
            {c.note&&<small>{c.note}</small>}
          </th>
        })}
        </tr></thead>
          <tbody>{rows.map(r=><tr key={r.model+'-'+r.effort}>
            <th scope="row">{term(r.model)}</th><td><span>{term(r.effort)}</span></td><td>{r.turns}</td>
            <Ratio value={r.errorRate} n={r.errors} total={r.checked}/>
            <Ratio value={r.firstRate} n={r.solved} total={r.first}/>
            <td><div className="elapsed"><i style={{width:100*(r.seconds??0)/longest+'%'}}/></div>
              <strong>{time(r.seconds)}</strong>{r.timed!==r.turns&&<small>{tr("计时","Timed")} {r.timed} {tr("轮","turns")}</small>}</td>
          </tr>)}</tbody>
        </table>
      </div>
      {!rows.length&&<p role="status">{tr("当前没有符合条件的记录。","No matching records.")}</p>}
      <p>{tr("显示","Showing")} {rows.length} / {data.rows.length} {tr("组。上方概览始终显示全部数据。","groups. The summary covers all groups.")}</p>
      <details><summary>{tr("统计口径与证据覆盖","Method and coverage")}</summary>
        <p>{tr("逐轮读取模型与档位。计入有用户输入、已完成且有最终回复的轮次。未完成或缺最终回复的轮次跳过，缺少耗时的轮次只排除计时。","Each completed turn needs user input and a final answer. Turns without durations only count toward non-time metrics.")}</p>
        <p>{tr("出错率按可判断的回答计算，包含修复轮。一次解决率只看能判断结果的新需求首轮，部分完成或受阻计未解决。没有追问不能证明解决。","Error rates include follow-up fixes. First-pass rates count assessable new requests only. Partial or blocked answers count as unresolved. Silence does not prove success.")}</p>
        <p>{tr("待复核","Pending")} {t.pending} {tr("轮，证据不足"," · Inconclusive")} {t.unclear} {tr("轮。另有"," · Partial")} {t.partial} {tr("轮部分完成或受阻，仅进入一次解决率的分母。两项比例的样本有重叠。"," turns count toward first-pass totals only. Samples overlap.")}</p>
      </details>
    </article>
    <p className="modelNote">{tr("扫描于","Scanned")} {new Date(data.scanned).toLocaleString(locale,{hour12:false})}{tr("。",".")}
      {data.stale>0&&<>{tr("另有","Changed or unmatched chats:")} {data.stale} {tr("个同步会话新增、变更或未匹配，请更新统计。"," · Update your statistics.")}</>}</p>
  </>
}

export function ModelReport(){
  const [data,save]=useState<Result>()
  const [error,warn]=useState(false)
  const ticket=useRef(0)
  async function read(){
    const id=++ticket.current
    warn(false)
    try{
      const next=await signed<Result>('models',JSON.stringify({action:'view'}))
      if(id===ticket.current)save(next)
    }catch{if(id===ticket.current){save(undefined);warn(true)}}
  }
  useEffect(()=>{
    const bus=new BroadcastChannel('ahp-local-coach')
    const reload=()=>{if(!document.hidden)void read()}
    bus.onmessage=reload
    document.addEventListener('visibilitychange',reload)
    void read()
    return ()=>{ticket.current++;bus.close();document.removeEventListener('visibilitychange',reload)}
  },[])
  return <div className="modelReport">
    <a className="rankLink" href="#model-board">{tr('查看模型排行榜','View model rankings')}</a>
    {error?<p role="alert">{tr("读取失败，请检查本机服务后重试。","Check the local service and retry.")}</p>:
      !data?<p role="status">{tr("正在读取模型统计…","Loading model statistics…")}</p>:data.status==='ok'?<Comparison key={data.scanned} data={data}/>:
      <p>{data.status==='disabled'?tr("请先启用本机报告并解除暂停。","Enable local reports and resume access first. "):tr("还没有可见的模型统计。","No visible model statistics yet. ")}<a href="#settings">{tr("授权与数据","Settings")}</a></p>}
    <section className="sourceInfo"><h2>{tr("更新模型表现","Update model performance")}</h2>
      <p>{tr("同步对话后，在 AHP 项目中告诉 Codex「更新模型表现，复核新增对话」。复核会将筛选后的提问、回答和后续反馈片段带入当前 Codex 会话。日常查看只读取已保存的统计。","After syncing, ask Codex in the AHP project to update model performance and review new conversations. Selected questions, replies and follow-up excerpts enter that chat. Opening this page only reads saved statistics.")}</p>
      <button onClick={read}>{tr("重新读取统计","Refresh statistics")}</button>
      {data?.status==='ok'&&<button className="muted" onClick={()=>window.print()}>{tr("打印报告","Print report")}</button>}
    </section>
  </div>
}
