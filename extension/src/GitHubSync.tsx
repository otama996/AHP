import {useEffect,useState} from 'react'
import {context,contextChanges,problem,type ref} from './contextApi'
import {en,locale,tr} from './locale'

const labels={
  github_push:tr('复制同步指令','Copy sync request'),
  github_create:tr('仅创建私有仓库','Create private repo only'),
  github_pull:tr('下载到本机待审','Download for review'),
  github_history:tr('查询历史版本','List revisions')
}
const statuses={
  idle:'',
  waiting:tr('请把完整指令发给能在本机执行命令的 Agent。','Send the full request to an agent that can run commands on this computer.'),
  running:tr('Agent 正在处理…','Agent is working…'),
  need_cli:tr('等待 Agent 安装 GitHub CLI 并重试。','Waiting for the agent to install GitHub CLI and retry.'),
  need_login:tr('需要登录。请按 Agent 提示在 GitHub 官网注册或授权。','Follow the agent’s instructions to sign up or authorize on GitHub.'),
  ready:tr('已确认私有仓库。','Private repository verified.'),
  synced:tr('已同步并回读核对。','Synced and verified.'),
  unchanged:tr('名片已是最新版本，无需重复提交。','Already up to date.'),
  history:tr('最近 30 次文件提交。选择版本后复制恢复指令。','Up to 30 file commits. Select a revision and copy the restore request.'),
  downloaded:tr('下载完成，请到「全部记录」审核。','Download complete. Review in All records.'),
  expired:tr('指令已过期，请重新复制。','Request expired. Copy a new request.'),
  conflict:tr('远端与已知版本不同或写入被拒绝。请先下载最新名片并核对，再决定是否同步。','The remote file changed or the write was rejected. Download and compare before syncing again.'),
  account:tr('账号或仓库身份已改变，请检查 GitHub CLI 登录账号和仓库名。','Account or repository changed. Check GitHub CLI and the repository name.'),
  private:tr('已停止。只能同步到本人名下的私有仓库。','Stopped. Use your own private repository.'),
  missing:tr('该版本中没有名片文件。','No profile card at this revision.'),
  access:tr('请检查私有仓库是否存在，以及 GitHub CLI 的访问权限。','Check repository existence and GitHub CLI permissions.'),
  network:tr('请求未确认，请核对网络和远端结果。','Request unconfirmed. Check network and remote state.'),
  invalid:tr('无法验证 GitHub 返回的数据。','Could not validate the GitHub response.'),
  unverified:tr('提交后未能确认内容，请先核对远端。','Upload not confirmed. Check the remote before retrying.'),
  full:problem(Error('full')),stale:problem(Error('stale'))
}
type Task={status:keyof typeof statuses,repo?:string,key?:string,prompt?:string,expires?:number,
  operation?:keyof typeof labels,login?:string,sha?:string,added?:number,skipped?:number,
  versions?:{commit:string,date:string}[]}
type Props={selected:ReturnType<typeof ref>[],reviewed?:string,reload:()=>Promise<void>,lock:(v:boolean)=>void}

