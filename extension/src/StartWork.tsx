import {useRef,useState} from 'react'
import type {Send} from './Coach'
import {signed} from './Reports'
import './startWork.css'

export type Entry={version:string,local:boolean,external:boolean}
const issues={
  invalid:'请使用已存在的本机项目目录。不能选择整个磁盘、网络位置、链接或包含上级跳转的路径。',
  local:'这个目录属于 AHP。请返回选择「AHP 项目」。',
  excluded:'这个项目已排除。此处不会更改排除设置，可在「授权与数据」核对。',
  paused:'跨项目接入已暂停。可在「授权与数据」核对。',
  failed:'无法确认范围。请刷新进度，检查本机服务和项目授权后重试。'
}
type Preview={status:'ok',project:string,label:string,root:string,plan:string}|{status:keyof typeof issues}
type Props={send:Send,version:string,quick?:boolean,back:()=>void,started?:(id:string)=>void}

export function DirectoryTrial({version,quick=false,send,back,started}:Props){
  const [path,edit]=useState('')
  const [result,show]=useState<Preview>()
  const [waiting,set]=useState(false)
  const seq=useRef(0)
  const raw=path.trim().replace(/^"([^"]+)"$/,'$1')
  const tooLong=Array.from(raw).length>220
  const inspect=async()=>{
    const ticket=++seq.current
    set(true)
    show(undefined)
    try{
      const r=await signed<Preview>('coach',JSON.stringify({action:'first_preview',nonce:crypto.randomUUID(),plan:version,value:raw}))
      if(seq.current===ticket)show(r)
    }catch{if(seq.current===ticket)show({status:'failed'})}
    finally{if(seq.current===ticket)set(false)}
  }
  const start=async()=>{
    if(result?.status!=='ok')return
    const ok=await send(quick?'first_quick_directory':'first_directory',{plan:result.plan,task:result.project,value:raw})
    if(ok)started?.(result.project)
    else show({status:'failed'})
  }
  return <div className="dir25">
    <label>本机项目目录
      <input type="text" autoComplete="off" spellCheck={false} value={path} aria-invalid={tooLong}
        placeholder="粘贴 Codex 项目的完整目录" onChange={e=>{
          ++seq.current
          edit(e.target.value)
          set(false)
          show(undefined)
        }}/>
    </label>
    {!result||result.status!=='ok'?<>
      <p>点击核对后，本机服务只检查目录和 Git 根目录标记。核对不会保存路径、读取项目内容或授权试用。</p>
      {result&&<p role="alert">{issues[result.status]}</p>}
      {tooLong&&<p role="alert">目录超过 220 个字符。请直接粘贴较短的项目根目录。</p>}
      <button disabled={!raw||waiting||tooLong} onClick={inspect}>{waiting?'正在核对…':'核对项目范围'}</button>
    </>:<>
      <div className="verified25" role="status">
        <b>将匹配以下项目</b><bdi dir="ltr">{result.root}</bdi>
        <small>Git 仓库按根目录匹配，其他项目按工作目录匹配。请先确认以上范围。</small>
      </div>
      <p>确认后在本机项目列表保留目录名和项目代号，停止试用后仍可选择。完整路径不写入 AHP 数据库。</p>
      <p>仅限首个成功授权的会话。需自行核对 Codex 用户级启动钩子的信任状态，再新建或恢复会话。</p>
      <button onClick={start}>{quick?'同意启用教练并在此项目试用一项任务':'授权在此项目试用一项任务'}</button>
    </>}
    <button className="muted" onClick={back}>返回项目选择</button>
  </div>
}

export function StartWork({entry,send}:{entry:Entry,send:Send}){
  const [other,choose]=useState(!entry.local&&entry.external)
  return <section className="start25" aria-label="开始第一项工作">
    <div className="row25"><b>让 AHP 陪你完成一项工作</b><span>接入后试用 24 小时</span></div>
    <p>只接收所选项目下一项任务的类别、步骤、时间和必要标识。交付时最多给一条核验建议。草稿由你验收，可随时停止。</p>
    <div className="privacy25">不读取聊天正文，不开启持续伴随或历史同步。试用结束后本机教练保持开启。</div>
    {other?<DirectoryTrial quick version={entry.version} send={send} back={()=>choose(false)}/>:<>
      {entry.external?<button onClick={()=>choose(true)}>改用其他本机项目</button>:<p>跨项目接入已暂停。</p>}
      {entry.local?<><p>要在 <b>AHP 项目</b> 自身试用？先创建的草稿占用这次名额。</p>
        <button className="muted" onClick={()=>send('first_quick',{plan:entry.version,value:'enable-one-task-24h'})}>同意启用教练并试用一项任务</button></>:
        <p>AHP 项目已排除。这里不会改变原有设置。</p>}
    </>}
    <p>先检查接入配置，缺少组件时不会授权。请在 24 小时内接入，超时可重新授权。</p>
  </section>
}
