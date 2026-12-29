import {tr,en} from './locale'
import {useEffect,useRef,useState} from 'react'
import {projectFolder,chooseExports} from './desktop'
import {signed} from './Reports'
import './desktop.css'


function Copy({text,label}:{text:string,label:string}){
  const [message,setMessage]=useState('')
  useEffect(()=>{
    if(!message)return
    const timer=setTimeout(()=>setMessage(''),2400)
    return ()=>clearTimeout(timer)
  },[message])
  async function copy(){
    try{await navigator.clipboard.writeText(text);setMessage(tr("已复制","Copied"))}
    catch{setMessage(tr("请手动复制","Copy manually"))}
  }
  return <div className="desktopCopy">
    <code>{text}</code>
    <button type="button" className="muted" aria-live="polite" onClick={copy}>{message||label}</button>
  </div>
}

export function ProjectFolder(){
  const [folder,set]=useState('')
  useEffect(()=>{void projectFolder().then(set).catch(()=>set(''))},[])
  return folder?<Copy text={folder} label={tr("复制路径","Copy path")}/>:<p>{tr("在 Codex 中选择 AHP.exe 所在目录。","In Codex, select the folder containing AHP.exe.")}</p>
}

export type Readiness={status:'ready',total:number,threads:number,more?:boolean}|
  {status:'unsynced'|'running'|'failed'|'paused'|'empty'|'filtered'|'caughtUp'}


const stages={
  idle:'',
  waiting:tr('等待这条指令对应的 Codex 回复。请保持 AHP 打开。','Waiting for the matching Codex reply. Keep AHP open.'),
  reading:tr('Codex 正在复核。收到完整回复后，AHP 会自动保存。','Codex is reviewing. AHP will save the complete reply automatically.'),
  saved:tr('已保存复核结果，周报和月报已更新。','Review saved. Weekly and monthly reports updated.'),
  empty:tr('没有符合条件的片段。请检查对话或文件内容。','No eligible excerpts. Check the selected chats or files.'),
  expired:tr('等待已超过 30 分钟。请重新复制指令。','Request expired after 30 minutes. Copy a new request.'),
  unavailable:tr('无法读取样本或本机 Codex 记录。请检查授权、文件和登录状态。','Cannot access the sample or local Codex history. Check permissions, files and sign-in.'),
  interrupted:tr('Codex 未完成回复，未保存。请重新复制指令。','Codex did not finish. Nothing saved. Copy a new request.'),
  oversized:tr('本批回复超过 1 MiB，未保存。请重新复制指令并仅返回紧凑 JSON。','Reply exceeded 1 MiB. This batch was not saved. Copy a new request and return compact JSON only.'),
  rejected:tr('回复不完整，或样本、权限已变化。未保存，请重新复制指令。','Reply incomplete or data or permissions changed. Nothing saved. Copy a new request.')
}
type Stage=keyof typeof stages
type Reply={status:Stage,prompt?:string,more?:boolean}
const inbox=(body:object)=>signed<Reply>('desktop-review',JSON.stringify(body))

function useReview(refresh:()=>Promise<void>){
  const [more,setMore]=useState(false)
  const [stage,show]=useState<Stage>('idle')
  const [text,setText]=useState('')
  const [manual,setManual]=useState(false)
  const [working,setWorking]=useState(false)
  const pending=stage==='waiting'||stage==='reading'
  const reload=useRef(refresh)
  reload.current=refresh
  useEffect(()=>{
    let active=true
    let timer:number|undefined
    async function read(){
      try{
        const reply=await inbox({action:'status'})
        if(!active)return
        show(reply.status);setMore(!!reply.more)
        if(reply.status==='saved')void reload.current()
        if(reply.status==='waiting'||reply.status==='reading')timer=window.setTimeout(read,2000)
      }catch{if(active)show('unavailable')}
    }
    if(!working)void read()
    return ()=>{active=false;window.clearTimeout(timer)}
  },[working])
  async function copy(files:string[]){
    setWorking(true)
    setManual(false)
    try{
      const result=await inbox({action:'begin',files,english:en})
      show(result.status);setMore(!!result.more)
      setText(result.prompt||'')
      if(result.prompt){
        try{await navigator.clipboard.writeText(result.prompt)}
        catch{setManual(true)}
      }
    }catch{show('unavailable')}
    finally{setWorking(false)}
  }
  async function cancel(){
    setWorking(true)
    try{await inbox({action:'cancel'});show('idle');setMore(false);setText('')}
    catch{show('unavailable')}
    finally{setWorking(false)}
  }
  return {stage,pending,working,text,manual,copy,cancel,more}
}

