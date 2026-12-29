import {tr,locale} from './locale'
import {useState,useEffect} from 'react'
import type {Send} from './Coach'
import {ProjectAccess} from './ProjectAccess'
type Project={project:string,label:string,excluded:number,local?:boolean}
type History={status:string,at:string,messages:number,threads:number,archived:number,assistant:number,filtered:number,sizes:Record<string,number>,last:{new:number,edited:number,removed:number,overlap:number,unchanged:number}}
export type Hub={history?:History,tag:string,live:number,paused:number,sync:number,projects:Project[],removed?:{project:string,threads:number}[]}

export function GlobalAccess({hub:h,enabled,send,settings=false}:{hub:Hub,enabled:boolean,send:Send,settings?:boolean}){
  const [path,setPath]=useState('')
  const act=(op:string,value='',task='')=>send('global_'+op,{value,task,plan:h.tag})
  return <><section className="comp15">
    {settings?<><h2>{tr("同步范围","Sync scope")}</h2>
      <p>{tr("排除不需要同步的目录。暂停全局接入会停止同步与已授权的跨项目记录，已有记录保留。","Exclude folders you do not want to sync. Pausing global access stops sync and cross-project recording while retaining existing records.")}</p>
      {!!h.live&&<button className="muted" onClick={()=>act('live','off')}>{tr("关闭跨项目记录","Disable cross-project recording")}</button>}
    </>:<>
    <div className="row15"><h2>跨项目接入</h2><b>{h.paused?'全局已暂停':h.live?'已允许伴随':'跨项目伴随关闭'}</b></div>
    <p>跨项目伴随需用户级 AHP 工具和已审核的启动钩子。AHP 项目沿用本项目工具。其他项目只可提交自己的任务事件，不能读取你的画像、历史或任务清单。</p>
    {!enabled?<p>先在上方开启任务草稿，即可授权其他项目自动伴随。</p>:
      <button className="muted" onClick={()=>act('live',h.live?'off':'on')}>{h.live?'关闭跨项目伴随':'允许跨项目伴随'}</button>}
    <p>暂停会停止跨项目记录和全局同步，旧会话授权失效。恢复后请新建或重新打开会话。原有草稿继续保留。</p>
    </>}
    <button className="muted" onClick={()=>act('paused',h.paused?'off':'on')}>{h.paused?tr("恢复全局接入","Resume access"):tr("暂停全局接入","Pause access")}</button>
    <details><summary>{tr("管理项目与排除目录 ·","Projects and exclusions ·")} {h.projects.length}{!!h.removed?.length&&tr(" · 已移除 "," · Removed: ")+h.removed.length}</summary>
      <p>{tr('排除后停止新增伴随和同步，既有记录保留。Git 仓库按根目录识别，其他目录按工作目录识别。','Exclusions stop new records and sync. Existing records stay local. Git projects use the repository root, other folders use the working directory.')}</p>
      <label>{tr("排除项目路径","Exclude a project folder")}<input value={path} maxLength={220} onChange={e=>setPath(e.target.value)} placeholder={tr("输入本机绝对目录","Enter the full local path")}/></label>
      <button disabled={!path.trim()} onClick={async()=>{if(await act('exclude',path.trim()))setPath('')}}>{tr("添加排除","Exclude folder")}</button>
      <ProjectAccess key={h.tag} hub={h} send={send}/>
    </details>
  </section><HistoryPanel hub={h} send={send}/></>
}

