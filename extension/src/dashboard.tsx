import {ScoreDetails} from './Profile'
import {AIScore,useScores} from './AIScore'
import {Leaderboard} from './Leaderboard'
import {ModelBoard} from './ModelBoard'
import {ModelReport} from './ModelReport'
import {ContextCenter} from './ContextCenter'
import {ReportSettings} from './ReportSettings'
import {desktop,desktopRequest} from './desktop'
import {DesktopUpdate} from './DesktopUpdate'
import {Period} from './Weekly'
import {useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import './dashboard.css'
import {Controls,EvidenceReport,History,loadReports,type Source,type Report} from './Reports'
import './core.css'
import './modelReport.css'
import './scoreHome.css'
import {en,setupAppearance,tr,locale,term} from './locale'
import './theme.css'

setupAppearance()

declare const __API__:string
type Summary={chatgpt:{fixture?:boolean,jointReview?:boolean,codexReview?:boolean,messages:number,threads:number,distribution:number[],dimensions:Record<string,Record<string,string>>},messages:number,threads:number,unknown:number}
type Progress={checked:number,total:number,invalid:number,done:boolean}

async function local(action:'summary'|'check'){
  const response=desktop?await desktopRequest(action):await fetch(__API__+'/local/'+action,{method:'POST',cache:'no-store',credentials:'omit',redirect:'error',
    headers:{'X-AHP':action,'X-AHP-View':'dashboard'},signal:AbortSignal.timeout(20000)})
  if(!response.ok) throw Error()
  return response
}

function Scores(){
  const ai=useScores()
  const [data,setData]=useState<Summary>()
  const [error,setError]=useState(false)
  const [progress,setProgress]=useState<Progress>()
  const [busy,setBusy]=useState(false)
  const [index,choose]=useState(0)
  const [items,setItems]=useState<Report[]>([])
  const [selected,select]=useState(0)
  const [reportError,setReportError]=useState(false)
  const [mode,setMode]=useState<Source>('chatgpt')
  const ticket=useRef(0)
  const report=items[selected]
  async function load(){
    setError(false)
    try{
      const stats:Summary=await (await local('summary')).json()
      if(Object.keys(stats.chatgpt.dimensions).length!==6||!Array.isArray(stats.chatgpt.distribution)) throw Error()
      setData(stats)
      if(!ticket.current)switchSource(stats.chatgpt.jointReview?'joint':'chatgpt')
    }catch{setData(undefined);setError(true)}
  }
  function refresh(source=mode){
    const t=++ticket.current
    void loadReports(source).then(rows=>{
      if(t!==ticket.current)return
      if(rows.some(r=>!r.method))throw Error()
      setItems(rows);select(0);setReportError(false)
    }).catch(()=>{if(t===ticket.current){setItems([]);setReportError(true)}})
  }
  function switchSource(source:Source){
    setMode(source);choose(0);select(0);setItems([]);setReportError(false);refresh(source)
  }
  useEffect(()=>{
    void load()
  },[])
  async function check(){
    setBusy(true);setProgress(undefined)
    try{
      const reader=(await local('check')).body!.pipeThrough(new TextDecoderStream()).getReader()
      let buffer='',finished=false
      while(true){
        const chunk=await reader.read()
        if(chunk.done)break
        buffer+=chunk.value
        const lines=buffer.split('\n')
        buffer=lines.pop()!
        for(const line of lines){
          const event:Progress=JSON.parse(line)
          if(![event.total,event.checked,event.invalid].every(n=>Number.isSafeInteger(n)&&n>=0)
             ||event.checked>event.total||event.invalid>event.checked||finished)throw Error()
          finished=event.done===true && event.checked===event.total
          setProgress(event)
        }
      }
      if(!finished||buffer) throw Error()
      await load()
    }catch{setError(true);setProgress(undefined)}
    finally{setBusy(false)}
  }
  if(!data)return <div className="loading">{error?<><p role="alert">{desktop?tr("无法读取本机报告。请确认 AHP.exe 和随附的 backend 文件夹在同一目录，且该目录可以写入。","Unable to read reports. Keep AHP.exe and the backend folder together in a writable folder."):tr("无法读取评分，请确认本机服务已启动。","Unable to read scores. Start the local service and retry.")}</p><button onClick={()=>{void load();void ai.refresh()}}>{tr("重试","Retry")}</button></>:tr("正在读取评分…","Loading scores…")}</div>
  const {messages,dimensions,codexReview,jointReview}=data.chatgpt
  const names=Object.keys(dimensions),active=names[index]
  const joint=report?.joint,metric=report?.dimensions[active].strength
  const count=joint?.overall.count??names.filter(n=>report?.dimensions[n].strength.index!=null).length
  const score=joint?joint.overall.score:metric?.index
  const saved=<>
    {reportError&&<p role="alert">{tr("评分读取失败，请检查本机服务和报告来源。","Check the local service and report source.")}<button onClick={()=>refresh()}>{tr("重试","Retry")}</button></p>}
    {report&&<section className="scoreBanner" aria-label={tr("评分概览","Score summary")}>
      <div><small>{joint?tr("综合评分","Overall score"):term(active)+tr(' · 证据强度',' · Evidence strength')}</small>
        <strong>{score??tr("证据不足","Insufficient evidence")}{score!=null&&<small> / 100</small>}</strong></div>
      <div><small>{joint?tr("分析置信度","Confidence"):tr("本维度置信度","Dimension confidence")}</small><strong>{term(joint?.confidence.level??metric?.level??'—')}</strong></div>
      <div><small>{tr("可计分维度","Scored dimensions")}</small><strong>{count}<small> / 6</small></strong></div>
      <div><small>{tr("报告版本","Report version")}</small>
        <select aria-label={tr("报告版本","Report version")} value={selected} onChange={e=>select(Number(e.target.value))}>
          {items.map((r,i)=><option key={i} value={i}>{new Date(r.created).toLocaleString(locale,{hour12:false})} · #{items.length-i}</option>)}
        </select>
      </div>
      {joint&&<p>{en?<>Overall score averages the scored dimensions. Confidence reflects coverage. Reviewed {joint.coverage.g} ChatGPT and {joint.coverage.sample} Codex records.</>:<>综合评分取可计分维度的证据强度平均值。置信度反映证据覆盖情况。已复核 ChatGPT {joint.coverage.g} 条、Codex {joint.coverage.sample} 条。</>}</p>}
    </section>}
    <ScoreDetails key={mode+selected} dimensions={dimensions} report={report} index={index} choose={choose}/>
    {report&&<>
      <article className="scoreHistory"><div className="split"><h2>{tr("历史趋势","History")}</h2>
        <button className="muted" onClick={()=>window.print()}>{tr("打印评分","Print score")}</button></div>
        <History name={active} items={items}/>
      </article>
      <EvidenceReport report={report}/>
    </>}
  </>
  const legacy=desktop||ai.state?.current?(report||reportError)&&<details className="sourceInfo"><summary>{tr("旧版已保存评分","Archived scores")}</summary>{saved}</details>:saved
  return <>
    <AIScore api={ai}/>
    {(codexReview||report)&&<h2>{tr("旧版已保存报告","Archived reports")}</h2>}
    {codexReview&&<div className="switch" aria-label={tr("旧版报告来源","Archive source")}>
      {jointReview&&<button disabled={busy} aria-pressed={mode==='joint'} onClick={()=>switchSource('joint')}>{tr("综合评分","Overall score")}</button>}
      <button disabled={busy} aria-pressed={mode==='chatgpt'} onClick={()=>switchSource('chatgpt')}>ChatGPT</button>
      <button disabled={busy} aria-pressed={mode==='codex'} onClick={()=>switchSource('codex')}>Codex</button>
    </div>}
    {mode==='chatgpt'?<>
      {legacy}
      {(messages>0||data.chatgpt.fixture||report)&&<details className="sourceInfo legacyCheck"><summary>{tr("旧版 ChatGPT 报告核验","Check archived ChatGPT data")}</summary>
        <p>{tr("旧版报告库保存了","Archived library:")} {messages} {tr("条用户文本。核验只检查数据是否完整，不会生成新评分。","messages. Checking data integrity will not create a new score.")}</p>
        {data.chatgpt.fixture&&<Controls refresh={()=>refresh('chatgpt')}/>}
        <button className="muted" disabled={busy||!messages} onClick={check}>{busy?tr("正在核验…","Checking…"):tr("核验本地数据","Check local data")}</button>
        {error&&<p role="alert">{tr("核验中断，请检查本机服务后重试。","Check interrupted. Verify the local service and retry.")}</p>}
        {(busy||progress)&&<div className="progress" role="status">
          {progress?<>{progress.done?tr("核验完成","Check complete"):tr("正在核验","Checking")} {tr("· 已检查","· Checked")} {progress.checked} / {progress.total} {tr("条，异常","· Invalid")} {progress.invalid}{tr(' 条','')}
          <progress max={progress.total||1} value={progress.checked}/></>:tr('正在读取本地记录…','Reading local records…')}</div>}
      </details>}
    </>:legacy}
  </>
}

const pages=en?{score:'My score',models:'Model performance',leaderboard:'Leaderboards',weekly:'Weekly',monthly:'Monthly',memory:'Profile card',settings:'Settings'}:
  {score:'我的评分',models:'模型表现',leaderboard:'排行榜',weekly:'周报',monthly:'月报',memory:'个人名片',settings:'授权与数据'}
function currentPage():keyof typeof pages{
  const key=location.hash.slice(1)
  if(key==='model-board')return 'leaderboard'
  return key==='memory'||key==='weekly'||key==='monthly'||key==='settings'||key==='models'||key==='leaderboard'?key:'score'
}

function Dashboard(){
  const [page,navigate]=useState(currentPage)
  const [modelBoard,showModels]=useState(location.hash==='#model-board')
  useEffect(()=>{
    const change=()=>{navigate(currentPage());showModels(location.hash==='#model-board')}
    window.addEventListener('hashchange',change)
    return ()=>window.removeEventListener('hashchange',change)
  },[])
  useEffect(()=>{
    document.title=pages[page]+' · AHP'
    document.getElementById('pageTitle')?.focus({preventScroll:true})
    window.scrollTo(0,0)
  },[page])
  return <>
    <header className="coreHeader" data-desktop={desktop}><div><b>AHP</b>
      <nav aria-label={tr('主要功能','Main navigation')}>
        {(['score','models','leaderboard','weekly','monthly','memory'] as const).map(key=>
          <a key={key} href={'#'+key} aria-current={page===key?'page':undefined}>{pages[key]}</a>)}
      </nav>
      <a href="#settings" aria-current={page==='settings'?'page':undefined}>{tr('设置','Settings')}</a>
    </div></header>
    <main className="core" data-home={page==='score'}>
      <div className="intro"><h1 id="pageTitle" tabIndex={-1}>{pages[page]}</h1><em>{page==='leaderboard'?tr('自愿参榜','Opt-in sharing'):tr('本机存储','Local storage')}</em></div>
      {desktop&&<DesktopUpdate settings={page==='settings'}/>}
      {page==='leaderboard'&&<nav className="boardTabs" aria-label={tr('切换榜单','Choose leaderboard')}>
        <a href="#leaderboard" aria-current={!modelBoard?'page':undefined}>{tr('个人榜','Personal scores')}</a>
        <a href="#model-board" aria-current={modelBoard?'page':undefined}>{tr('模型榜','Model rankings')}</a>
      </nav>}
      {page==='score'?<Scores/>:page==='models'?<ModelReport/>:page==='leaderboard'?(modelBoard?<ModelBoard/>:<Leaderboard/>):page==='memory'?<ContextCenter/>:page==='settings'?<ReportSettings/>:<Period key={page} monthly={page==='monthly'}/>}
    </main>
  </>
}
createRoot(document.getElementById('root')!).render(<Dashboard/>)