function statusText(review:Readiness){
  switch(review.status){
    case 'ready':return tr('可复核 '+review.threads+' 个会话中的 '+review.total+' 条片段。','Ready to review '+review.total+' excerpts from '+review.threads+' chats.')
    case 'unsynced':return tr('尚未同步 Codex 对话。请先排除不想同步的项目，再选择「仅同步一次」或开启自动同步。','No Codex sync yet. Exclude any private projects, then choose Sync once or enable auto-sync.')
    case 'running':return tr('正在等待同步完成，完成后会自动检查样本。','Waiting for sync. Samples will be checked automatically.')
    case 'failed':return tr('上次同步未完成。检查本机 Codex 的登录和对话记录，再重新同步。','Sync failed. Check your local Codex account and chat history, then retry sync.')
    case 'paused':return tr('已暂停全局接入。恢复接入后再检查样本。','Access is paused. Resume access to check samples.')
    case 'empty':return tr('同步后没有可用的用户消息。请检查当前账号、排除目录及对话记录，再同步一次。','No user messages are available. Check your account, excluded folders and history, then sync again.')
    case 'caughtUp':return tr('没有新增或修改的消息。已有复核结果会保留，有新对话后再同步即可。','No new or edited messages. Existing reviews are saved. Sync again after new chats.')
    case 'filtered':return tr('没有符合条件的新片段。重复、无日期、过短、过长或可能含隐私的消息会跳过。请同步含完整表述的新对话。','No new excerpts qualify. Duplicates, undated, very short, long or potentially private messages are skipped. Sync new chats with complete statements.')
  }
}

