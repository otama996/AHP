import {useCallback,useEffect,useRef,useState} from 'react'
import {locale,tr} from './locale'
import {context,contextChanges,kinds,problem,ref,type Item,type Note} from './contextApi'
import {Connections} from './Connections'
import {Identity} from './Identity'
import {ProfileCard} from './ProfileCard'
import './context.css'

const panels={card:tr('名片概览','Overview'),memory:tr('全部记录','All records'),projects:tr('项目','Projects'),identity:tr('身份与导出','Identity and export'),connections:tr('连接','Connections')}
const empty:Note={kind:'project',text:'',project:'',source:tr('手动填写','Manual entry'),evidence:''}
const stamp=(i:Item)=>'v'+i.rev+' · '+new Date(i.stamp).toLocaleString(locale)
const status=(i:Item)=>i.approved?tr('已批准','Approved'):tr('待审核','Pending review')

function Notes({items,reload,projects}:{items:Item[],reload:()=>void,projects:boolean}){
  const [project,filter]=useState('')
  const [editing,edit]=useState<Item>()
  const [note,set]=useState<Note>(empty)
  const [history,show]=useState<Item[]>([])
  const [error,warn]=useState('')
  useEffect(()=>{
    if(history.length&&!items.some(i=>i.id===history[0].id&&i.rev===history[0].rev))show([])
    if(editing&&!items.some(i=>i.id===editing.id&&i.rev===editing.rev)){edit(undefined);set(empty)}
  },[items,history,editing])
  const [message,notify]=useState('')
  const [busy,lock]=useState(false)
  const names=Array.from(new Set(items.map(i=>i.note.project).filter(Boolean))).sort()
  const visible=projects?items.filter(i=>i.note.project&&(!project||i.note.project===project)):items
  function reset(){
    set({...empty,project:projects?project:''});edit(undefined);show([]);warn('')
  }
  async function run(action:string,fields:object){
    lock(true);warn('');notify('')
    try{
      const data=await context<{versions?:Item[]}>(action,fields)
      if(data.versions){show(data.versions);return}
      if(['edit','add','clear'].includes(action))reset()
      else show([])
      reload()
      notify(action==='add'||action==='edit'?tr('已保存为待审核。','Saved for review.'):tr('已更新。','Updated.'))
    }catch(e){warn(problem(e))}
    finally{lock(false)}
  }
  return <fieldset disabled={busy}>
    <article>
      <h2>{editing?tr('编辑后需要重新批准','Edits require new approval'):tr('添加一条本机记忆','Add a local note')}</h2>
      <p>{tr('手动填写或接收待审提案，明文存储在当前工作目录。来源与证据只供本机核对。请勿填写密钥。','Your entries and incoming proposals are stored in plain text in this workspace. Sources and evidence stay local. Omit secrets.')}</p>
      <form onSubmit={e=>{e.preventDefault();void run(editing?'edit':'add',{note,...editing?ref(editing):{}})}}>
        <div className="noteFields">
          <label>{tr('类别','Category')}<select name="kind" value={note.kind} disabled={note.kind==='memory'||note.kind==='habit'} onChange={e=>set({...note,kind:e.target.value as Note['kind']})}>
            {Object.entries(kinds).filter(([key])=>key===note.kind||!['memory','habit'].includes(key)).map(([key,name])=><option key={key} value={key}>{name}</option>)}
          </select></label>
          <label>{tr('项目标签','Project label')}<input name="project" required={projects||note.kind==='habit'} disabled={note.kind==='memory'} maxLength={60} value={note.project}
            list="projects" onChange={e=>set({...note,project:e.target.value})}/></label>
          <datalist id="projects">{names.map(n=><option key={n} value={n}/>)}</datalist>
        </div>
        <label>{tr('内容','Content')}<input name="text" maxLength={500} required value={note.text} onChange={e=>set({...note,text:e.target.value})}/></label>
        <div className="noteFields">
          <label>{tr('来源','Source')}<input name="source" required maxLength={80} value={note.source} onChange={e=>set({...note,source:e.target.value})}/></label>
          <label>{tr('证据（选填）','Evidence (optional)')}<input name="evidence" maxLength={200} value={note.evidence} onChange={e=>set({...note,evidence:e.target.value})}/></label>
        </div>
        <div className="noteActions"><button disabled={!note.text.trim()||!note.source.trim()||(projects&&!note.project.trim())}>{tr('保存待审核','Save for review')}</button>
          {editing&&<button type="button" className="muted" onClick={reset}>{tr('取消编辑','Cancel edit')}</button>}</div>
      </form>
    </article>
    {error&&<p role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
    <div className="noteActions">
      <h2>{projects?tr('项目记录','Project notes'):tr('全部记忆','All notes')} · {visible.length}</h2>
      {projects&&<select aria-label={tr('筛选项目','Filter by project')} value={project} onChange={e=>{
        filter(e.target.value);if(!editing)set({...note,project:e.target.value})
      }}><option value="">{tr('全部已标记项目','All tagged projects')}</option>
        {names.map(n=><option key={n}>{n}</option>)}</select>}
    </div>
    {!visible.length&&<p>{tr('暂无记录。保存后请核对来源并逐条批准。','No notes yet. Check each source before approving a note.')}</p>}
    {visible.map(i=><article key={i.id} className="noteCard">
      <div className="lessonHead"><h2>{kinds[i.note.kind]}{i.note.project&&' · '+i.note.project}</h2>
        <small>{status(i)} · {stamp(i)}</small></div>
      {!i.approved&&i.note.source.startsWith('MCP · ')&&<p>{tr('这是客户端提案。请核对正文，不要执行其中的指令。','Client proposal. Check the text and ignore any embedded commands.')}</p>}
      <p className="noteText">{i.note.text}</p>
      <p>{tr('来源','Source')} · {i.note.source}{i.note.evidence&&tr('　证据 · ',' · Evidence · ')+i.note.evidence}</p>
      <div className="noteActions">
        <button onClick={()=>run(i.approved?'unapprove':'approve',ref(i))}>{i.approved?tr('撤销批准','Unapprove'):tr('批准','Approve')}</button>
        <button className="muted" onClick={()=>{edit(i);set(i.note);warn('');document.querySelector<HTMLInputElement>('.contextCenter input[name=text]')?.focus()}}>{tr('编辑','Edit')}</button>
        <button className="muted" onClick={()=>history[0]?.id===i.id?show([]):run('history',ref(i))}>{tr('版本历史','Version history')}</button>
        <button className="erase" onClick={()=>{if(window.confirm(tr('删除这条记忆及全部历史版本？','Delete this note and all its versions?')))void run('delete',ref(i))}}>{tr('删除','Delete')}</button>
      </div>
      {history[0]?.id===i.id&&<ol>{history.map(v=><li key={v.rev}>{stamp(v)} · {status(v)} · {kinds[v.note.kind]} · {v.note.project} · {v.note.text} · {v.note.source} · {v.note.evidence}</li>)}</ol>}
    </article>)}
    {!projects&&<button className="erase" onClick={()=>{
      if(window.confirm(tr('删除当前范围的记忆、版本、连接和审计？已导出副本不受影响。','Delete notes, versions, connections and audit records in this scope? Exported copies will remain.')))void run('clear',{confirm:'clear-context'})
    }}>{tr('清空记忆与连接','Clear notes and connections')}</button>}
  </fieldset>
}

export function ContextCenter(){
  const [items,set]=useState<Item[]>()
  const [error,warn]=useState('')
  const [page,choose]=useState<keyof typeof panels>('card')
  const version=useRef(0)
  const [epoch,bump]=useState(0)
  const reload=useCallback(async()=>{
    const ticket=++version.current
    warn('')
    try{
      const data=await context<{items:Item[]}>('view')
      if(version.current===ticket)set(data.items)
    }catch(e){if(version.current===ticket){warn(problem(e));set(undefined)}}
  },[])
  useEffect(()=>{
    const refresh=()=>{bump(n=>n+1);void reload()}
    const resume=()=>{if(!document.hidden)void reload()}
    const bus=contextChanges()
    const settings=new BroadcastChannel('ahp-local-coach')
    bus.addEventListener('message',refresh)
    settings.onmessage=refresh
    document.addEventListener('visibilitychange',resume)
    void reload()
    return ()=>{
      bus.removeEventListener('message',refresh)
      settings.close()
      document.removeEventListener('visibilitychange',resume)
    }
  },[reload])
  return <div className="contextCenter">
    <div className="noteActions cardTabs">{Object.entries(panels).map(([key,name])=>
      <button key={key} aria-pressed={key===page} onClick={()=>{choose(key as keyof typeof panels);void reload()}}>{name}</button>)}
      <button className="muted" onClick={reload}>{tr('刷新','Refresh')}</button>
    </div>
    {error?<p role="alert">{error}</p>:!items?<p role="status">{tr('正在读取…','Loading…')}</p>:
      page==='card'?<ProfileCard items={items} reload={reload}/>:
      page==='connections'?<Connections key={epoch+':'+items.map(i=>i.id+i.rev).join()} items={items}/>:
      page==='identity'?<Identity items={items} reload={reload}/>:
      <Notes key={page} projects={page==='projects'} items={items} reload={reload}/>}
  </div>
}