export function HistoryPanel({hub:h,send,readonly=false}:{hub:Hub,send:Send,readonly?:boolean}){
  const r=h.history
  const act=(op:string,value='')=>send('global_'+op,{plan:h.tag,value})
  useEffect(()=>{
    if(readonly||h.paused||!h.sync)return
    const timer=setInterval(()=>{
      if(!document.hidden&&location.hash==='#settings')void send('view')
    },h.sync===2||r?.status==='running'?3000:30000)
    return ()=>clearInterval(timer)
  },[h,readonly,send,r])
  const confirm=()=>window.confirm(tr("读取本机 Codex 历史（含归档）？按账号、排除目录和敏感规则过滤，用户文本保存在本机，可能仍含隐私。按日统计用户消息，助手消息只计数。同步不会把内容发给 Codex，抽样复核由你在 Codex 对话中单独发起。","Read local Codex history, including archived chats? AHP filters by account, exclusions and sensitive content. User messages are stored locally and may still contain private information. Assistant messages are only counted. Sync does not send content to Codex. A separate review request does."))
  return <section className="comp15 sync152">
    <div className="row15"><h2>{tr("Codex 对话同步","Codex chat sync")}</h2><b>{h.paused?tr("暂停中","Paused"):h.sync===1?tr("自动同步已开启","Auto-sync on"):h.sync===2?tr("等待本次完成","Sync pending"):tr("自动同步关闭","Auto-sync off")}</b></div>
    {r&&<>
      <div className="measures14">
        <div><small>{tr("有保留文本的项目","Projects with text")}</small><b>{Object.keys(r.sizes).length}</b></div>
        <div><small>{tr("对话（含归档）","Chats including archives")}</small><b>{r.threads}</b></div>
        <div><small>{tr("保留的用户文本","Saved user messages")}</small><b>{r.messages}</b></div>
        <div><small>{tr("已跳过用户消息","Skipped messages")}</small><b>{r.filtered}</b></div>
      </div>
      <p role="status">{r.status==='failed'?tr("同步未完成，已保留上次数据","Sync incomplete. Previous data retained."):r.status==='running'?tr("正在本机同步","Sync in progress"):tr("上次同步完成","Last sync completed")}　{new Date(r.at).toLocaleString(locale)}</p>
      {r.status==='ok'&&<p>{tr("新增","Added")} {r.last.new} {tr("条 · 更新"," · Updated")} {r.last.edited} {tr("条 · 移除"," · Removed")} {r.last.removed} {tr("条 · 跨来源重复对话"," · Duplicate chats")} {r.last.overlap} {tr("个","")}</p>}
      <p>{tr("归档对话","Archived chats")} {r.archived} {tr("个，助手消息"," · Assistant messages")} {r.assistant} {tr("条（只计数）。前往「我的评分」发起 Codex 抽样复核，旧版报告保留。"," (count only). Open My score to request a Codex review. Older reports are retained.")}</p>
    </>}
    {!readonly&&<>
      <p>{tr("仅处理可核对账号的交互会话。先排除不需要的项目。敏感消息会跳过正文，部分联系方式会被隐藏，过滤无法识别全部隐私。自动模式下后台约每 5 分钟更新，Codex 查询周月报时也会检查是否到期。","Only interactive chats with a matched account are included. Set exclusions first. Filters skip sensitive text and mask some contact details but can miss private data. Auto-sync runs about every five minutes and checks for updates when Codex opens a period report.")}</p>
      {!h.sync?<><button disabled={!!h.paused} onClick={()=>{if(confirm())void act('once')}}>{tr("仅同步一次","Sync once")}</button>
        <button className="muted" disabled={!!h.paused} onClick={()=>{if(confirm())void act('sync','on')}}>{tr("开启自动同步","Enable auto-sync")}</button></>:
        <button className="muted" onClick={()=>act('sync','off')}>{h.sync===2?tr("取消本次同步","Cancel sync"):tr("关闭自动同步","Disable auto-sync")}</button>}
    </>}
    {r&&<button className="muted" onClick={()=>{if(window.confirm(tr("关闭同步并删除同步副本及其 AI 评分历史？不会修改 Codex 原对话、原画像及已验收任务。","Disable sync and delete local copies and associated score history? Original chats, archived profiles and accepted tasks will remain.")))void act('purge','delete-sync')}}>{tr("清除同步副本","Delete synced copies")}</button>}
  </section>
}