export function DesktopReview({enabled,review,current,insufficient,refresh}:{
  enabled:boolean,review?:Readiness,current:boolean,insufficient:boolean,refresh:()=>Promise<void>
}){
  const [busy,wait]=useState(false)
  const job=useReview(refresh)
  const [files,setFiles]=useState<string[]>([])
  const [fileError,warn]=useState(false)
  async function pick(){
    warn(false)
    try{
      const paths=await chooseExports()
      if(paths.length){
        if(job.stage!=='idle')await job.cancel()
        setFiles(paths)
      }
    }
    catch{warn(true)}
  }
  const status=review??{status:'unsynced'}
  const guide=<>
    {!current&&<h2>{tr('生成第一份评分','Get your first score')}</h2>}
    {insufficient&&<p role="status">{tr('已复核，暂时无法计算能力表现。同一维度需覆盖至少 3 个会话，且至少 2 项指标各出现在至少 2 个会话中。请在更多会话中补充自己的判断与验证过程后再同步。','Review complete. Performance needs a dimension with at least three chats and two indicators each seen in two or more chats. Sync more chats that show your reasoning and verification.')}</p>}
    <div className="reviewSources">
      <button disabled={job.pending||job.working} aria-pressed={!files.length} onClick={async()=>{
        if(files.length&&job.stage!=='idle')await job.cancel()
        setFiles([]);warn(false)
      }}>{tr('Codex 对话','Codex chats')}</button>
      <button disabled={job.pending||job.working} aria-pressed={!!files.length} onClick={pick}>{tr('选择 ChatGPT 文件','Choose ChatGPT files')}</button>
    </div>
    {fileError&&<p role="alert">{tr('无法选择文件，请选择 JSON 格式的导出文件。','Unable to select files. Choose JSON exports.')}</p>}
    {files.length?<><h3>{tr('仅复核以下文件','Review only these files')}</h3>
      {files.map(path=><p className="exportPath" key={path}>{path}</p>)}</>:<>
      <p role="status">{statusText(status)}</p>
      {status.status==='ready'&&status.threads<3&&!current&&<p>{tr('本批不足 3 个会话，可以先复核。同一维度覆盖至少 3 个会话，且至少 2 项指标各出现于至少 2 个会话后，才显示能力表现。','You can review now. Performance requires at least three chats in one dimension and two indicators each seen in at least two chats.')}</p>}
      {!['ready','running'].includes(status.status)&&<a href="#settings">{tr('前往同步设置','Open sync settings')}</a>}
    </>}
    {(files.length>0||status.status==='ready'||job.pending)&&<>
      <p>{tr('复制后粘贴到本机 Codex 对话并发送。指令包含工作目录及所选文件路径。复核片段会进入会话。点击复制即允许 AHP 在 30 分钟内从本机 Codex 记录中匹配这条指令，仅读取对应的最终标注并自动保存。','Paste and send in a local Codex chat. The request includes the app folder and any selected paths. Excerpts enter that chat. Copying allows AHP to match this request in local Codex history for 30 minutes, read only its final labels and save them automatically.')}</p>
      <div className="desktopActions">
        {job.pending?<button className="muted" onClick={job.cancel} disabled={job.working}>{tr('取消等待','Cancel request')}</button>:
          <button onClick={()=>job.copy(files)} disabled={job.working}>{tr('复制评分指令','Copy review request')}</button>}
        {job.pending&&job.text&&<span role="status">{job.manual?tr('请手动复制下方指令。','Copy the request below manually.'):tr('已复制，粘贴到 Codex 发送即可。','Copied. Paste and send in Codex.')}</span>}
      </div>
      {job.pending&&job.text&&<details open={job.manual}><summary>{tr('预览完整指令','Preview request')}</summary>
        <div className="desktopCopy"><code style={{whiteSpace:'pre-wrap'}}>{job.text}</code></div>
      </details>}
    </>}
    {job.stage!=='idle'&&<p role="status">{stages[job.stage]}</p>}
    {(job.more||(!files.length&&status.status==='ready'&&status.more))&&<p role="status">{tr('每批最多 96 条，本次还有后续批次。保存成功后，保持同一来源，再次复制指令继续。','Up to 96 excerpts per batch. More remain. After saving, keep the same source and copy a new request to continue.')}</p>}
    <p>{tr('支持中英文。每行 6–160 个字符，至少 6 个汉字或 3 个英文单词（共至少 8 个字母）。ChatGPT 请选择 conversations*.json，合计不超过 64 MB。','Use 6–160 characters per line, with at least three English words (eight letters total) or six Chinese characters. Choose conversations*.json for ChatGPT, up to 64 MB total.')}</p>
    <div className="reviewReload">
      <button className="muted" disabled={busy} onClick={async()=>{
        wait(true)
        try{await refresh()}finally{wait(false)}
      }}>{busy?tr("正在读取…","Loading…"):tr("重新读取评分","Refresh score")}</button>
      <span>{tr('请保持 AHP 打开，评分会自动刷新。','Keep AHP open. Your score refreshes automatically.')}</span>
    </div>
  </>
  if(!enabled)return <article className="firstReview desktopGuide">
    <h2>{tr('开始使用 AHP','Get started with AHP')}</h2>
    <p>{tr('先启用本机报告，再同步 Codex 对话或选择 ChatGPT 导出文件。返回「我的评分」复制一条指令，发给 Codex 完成复核。','Enable local reports, then sync Codex chats or select a ChatGPT export. Return to My score to copy a single request and send it to Codex.')}</p>
    <a className="desktopStart" href="#settings">{tr('前往授权与数据','Open settings')}</a>
  </article>
  if(current&&!job.pending)return <details className="sourceInfo aiRefresh desktopGuide" open={insufficient||job.more||job.stage==='oversized'}>
    <summary>{tr('更新评分','Update score')} · {insufficient?tr('证据不足','Insufficient evidence'):job.stage!=='idle'?stages[job.stage]:statusText(status)}</summary>{guide}
  </details>
  return <article className="firstReview desktopGuide">{guide}</article>
}
