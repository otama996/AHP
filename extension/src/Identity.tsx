import {useEffect,useState} from 'react'
import {tr} from './locale'
import {context,kinds,problem,ref,type Item} from './contextApi'
import {desktop,exportIdentity} from './desktop'
import {GitHubSync} from './GitHubSync'

type Artifact={name:string,text:string,digest:string}
export function Selection({items,selected,onChange}:{items:Item[],selected:Item[],onChange:(next:Item[])=>void}){
  const choices=items.filter(i=>i.approved)
  return <div className="noteChoices">
    <h2>{tr('选择已批准的版本','Choose approved versions')} · {selected.length} / 24</h2>
    {!choices.length&&<p>{tr('请先在「名片概览」或「全部记录」中批准所需内容。','Approve entries in Overview or All records first.')}</p>}
    {choices.map(item=>{
      const checked=selected.some(i=>i.id===item.id&&i.rev===item.rev)
      return <label key={item.id}>
        <input type="checkbox" checked={checked} disabled={!checked&&selected.length>=24}
          onChange={()=>onChange(checked?selected.filter(i=>i.id!==item.id):[...selected,item])}/>
        <span>{kinds[item.note.kind]} · {item.note.project||'—'} · v{item.rev}<br/>{item.note.text}</span>
      </label>
    })}
  </div>
}

async function download(a:Artifact){
  if(desktop)return exportIdentity(a.name,a.text)
  const link=document.createElement('a')
  const type=a.name.endsWith('.json')?'application/json':'text/markdown'
  link.href=URL.createObjectURL(new Blob([a.text],{type:type+';charset=utf-8'}))
  link.download=a.name
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
  return true
}

export function Identity({items,reload}:{items:Item[],reload:()=>Promise<void>}){
  const [selected,choose]=useState<Item[]>([])
  const [format,select]=useState('json')
  const [artifact,set]=useState<Artifact>()
  const [checked,review]=useState(false)
  const [busy,lock]=useState(false)
  const [message,notify]=useState('')
  const [error,warn]=useState('')
  function reset(){set(undefined);review(false);notify('');warn('')}
  const versions=items.map(i=>i.id+i.rev).join()
  useEffect(()=>{
    reset()
    choose(previous=>previous.filter(i=>items.some(x=>x.id===i.id&&x.rev===i.rev&&x.approved)))
  },[versions])
  async function run(action:'preview'|'export'){
    if(action!=='preview'&&(!checked||!artifact))return
    lock(true);notify('');warn('')
    const fields={format,selected:selected.map(ref)}
    try{
      if(action==='preview'){
        review(false)
        set(await context<Artifact>('preview',fields))
        return
      }
      const payload={...fields,reviewed:artifact!.digest}
      const result=await context<Artifact>('export',payload)
      if(result.digest!==artifact!.digest||result.text!==artifact!.text||result.name!==artifact!.name)throw Error('stale')
      if(format==='chatgpt'){
        await navigator.clipboard.writeText(result.text)
        notify(tr('已复制，请自行粘贴到 ChatGPT。','Copied. Paste it into ChatGPT when ready.'))
      }else if(await download(result))notify(tr('已发起本地保存。','Local save requested.'))
    }catch(e){review(false);warn(problem(e))}
    finally{lock(false)}
  }
  return <fieldset disabled={busy}>
    <article>
      <h2>{tr('可移植 AI 身份档案','Portable AI identity')}</h2>
      <p>{tr('仅导出所选记录的类别、项目和正文。来源与证据留在本机。同步到 GitHub 时请选择 JSON。','Export selected categories, projects and text only. Sources and evidence stay local. Use JSON to sync with GitHub.')}</p>
      <Selection items={items} selected={selected} onChange={s=>{reset();choose(s)}}/>
      <label>{tr('导出格式','Output format')}<select name="format" value={format} onChange={e=>{reset();select(e.target.value)}}>
        <option value="json">JSON</option><option value="markdown">Markdown</option>
        {['AGENTS.md','CLAUDE.md','GEMINI.md'].map(name=><option key={name}>{name}</option>)}
        <option value="chatgpt">{tr('ChatGPT · 复制上下文','ChatGPT · Copy context')}</option>
      </select></label>
      <div><button disabled={!selected.length} onClick={()=>run('preview')}>{tr('生成预览','Preview')}</button></div>
    </article>
    {artifact&&<article>
      <h2>{artifact.name}</h2>
      <p>{tr('仔细检查隐私和指令。剪贴板、下载和其他应用中的副本无法撤回。不会自动写入项目或发送给 AI。','Review privacy and instructions carefully. Clipboard, downloads and other apps may retain copies. Nothing is automatically sent to an AI or installed in a project.')}</p>
      <textarea aria-label={tr('完整预览','Full preview')} readOnly rows={12} value={artifact.text}/>
      <label><input type="checkbox" checked={checked} onChange={e=>review(e.target.checked)}/> {tr('我已审核以上完整内容','I reviewed the entire preview')}</label>
      <div className="noteActions">
        <button disabled={!checked} onClick={()=>run('export')}>{format==='chatgpt'?tr('一键复制给 ChatGPT','Copy for ChatGPT'):tr('保存到本机','Save locally')}</button>
      </div>
    </article>}
    {message&&<p role="status">{message}</p>}{error&&<p role="alert">{error}</p>}
    <GitHubSync reload={reload} lock={lock} selected={selected.map(ref)}
      reviewed={format==='json'&&checked?artifact?.digest:undefined}/>
  </fieldset>
}
