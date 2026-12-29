import {useEffect,useState} from 'react'
import {context,kinds,problem,ref,type Item} from './contextApi'
import {desktop} from './desktop'
import {en,tr} from './locale'
import {signed} from './Reports'

const fields={
  profile:tr('例如，独立开发者，主要做桌面应用','e.g. Independent desktop app developer'),
  stack:tr('例如，熟悉 Python、React，正在学 Rust','e.g. Proficient in Python and React, learning Rust'),
  preference:tr('例如，先看可运行的原型，再完善细节','e.g. Start with a working prototype'),
  collaboration:tr('例如，先说结论，遇到分歧列出取舍','e.g. Lead with the conclusion and explain trade-offs')
}
type Field=keyof typeof fields
type Change={kind:Field,text:string,previous?:ReturnType<typeof ref>}
type Props={items:Item[],reload:()=>Promise<void>}
const keys=Object.keys(fields) as Field[]

function PersonalFields({items,reload}:Props){
  const [draft,edit]=useState<Partial<Record<Field,Change>>>({})
  const [busy,lock]=useState(false)
  const [error,warn]=useState('')
  const [saved,notify]=useState(false)
  const changes=Object.values(draft)
  async function save(item?:Item){
    lock(true);warn('');notify(false)
    try{
      if(item)await context(item.approved?'unapprove':'approve',ref(item))
      else{
        await context('card',{changes})
        edit({});notify(true)
      }
      await reload()
    }catch(e){warn(problem(e))}
    finally{lock(false)}
  }
  return <article>
    <div className="lessonHead"><h2>{tr('个人资料','Personal details')}</h2><small>{tr('本人填写','Written by you')}</small></div>
    <p>{tr('资料保存在本机，批准后可导出或授权给 AI。','Details stay local. Approve entries before exporting or sharing with AI.')}</p>
    <form onSubmit={e=>{e.preventDefault();void save()}}>
      <fieldset disabled={busy}>
        {keys.map(kind=>{
          const current=items.find(i=>i.note.kind===kind&&!i.note.project&&!i.note.source.startsWith('MCP · ')
            &&(i.approved||!i.note.source.startsWith('GitHub · ')))
          const initial=current?.note.text??''
          const change=draft[kind]
          return <div key={kind}>
            <div className="lessonHead">
              <label htmlFor={'card-'+kind}>{kinds[kind]}</label>
              {change?<small>{tr('未保存','Unsaved')}</small>:current&&<button type="button" className="muted" onClick={()=>save(current)}>
                {current.approved?tr('已批准 · 撤销','Approved · Undo'):tr('待审核 · 批准','Pending · Approve')}
              </button>}
            </div>
            <input name={kind} id={'card-'+kind} maxLength={500} autoComplete="off" value={change?.text??initial}
              placeholder={fields[kind]} onChange={e=>{
                const text=e.target.value
                const next={...draft}
                if(text===initial)delete next[kind]
                else next[kind]={kind,text,previous:change?change.previous:current&&ref(current)}
                edit(next);warn('');notify(false)
              }}/>
          </div>
        })}
        <div className="noteActions">
          <button disabled={!changes.length||changes.some(c=>!c.text.trim())}>{tr('保存资料','Save details')}</button>
          {!!changes.length&&<button className="muted" type="button" onClick={()=>{edit({});warn('')}}>{tr('取消修改','Discard changes')}</button>}
          {saved&&<small role="status">{tr('已保存，请逐项批准。','Saved. Approve each entry above.')}</small>}
        </div>
        {changes.some(c=>!c.text.trim())&&<p>{tr('如需删除，请到「全部记录」中操作。','Delete entries under All records.')}</p>}
        {error&&<p role="alert">{error}</p>}
      </fieldset>
    </form>
  </article>
}

const messages={
  idle:'',
  waiting:tr('请在要总结的 Codex 对话里原样发送，保持 AHP 打开。','Send unchanged in the chosen Codex chat and keep AHP open.'),
  reading:tr('正在等待 Codex 完成总结…','Waiting for Codex to finish…'),
  saved:tr('新总结已存为待审核，请逐条核对。','New summaries are pending your review.'),
  duplicate:tr('这些内容已在名片中，没有重复添加。','These entries are already on your card.'),
  empty:tr('本次对话没有足够的依据生成总结。','This conversation lacks evidence for a summary.'),
  expired:tr('等待已超时，请重新复制指令。','Request expired. Copy a new request.'),
  oversized:tr('回复过长，未保存。请重新发送新指令。','Reply too large. Nothing saved. Copy a new request.'),
  interrupted:tr('Codex 回复中断，请重新发送新指令。','Codex stopped. Copy and send a new request.'),
  invalid:problem(Error('invalid')),
  full:problem(Error('full')),
  rejected:tr('无法保存总结，请重试。','Cannot save summaries. Try again.'),
  unavailable:tr('无法匹配本机回复，可手动粘贴 JSON。','Cannot match a local reply. Paste the JSON manually.')
}
type Result={status:keyof typeof messages,prompt?:string}
const inbox=(action:string)=>signed<Result>('card-summary',JSON.stringify({action,...action==='begin'?{english:en}:{}}))

