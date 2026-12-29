import {tr} from './locale'
import {useCallback,useEffect,useRef,useState} from 'react'
import type {Model,Send} from './Coach'
import {signed} from './Reports'
import {GlobalAccess,HistoryPanel} from './GlobalAccess'
import {SiteAccess} from './SiteAccess'
import {desktop,desktopRequest} from './desktop'
import {ProjectFolder} from './DesktopReview'
import {Appearance} from './Appearance'
import './companion.css'

type Settings=Pick<Model,'enabled'|'hub'|'share'|'fieldwork'|'companion'>

export function ReportSettings(){
  const [model,update]=useState<Settings>()
  const [dataFolder,setDataFolder]=useState('')
  const [busy,lock]=useState(false)
  const [failed,warn]=useState(false)
  const pending=useRef(false)
  const channel=useRef<BroadcastChannel|null>(null)
  const send=useCallback<Send>(async(action,fields={})=>{
    if(pending.current)return false
    pending.current=true
    lock(true)
    try{
      const next=await signed<Settings>('coach',JSON.stringify({action,nonce:crypto.randomUUID(),...fields}))
      update(next)
      warn(false)
      if(action!=='view')channel.current?.postMessage('refresh')
      return true
    }catch{
      warn(true)
      return false
    }finally{pending.current=false;lock(false)}
  },[])
  useEffect(()=>{
    if(desktop)void desktopRequest('data-folder').then(async r=>{
      if(r.ok)setDataFolder(await r.json())
    }).catch(()=>setDataFolder(''))
    const bus=new BroadcastChannel('ahp-local-coach')
    channel.current=bus
    const refresh=()=>{if(!document.hidden)void send('view')}
    bus.onmessage=refresh
    document.addEventListener('visibilitychange',refresh)
    void send('view')
    return ()=>{bus.close();channel.current=null;document.removeEventListener('visibilitychange',refresh)}
  },[send])
  const c=model?.companion,trial=c?.first,dialog=model?.fieldwork?.settings
  return <div className="reportSettings">
    <Appearance/>
    {desktop?<article><h2>{tr("桌面版工作目录","Desktop workspace")}</h2>
      <p>{tr("在「我的评分」复制指令即可发给 Codex。复核模型表现时可使用下方目录。关闭桌面窗口会停止本应用的后台同步。","Copy a request from My score for Codex. Use this folder for model reviews. Closing this window stops desktop sync.")}</p>
      <ProjectFolder/>
      {dataFolder&&<><h3>{tr("本机记录目录","Local data folder")}</h3><div className="desktopCopy"><code>{dataFolder}</code></div></>}
    </article>:<SiteAccess revokeOnly/>}
    <fieldset disabled={busy}>
      {failed&&<p role="alert">{tr("暂时无法确认设置，请检查服务后重新读取。","Check the local service and reload your settings.")}</p>}
      {!model&&busy&&<p role="status">{tr("正在读取授权状态…","Loading permissions…")}</p>}
      {failed&&<button onClick={()=>send('view')}>{tr("重新读取","Reload")}</button>}
      {model&&!failed&&<>
        <article>
          <div className="split"><h2>{tr("本机周报与月报","Local reports")}</h2><span>{model.enabled?tr("已启用","Enabled"):tr("未启用","Disabled")}</span></div>
          <p>{tr("周月报读取 Codex 复核结果、活动、交付和验收记录。数据以明文保存在本机。启用后可单独授权对话同步。评分需在 Codex 对话中发起，筛选后的片段将交给 Codex。","Reports use Codex reviews, activity, deliveries and approvals. Data is stored locally in plain text. Sync requires separate consent. Requesting a review in Codex sends selected excerpts to Codex.")}</p>
          {!model.enabled?<button onClick={()=>send('enable')}>{tr("同意并启用本机报告","Agree and enable local reports")}</button>:<>
            <p>{tr("旧版授权仍按原设置生效。关闭本机记录会同时停止同步和相关授权，保留历史任务和评分。","Existing permissions still apply. Disabling records stops sync and revokes related permissions. Tasks and scores are retained.")}</p>
            <button className="muted" onClick={()=>{
              if(window.confirm(tr("关闭本机报告、同步和既有记录授权？正在进行的计划和计时会停止，部分个性化设置会重置。历史任务和评分保留。","Disable local reports and sync and revoke recording permissions? Active plans and timers will stop. Some preferences will reset. Tasks and scores are retained.")))void send('disable')
            }}>{tr("关闭本机记录","Disable local records")}</button>
          </>}
        </article>
        {!!model.enabled&&model.hub&&<GlobalAccess settings hub={model.hub} enabled={!!c?.enabled} send={send}/>}
        {desktop&&!!model.enabled&&<p><a href="#score">{tr("返回我的评分，复制评分指令 →","Return to My score to copy a review request →")}</a></p>}
        {!model.enabled&&model.hub?.history&&<HistoryPanel hub={model.hub} send={send} readonly/>}
        {!!model.enabled&&!!(model.share||c?.enabled||dialog&&dialog.mode!=='off'||trial&&trial.phase!=='off')&&
          <article><h2>{tr("已有的 Codex 授权","Existing Codex permissions")}</h2>
            <p>{tr("可单独撤回旧版授权。撤回对话授权也会停止任务记录，保留历史草稿。","You can revoke older permissions separately. Revoking chat access stops task recording but keeps existing drafts.")}</p>
            {trial&&trial.phase!=='off'?<button className="muted" onClick={()=>send('first_stop',{plan:trial.version,value:'stop'})}>{tr("停止单项试用","End trial")}</button>:
              c?.enabled&&<button className="muted" onClick={()=>send('companion_disable',{plan:c.tag})}>{tr("停止任务记录","Stop task recording")}</button>}
            {dialog&&dialog.mode!=='off'&&<button className="muted" onClick={()=>send('context_mode',{plan:dialog.tag,value:'off'})}>{tr("撤回对话授权","Revoke chat access")}</button>}
            {!!model.share&&<button className="muted" onClick={()=>send('bridge',{value:'off'})}>{tr("关闭摘要共享","Stop sharing summaries")}</button>}
          </article>}
        <details className="sourceInfo"><summary>{tr("清除本机记录","Clear local records")}</summary>
          <p>{tr("永久删除本机成长记录、复核标注和评分历史、草稿、记忆及连接、参榜凭证和同步副本，并关闭记录。保留原始聊天和旧版画像。","Permanently deletes local records, review labels, score history, drafts, notes, connections, board credentials and synced copies. Recording stops. Original chats and archived profiles are retained.")}</p>
          <p>{tr("如已参榜，请先到","Before clearing, visit ")}<a href="#leaderboard">{tr("排行榜","Leaderboards")}</a>{tr("分别撤回个人分数和模型统计。清除本机记录不会删除服务器副本，清除后将失去退出凭证。"," to withdraw both personal scores and model contributions. Clearing local data loses the credentials needed to remove server copies.")}</p>
          <button className="erase" onClick={()=>{
            if(window.confirm(tr("永久删除全部成长记录、复核标注和评分历史、跨项目草稿、记忆及连接、参榜凭证和同步副本并关闭记录？请先撤回个人榜和模型榜的贡献，否则将失去撤回凭证。此操作无法撤销。","Delete all records, review labels, scores, drafts, notes, connections, board credentials and synced copies, and stop recording? Withdraw from both boards first. This cannot be undone.")))void send('erase',{value:'erase-growth'})
          }}>{tr("清除成长记录","Delete local history")}</button>
        </details>
      </>}
    </fieldset>
  </div>
}
