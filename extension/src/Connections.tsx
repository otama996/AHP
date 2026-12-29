import {useEffect,useState} from 'react'
import {locale,tr} from './locale'
import {context,kinds,problem,ref,type Item} from './contextApi'
import {Selection} from './Identity'
import {desktop,projectFolder} from './desktop'

type Grant={id:string,label:string,expires:number,propose:boolean,attempts:number,selected:{id:string,rev:number}[]}
type Event={client:string,stamp:number,action:string,result:string,count:number}
type Data={grants:Grant[],audit:Event[]}
const words:Record<string,string>={
  grant:tr('创建授权','Grant'),revoke:tr('撤销','Revoke'),read:tr('读取','Read'),propose:tr('提案','Proposal'),
  denied:tr('已拒绝','Denied'),ok:tr('成功','Allowed'),ignored:tr('已忽略','Ignored'),pending:tr('待审','Pending'),
  list:tr('发现工具','Discovery'),unknown:tr('未知操作','Unknown')
}
const date=(n:number)=>new Date(n*1000).toLocaleString(locale)
export function Connections({items}:{items:Item[]}){
  const [selected,choose]=useState<Item[]>([])
  const [label,name]=useState('')
  const [hours,duration]=useState(24)
  const [propose,allow]=useState(false)
  const [token,show]=useState('')
  const [visible,reveal]=useState(false)
  const [busy,lock]=useState(true)
  const [data,set]=useState<Data>()
  const [error,warn]=useState('')
  const [folder,setFolder]=useState('')
  useEffect(()=>{if(desktop)void projectFolder().then(setFolder).catch(()=>setFolder(''))},[])
  async function run(action:string,fields:object={}){
    lock(true);show('');reveal(false);warn('')
    try{
      const {grants,audit,token}=await context<Data&{token?:string}>(action,fields)
      set({grants,audit})
      if(token){show(token);choose([]);name('');allow(false)}
    }catch(e){warn(problem(e))}
    finally{lock(false)}
  }
  useEffect(()=>{void run('connections')},[])
  const matched=(g:Grant)=>items.filter(i=>i.approved&&g.selected.some(r=>r.id===i.id&&r.rev===i.rev))
  return <fieldset disabled={busy}>
    <article>
      <h2>{tr('本地 MCP 连接','Local MCP connections')}</h2>
      <p>{tr('授权仅限所选版本，修改、撤销批准或删除后将不再可读。客户端可能保留已读内容。每次只授权一个可信客户端。','Only selected versions are shared. Edits, unapproval and deletion block future reads. Clients may retain copies. Use a separate grant for each trusted client.')}</p>
      <Selection items={items} selected={selected} onChange={choose}/>
      <div className="noteFields">
        <label>{tr('客户端备注','Client label')}<input maxLength={40} name="client" value={label} onChange={e=>name(e.target.value)}/></label>
        <label>{tr('有效期','Duration')}<select value={hours} onChange={e=>duration(Number(e.target.value))}>
          {[1,24,168].map(n=><option key={n} value={n}>{n}{tr(' 小时',' hours')}</option>)}
        </select></label>
      </div>
      <label><input type="checkbox" name="propose" checked={propose} onChange={e=>allow(e.target.checked)}/>
        {tr('允许最多 8 次待审提案。请在「全部记录」中逐条核对。','Allow up to 8 proposals. Review each one under All records.')}</label>
      <div><button disabled={!selected.length||!label.trim()} onClick={()=>{
        if(window.confirm(tr('授权该客户端读取所选版本的类别、项目和正文？','Allow this client to read the selected categories, projects and text?')))
          void run('grant',{label,hours,propose,selected:selected.map(ref)})
      }}>{tr('创建本地授权','Create local grant')}</button></div>
      {token&&<div className="newToken">
        <p role="status">{tr('仅显示这一次。请安全保管，不要发给 AI 或写入项目文件。','Shown only once. Keep it private. Never send it in a prompt or store it in project files.')}</p>
        <label>{tr('连接令牌','Access token')}<input type={visible?'text':'password'} autoComplete="off" readOnly value={token} onFocus={e=>e.target.select()}/></label>
        <div className="noteActions">
          <button className="muted" onClick={()=>reveal(!visible)}>{visible?tr('隐藏','Hide'):tr('显示令牌','Reveal token')}</button>
          <button onClick={()=>show('')}>{tr('已保存，关闭','Done')}</button>
        </div>
      </div>}
      <details><summary>{tr('如何启动','How to launch')}</summary>
        <p>{tr('在可信客户端配置本机 stdio 启动命令。仅向该进程传入环境变量 AHP_MCP_TOKEN，退出或撤销即可停止共享。不会自动注册。','Configure a local stdio command in a trusted client. Provide AHP_MCP_TOKEN only to that process. Stop it or revoke access to end sharing. No automatic registration.')}</p>
        <code>{desktop?(folder?'"'+folder+'\\AHP.exe"':'AHP.exe')+' --ahp-cli context-mcp':'backend/.venv/Scripts/python.exe -B backend/context_mcp.py'}</code>
      </details>
    </article>
    {error&&<p role="alert">{error}</p>}
    <div className="noteActions"><h2>{tr('已创建的授权','Issued grants')}</h2>
      <button className="muted" onClick={()=>run('connections')}>{tr('刷新审计','Refresh audit')}</button></div>
    {data&&!data.grants.length&&<p>{tr('没有连接授权。','No grants issued.')}</p>}
    {data?.grants.map(g=><article key={g.id} className="grant">
      <div className="lessonHead"><h2>{g.label} · {g.id.slice(0,8)}</h2>
        <small>{g.expires*1000<=Date.now()?tr('已过期','Expired'):tr('到期','Expires')} · {date(g.expires)}</small></div>
      <p>{g.propose?tr('已用提案次数 ','Proposals used ')+g.attempts+' / 8':tr('只读','Read only')}</p>
      <details><summary>{tr('仍匹配的版本','Matching versions')} · {matched(g).length} / {g.selected.length}</summary>
        {matched(g).map(i=><p key={i.id}>{kinds[i.note.kind]} · v{i.rev} · {i.note.text}</p>)}
      </details>
      <div><button className="erase" onClick={()=>{
        if(window.confirm(tr('立即撤销此授权？客户端已保存的副本不受影响。','Revoke now? Existing client copies will remain.')))void run('revoke',{id:g.id})
      }}>{tr('撤销连接','Revoke connection')}</button></div>
    </article>)}
    {data&&<article><h2>{tr('最近 100 条审计记录','Last 100 audit events')}</h2>
      <p>{tr('只记录时间、连接编号、操作、结果和数量。','Only time, grant ID, action, outcome and count are recorded.')}</p>
      <ol className="auditLog">{data.audit.map((e,i)=><li key={i}>{date(e.stamp)} · {e.client.slice(0,8)} · {words[e.action]} · {words[e.result]} · {e.count}</li>)}</ol>
    </article>}
  </fieldset>
}