export function GitHubSync({selected,reviewed,reload,lock}:Props){
  const [repo,rename]=useState('AHP-Profile')
  const [job,set]=useState<Task>({status:'idle'})
  const [message,notify]=useState('')
  const [error,warn]=useState('')
  const [busy,working]=useState(false)
  const [manual,expand]=useState(false)
  const [commit,pick]=useState('')
  const pending=!!job.key
  const valid=/^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}$/.test(repo)&&!repo.toLowerCase().endsWith('.git')
  useEffect(()=>{
    if(busy)return
    let active=true,timer:number|undefined
    async function check(){
      try{
        const result=await context<Task>('github_status')
        if(!active)return
        set(result)
        if(result.key&&result.repo)rename(result.repo)
        if(result.key)timer=window.setTimeout(check,2200)
        else{
          notify('')
          if(result.status==='downloaded'){
            contextChanges().postMessage('refresh')
            await reload()
          }
        }
      }catch(e){if(active)warn(problem(e))}
    }
    void check()
    return ()=>{active=false;window.clearTimeout(timer)}
  },[busy,reload])
  async function copy(text:string){
    expand(false)
    try{await navigator.clipboard.writeText(text);notify(tr('已复制','Copied'))}
    catch{expand(true);notify(tr('请手动复制下方指令','Copy the request below manually'))}
  }
  async function run(action:keyof typeof labels|'github_cancel',revision=''){
    working(true);lock(true);warn('');notify('');expand(false)
    try{
      const fields=action==='github_cancel'?{key:job.key}:{repo,english:en,
        ...action==='github_push'?{selected,reviewed}:{commit:revision}}
      const result=await context<Task>(action,fields)
      set(result);pick('')
      if(result.prompt)await copy(result.prompt)
    }catch(e){warn(problem(e))}
    finally{working(false);lock(false)}
  }
  return <article className="githubSync">
    <div className="lessonHead"><h2>{tr('GitHub 私有同步','GitHub private sync')}</h2>
      <small>{tr('由本机 Agent 执行','Run by your local agent')}</small></div>
    <p>{tr('复制指令发给 Codex 等本机 Agent。Agent 会协助注册和登录，通过 GitHub CLI 授权，创建私有仓库并同步。无需填写令牌。','Send the copied request to a local agent such as Codex. It guides sign-up and GitHub CLI authorization, creates a private repo and syncs. No token entry.')}</p>
    <div className="noteActions githubTarget">
      <label>{tr('仓库名称','Repository name')}<input name="githubRepo" disabled={pending} value={repo} maxLength={100} onChange={e=>{rename(e.target.value);pick('')}}/></label>
      {!pending&&<button disabled={!valid||!reviewed} onClick={()=>run('github_push')}>{labels.github_push}</button>}
    </div>
    {!valid&&<p role="alert">{tr('请只填仓库名，不含斜杠或 .git。','Enter just the repo name, without slashes or .git.')}</p>}
    {!pending&&<>
      <p>{reviewed?tr('同步会用已审核的 JSON 完整替换远端 AHP-identity.json，Git 历史保留旧版。','Sync replaces the entire remote AHP-identity.json with the reviewed JSON. Git keeps prior versions.'):
        tr('同步前请在上方选择已批准的记录，生成 JSON 预览并勾选审核。','To sync, select approved entries above, preview JSON and confirm review.')}</p>
      <details><summary>{tr('复制其他指令','Copy other requests')}</summary>
        <div className="noteActions">{(['github_create','github_pull','github_history'] as const).map(action=>
          <button key={action} className="muted" disabled={!valid} onClick={()=>run(action)}>{labels[action]}</button>)}</div>
      </details>
    </>}
    {job.status!=='idle'&&<div className="remoteCard" role="status">
      <b>{job.login&&job.login+'/'}{job.repo} {job.sha&&' · '+job.sha.slice(0,10)}</b>
      <p>{statuses[job.status]} {job.status==='downloaded'&&tr('新增 '+job.added+' 条，跳过重复 '+job.skipped+' 条。',job.added+' added, '+job.skipped+' duplicates skipped.')}</p>
      {pending&&job.expires&&<small>{message} {tr('有效期至 ','Expires ')}{new Date(job.expires*1000).toLocaleTimeString(locale)}</small>}
      {job.prompt&&<>
        <div className="noteActions"><button onClick={()=>copy(job.prompt!)}>{tr('重新复制','Copy again')}</button>
          <button className="muted" onClick={()=>run('github_cancel')}>{tr('取消指令','Cancel request')}</button></div>
        <details open={manual}><summary>{tr('查看完整指令','View full request')}</summary>
          <textarea name="githubPrompt" readOnly rows={7} value={job.prompt} onFocus={e=>e.target.select()}/>
        </details>
      </>}
      {job.versions&&job.repo===repo&&(job.versions.length?<div className="noteActions">
        <select name="githubRevision" aria-label={tr('历史版本','Revision')} value={commit} onChange={e=>pick(e.target.value)}>
          <option value="">{tr('选择历史版本','Select revision')}</option>
          {job.versions.map(r=><option key={r.commit} value={r.commit}>{new Date(r.date).toLocaleString(locale)} · {r.commit.slice(0,10)}</option>)}
        </select>
        <button disabled={!commit} onClick={()=>run('github_pull',commit)}>{tr('复制恢复指令','Copy restore request')}</button>
      </div>:<p>{tr('没有历史版本。','No revisions found.')}</p>)}
    </div>}
    {error&&<p role="alert">{error}</p>}
    <p>{tr('指令有效期 30 分钟，不含名片正文。首次登录请本人在 GitHub 官网完成验证和授权，切勿将密码、验证码或令牌发给 Agent。','Requests expire after 30 minutes and exclude card text. Authorize on GitHub yourself. Never send codes, passwords or tokens to an agent.')}</p>
  </article>
}
