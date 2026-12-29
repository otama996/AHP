import {tr} from './locale'
import {useState} from 'react'
import type {Send} from './Coach'
import type {Hub} from './GlobalAccess'
import './projectAccess.css'

type Choice={id:string,op:'remove'|'restore'|'drop_copy'}
type Props={hub:Hub,send:Send}

export function ProjectAccess({hub:h,send}:Props){
  const [choice,select]=useState<Choice>()
  const [path,input]=useState('')
  const [failed,warn]=useState(false)
  const raw=path.trim().replace(/^"([^"]+)"$/,'$1')
  const tooLong=Array.from(raw).length>220
  const open=(next?:Choice)=>{
    input('')
    warn(false)
    select(next)
  }
  const act=(op:string,task:string,value='')=>send('global_'+op,{plan:h.tag,task,value})
  const confirm=async({id,op}:Choice)=>{
    const value=op==='restore'?raw:op==='remove'?'remove-and-block':'delete-project-copy'
    if(!await act(op,id,value))warn(true)
  }
  const panel=(id:string)=>{
    if(!choice||choice.id!==id)return null
    const {op}=choice
    return <div className="confirm26" role="group" aria-label={tr("核对项目操作","Review project action")}>
      {op==='remove'?<p>{tr("移除目录名并排除此项目，停止它的试用、伴随和新增同步。保留项目代号以防重新接入。已有草稿、验收记录与同步副本保留。恢复名称需提供原目录。","Remove this folder name and exclude the project. Trials, tracking and new syncs stop. The ID remains blocked. Drafts, approvals and synced copies stay. Restoring the name requires the original folder.")}</p>:
        op==='restore'?<>
          <label>{tr("原项目的本机目录","Original project folder")}<input autoComplete="off" spellCheck={false} value={path}
            onChange={e=>{input(e.target.value);warn(false)}} placeholder={tr("粘贴原目录，Git 项目也可用子目录","Paste the original path or a Git subfolder")}/></label>
          <p>{tr("本机核对目录和项目代号，匹配后只恢复名称。项目仍处于排除状态。","AHP checks the folder against the project ID locally and restores only the name. The exclusion stays active.")}</p>
          {tooLong&&<p role="alert">{tr("目录超过 220 个字符，请粘贴较短的根目录。","Path exceeds 220 characters. Enter a shorter root path.")}</p>}
        </>:<p>{tr("永久删除这个项目在 AHP 内的对话同步副本，包括用户文本和会话统计。项目仍被排除，Codex 原对话、草稿、验收记录和其他项目不变。","Permanently delete synced messages and statistics for this project. It stays excluded. Codex chats, drafts, approvals and other projects are unaffected.")}</p>}
      {h.sync===2&&<p>{tr("这也会取消正在等待的单次同步。","This also cancels the pending sync.")}</p>}
      {failed&&<p role="alert">{op==='restore'?tr("未能恢复。请检查原目录是否存在且匹配，或刷新进度后重试。","Unable to restore. Verify the original folder or refresh and retry."):tr("请刷新进度后核对项目状态。","Refresh to check the project status.")}</p>}
      <button className={op==='drop_copy'?'erase26':''} disabled={op==='restore'&&(!raw||tooLong)} onClick={()=>confirm(choice)}>
        {op==='remove'?tr("确认移除并排除","Remove and exclude"):op==='restore'?tr("核对并恢复名称","Verify and restore name"):tr("确认永久删除此项目副本","Delete this copy permanently")}</button>
      <button className="muted" onClick={()=>open()}>{tr("取消","Cancel")}</button>
    </div>
  }
  return <div className="projects26">
    {!!h.projects.length&&<p>{tr("排除会保留名称。移除还会清掉项目列表中的目录名，草稿改用代号显示。","Exclusions keep folder names. Removal hides the name and shows an ID in drafts.")}</p>}
    {h.projects.map(({project:id,label,excluded,local})=><div className="project26" key={id}>
      <div className="row15">
        <span dir="auto">{label} · {id.slice(0,6)} · {h.history?.sizes[id]??0} {tr("条","messages")}{excluded?tr(" · 已排除"," · Excluded"):''}</span>
        <div>
          <button className="muted" onClick={()=>act(excluded?'include':'exclude',id)}>{excluded?tr("取消排除","Include"):tr("排除此项目","Exclude")}</button>
          {h.removed&&!local&&<button className="muted" onClick={()=>open({id,op:'remove'})}>{tr("移除项目","Remove")}</button>}
        </div>
      </div>
      {panel(id)}
    </div>)}
    {!!h.removed?.length&&<section aria-label={tr("已移除的项目","Removed projects")} className="removed26">
      <h3>{tr("已移除的项目 ·","Removed projects ·")} {h.removed.length}</h3>
      <p>{tr("这些代号继续拦截新记录。恢复名称后，只有再次取消排除才允许重新接入。","These IDs remain blocked until you explicitly include them again.")}</p>
      {h.removed.map(({project:id,threads})=><div key={id} className="project26">
        <div className="row15">
          <span>{tr("项目","Project")} {id.slice(0,6)} · {threads} {tr("个对话 ·","chats ·")} {h.history?.sizes[id]??0} {tr("条用户文本","messages")}</span>
          <div>
            <button className="muted" onClick={()=>open({id,op:'restore'})}>{tr("恢复名称","Restore name")}</button>
            {!!threads&&<button className="muted" onClick={()=>open({id,op:'drop_copy'})}>{tr("清除此项目副本","Delete synced copy")}</button>}
          </div>
        </div>
        {panel(id)}
      </div>)}
    </section>}
  </div>
}