function Summarize({reload}:Pick<Props,'reload'>){
  const [status,update]=useState<Result['status']>('idle')
  const [prompt,show]=useState('')
  const [manual,expand]=useState(false)
  const [copied,markCopied]=useState(false)
  const [busy,lock]=useState(false)
  const [reply,set]=useState('')
  const [error,warn]=useState('')
  const pending=status==='waiting'||status==='reading'
  useEffect(()=>{
    if(!desktop||busy)return
    let active=true,timer:number|undefined
    async function check(){
      try{
        const result=await inbox('status')
        if(!active||result.status==='idle')return
        update(result.status)
        show(result.prompt||'')
        if(result.status==='saved')await reload()
        if(result.status==='waiting'||result.status==='reading')timer=window.setTimeout(check,2000)
      }catch{if(active)update('unavailable')}
    }
    void check()
    return ()=>{active=false;window.clearTimeout(timer)}
  },[reload,busy])
  async function run(action:'begin'|'cancel'|'import'){
    lock(true);warn('');expand(false);markCopied(false)
    try{
      if(action==='begin'){
        const result=desktop?await inbox('begin'):await context<Result>('summary_prompt',{english:en})
        show(result.prompt||'')
        update(desktop?result.status:'idle')
        if(result.prompt){
          try{await navigator.clipboard.writeText(result.prompt);markCopied(true)}
          catch{expand(true)}
        }
      }else{
        if(desktop)await inbox('cancel')
        update('idle')
        if(action==='import'){
          const result=await context<Result>('summary',{reply})
          update(result.status);set('');await reload()
        }
        show('')
      }
    }catch(e){warn(problem(e))}
    finally{lock(false)}
  }
  return <fieldset disabled={busy} className="summaryRequest">
    <p>{desktop?tr('在选定的 Codex 对话里发送指令。复制后 30 分钟内，AHP 会匹配该指令的最终回复，保存为待审记录。','Send the request in a Codex chat. For 30 minutes AHP can match its final reply and save it for review.'):
      tr('将指令发到要总结的 AI 对话，再把 JSON 回复粘贴到这里。','Send the request in the chosen AI chat, then paste its JSON reply here.')}</p>
    <div className="noteActions">
      {pending?<button className="muted" onClick={()=>run('cancel')}>{tr('取消等待','Cancel request')}</button>:
        <button onClick={()=>run('begin')}>{tr('复制总结指令','Copy summary request')}</button>}
      {prompt&&copied&&<small role="status">{tr('已复制','Copied')}</small>}
    </div>
    {error?<p role="alert">{error}</p>:manual?<p role="status">{tr('请手动复制下方指令。','Copy the request below manually.')}</p>:
      messages[status]&&<p role="status">{messages[status]}</p>}
    {prompt&&<details open={manual}><summary>{tr('查看总结指令','View request')}</summary>
      <textarea rows={5} readOnly aria-label={tr('总结指令','Summary request')} value={prompt} onFocus={e=>e.target.select()}/>
    </details>}
    <details open={!desktop}>
      <summary>{tr('手动导入 AI 回复','Import AI reply manually')}</summary>
      <textarea name="reply" aria-label={tr('AI 回复','AI reply')} rows={3} maxLength={4096} placeholder={tr('粘贴完整 JSON 回复','Paste the full JSON reply')} value={reply} onChange={e=>set(e.target.value)}/>
      <button className="muted" disabled={!reply.trim()} onClick={()=>run('import')}>{tr('导入待审核','Import for review')}</button>
    </details>
  </fieldset>
}

function Summaries({items,reload}:Props){
  const [busy,lock]=useState(false)
  const [error,warn]=useState('')
  async function change(item:Item,remove=false){
    if(remove&&!window.confirm(tr('删除这条总结及其全部版本？','Delete this summary and all versions?')))return
    lock(true);warn('')
    try{await context(remove?'delete':item.approved?'unapprove':'approve',ref(item));await reload()}
    catch(e){warn(problem(e))}
    finally{lock(false)}
  }
  return <article>
    <div className="lessonHead"><h2>{tr('AI 总结','AI summaries')}</h2><small>{tr('由你审核','Reviewed by you')}</small></div>
    {(['memory','habit'] as const).map(kind=>{
      const list=items.filter(i=>i.note.kind===kind)
      return <div className="cardGroup" key={kind}>
        <h3>{kinds[kind]} <small>{list.length}</small></h3>
        {!list.length&&<p>{kind==='memory'?tr('AI 会从对话中提炼跨项目长期有效的事实与决定。','AI collects lasting facts and decisions that apply across projects.'):
          tr('AI 会按项目归纳你反复采用或明确约定的做法。','AI groups recurring practices and explicit agreements by project.')}</p>}
        {list.map(i=><div className="summaryRow" key={i.id}>
          <p className="noteText">{i.note.project&&<b>{i.note.project} · </b>}{i.note.text}</p>
          <div className="noteActions">
            <small>{i.note.source} · {i.approved?tr('已批准','Approved'):tr('待审核','Pending')}</small>
            <button className="muted" disabled={busy} onClick={()=>change(i)}>{i.approved?tr('撤销批准','Unapprove'):tr('批准','Approve')}</button>
            <button className="erase" disabled={busy} onClick={()=>change(i,true)}>{tr('删除','Delete')}</button>
          </div>
        </div>)}
      </div>
    })}
    {error&&<p role="alert">{error}</p>}
    <Summarize reload={reload}/>
  </article>
}

export function ProfileCard(props:Props){
  return <div className="profileCard">
    <PersonalFields {...props}/>
    <Summaries {...props}/>
  </div>
}
