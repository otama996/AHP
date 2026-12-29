import {useEffect,useRef,useState} from 'react'
import {signed} from './Reports'
import './runtimeStatus.css'
import type {FirstWorkState} from './FirstWork'
import {WorkCheck,type CheckWindow} from './WorkCheck'

const files={ok:'匹配',missing:'缺少',changed:'需核对',disabled:'已停用',unknown:'无法核实'}
type FileState=keyof typeof files
type Installation={server:FileState,hook:FileState,skill:FileState,manifest?:FileState,checks?:FileState,activity?:FileState,tools:number|null}
type LocalActivity=Record<'command'|'edit'|'both'|'open'|'withStep'|'withoutStep',number>
type Turns=Record<'open'|'none'|'ready'|'started'|'tested'|'delivered'|'other',number>
type PendingHooks=Record<'waiting'|'stopOnly'|'unidentified'|'withDraft',number>
type ToolActivity={recovered:Turns,unpaired:Turns}
type Coverage=Record<'withDraft'|'started'|'tested'|'delivered'|'other'|'invalid',number>
type Registration={project:Installation,user:Installation}
type History={status:'ok'|'running'|'failed'|'unconfirmed'|'unknown',started:string,finished:string|null,
  progress:{phase:'listing'|'scanning'|'saving',done:number,total:number,at:string}|null,
  messages:number,projects:number,threads:number,archived:number,filtered:number,assistant:number,withText:number,
  excludedMessages:number,last:{new:number,edited:number,removed:number,unchanged:number,overlap:number,excluded:number}}
type Access={first:FirstWorkState['phase'],firstExternal:boolean,dialogue:'off'|'guide'|'track',share:number,preferences:boolean,projectAuto:boolean,globalLive:boolean,
  sessions:number,linked:number,excluded:number,companion:boolean,muted:boolean,assessment:boolean,turns?:Turns|null,coverage?:Coverage|null,
  pendingHooks?:PendingHooks|null,toolActivity?:ToolActivity|null,localActivity?:LocalActivity|null,
  drafts:number,promoted:number,approved:number,lastDraft:string|null,memory:boolean,activity:boolean,
  scene:boolean,quiet:boolean,offered:number,tracking:boolean,tracked:number,check?:CheckWindow|null}
type Snapshot={version:1,at:string,worker:boolean,database:'absent'|'ok'|'unavailable',
  registration:Registration|null,sync:number,paused:boolean,history:History|null,coach:Access|null}
type Check={at:string,registration:Registration}
const sameConfig=(a:Installation,b:Installation)=>a.server===b.server&&a.hook===b.hook&&a.skill===b.skill&&a.manifest===b.manifest&&a.checks===b.checks&&a.activity===b.activity
const settings='dashboard.html?workspace=1#settings'
const time=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false})
const on=(b:boolean)=>b?'已开启':'关闭'
const phases={listing:'列出可用对话',scanning:'检查增量',saving:'准备提交'}
const runs={ok:'上次完成',failed:'上次失败',running:'正在同步',unconfirmed:'运行状态待核实',unknown:'未知'}
const nums=new Intl.NumberFormat('zh-CN')

function Config({label,data,probe}:{label:string,data:Installation,probe?:Installation}){
  const tools=data.server==='ok'?probe?.tools:null
  return <div className="config19">
    <div className="line19"><b>{label}</b>
      <span className={tools?'good19':tools===0?'warn19':''}>{data.server!=='ok'?'跳过自检':tools===0?'检查未通过':tools?'列出 '+tools+' 个工具':'尚未自检'}</span>
    </div>
    <dl>{([['工具配置',data.server],['启动钩子',data.hook],['指导文件',data.skill],['安装清单',data.manifest],['请求与结束检查',data.checks],['命令与编辑检查',data.activity]] as const)
      .map(([name,status])=>status&&<div key={name}><dt>{name}</dt><dd className={status==='ok'?'':'warn19'}>{files[status]}</dd></div>)}</dl>
  </div>
}

function Sync({data:d}:{data:Snapshot}){
  const h=d.history,p=h?.progress
  return <article>
    <div className="line19"><h2>对话同步</h2><span>{d.paused?'全局暂停':d.sync===1?'自动 · 每 5 分钟':d.sync===2?'单次请求':'自动同步关闭'}</span></div>
    <p>后台线程{d.worker?'已启动':'未运行'}。{d.paused?'跨项目接入和同步暂停。':!d.sync?'未安排新的同步。':'仅在本机服务运行时执行。'}</p>
    {h?<><div className="sync19" role="status"><b>{runs[h.status]}</b>　{time(h.finished||h.started)}
      {p&&<div>{phases[p.phase]}　{p.total>0&&<>{p.done} / {p.total} 个会话<progress max={p.total} value={p.done}/></>}</div>}
      {h.status==='unconfirmed'&&<p>存在未完成的记录，当前服务未检测到匹配的同步任务。请稍后刷新。</p>}
      {h.status==='failed'&&<p>本轮未写入。请核对本机 Codex 历史、账号归属和排除设置。</p>}
      {h.status==='ok'&&<p>新增 {h.last.new} 条 · 更新 {h.last.edited} 条 · 移除 {h.last.removed} 条<br/>
        未变化 {h.last.unchanged} 个会话 · 排除 {h.last.excluded} 个 · 跨来源重复 {h.last.overlap} 个</p>}
    </div>
    <h3>已保存的本机副本</h3>
    <div className="stats19">{[[h.projects,'有文本的项目'],[h.threads,'对话总数'],[h.messages,'用户文本'],[h.filtered,'跳过的消息']].map(([v,label])=>
      <div key={label}><strong>{nums.format(Number(v))}</strong>{label}</div>)}</div>
    <p>其中 {h.archived} 个归档会话，{h.withText} 个会话含保留文本。助手消息仅计数，共 {nums.format(h.assistant)} 条。</p>
    {!!h.excludedMessages&&<p>已有 {h.excludedMessages} 条文本来自后来排除的项目。排除不会自动清除旧副本。</p>}
    <p>只反映本机已保存的范围，无法计算全部对话的覆盖率。同步不会自动改分。</p></>:<p>尚无同步记录。检查状态不会启动同步。</p>}
    <a href={settings}>管理同步与排除范围 →</a>
  </article>
}

function TurnCheck({counts:t,sessions,signals:s,tools}:{counts:Turns,sessions:number,signals?:PendingHooks|null,tools?:ToolActivity|null}){
  const observed=Object.values(t).reduce((total,n)=>total+n,0)
  const r=tools?.recovered
  const recovered=r?Object.values(r).reduce((sum,n)=>sum+n,0):0
  const unpaired=tools?Object.values(tools.unpaired).reduce((sum,n)=>sum+n,0):0
  const unknown=sessions-observed-recovered-(s?s.waiting+s.stopOnly+s.unidentified:0)
  const unmatched=s?s.waiting+s.stopOnly+s.unidentified:0
  const pending=t.ready+t.started+t.tested
  return <section className="turn29" aria-label="最近一轮核对">
    <div className="line19"><h3>最近一轮核对</h3><span>{observed?observed+' / '+sessions+' 个授权会话有请求记录':recovered?'已通过工具识别轮次':'暂无可核对的请求'}</span></div>
    {r&&recovered>0&&<section className="recovered31" aria-label="工具补记">
      <b>工具补记 · {recovered} 个会话</b>
      <p>未收到请求信号，已用实际工具调用识别轮次。只有同一轮的结束信号才能完成配对。</p>
      <div className="stats19">{([['未见结束',r.open],['仅查权限',r.ready],['开工或自测',r.started+r.tested],['已记交付',r.delivered]] as const)
        .map(([label,value])=><div key={label}><strong>{value}</strong>{label}</div>)}</div>
      {r.other>0&&<p>另有 {r.other} 轮以其他工作步骤结束。</p>}
      <a href="dashboard.html?workspace=1#tasks">核对工作记录 →</a>
    </section>}
    {unpaired>0&&<p>{unpaired} 个会话有工具调用，但没有可匹配的轮次标识。只核对草稿，不推断是否交付。</p>}
    {s&&unmatched>0&&<div className="gaps29">
      {s.stopOnly>0&&<p>请求检查点仅收到结束信号 · {s.stopOnly} 个会话。缺少对应请求，命令与编辑活动另行统计。</p>}
      {s.waiting>0&&<p>等待请求信号 · {s.waiting} 个会话。已收到启动授权。</p>}
      {s.unidentified>0&&<p>缺少轮次标识 · {s.unidentified} 个会话。无法配对请求与结束。</p>}
      {s.withDraft>0&&<p>其中 {s.withDraft} 个会话已有草稿，可以直接核对工作步骤，无需重复建单。</p>}
      {s.withDraft>0&&<a href="dashboard.html?workspace=1#tasks">查看任务清单 →</a>}
    </div>}
    {unknown>0&&<p>另有 {unknown} 个授权会话没有检查点数据。</p>}
    {observed>0&&recovered>0&&<h3>请求检查记录</h3>}
    {observed>0&&<><div className="stats19">{([['未见结束',t.open],['无任务动作',t.none],['待核对',pending],['已记交付',t.delivered]] as const)
      .map(([label,value])=><div key={label}><strong>{value}</strong>{label}</div>)}</div>
    {pending>0&&<div className="gaps29">
      {t.ready>0&&<p>仅检查建单权限 · {t.ready} 轮。若确有交付要求，请核对是否创建草稿。</p>}
      {t.started>0&&<p>仅记录开工 · {t.started} 轮。请核对后续工作是否仍在进行。</p>}
      {t.tested>0&&<p>已自测，未记录交付 · {t.tested} 轮。若已有成果，请对照原回复检查草稿。</p>}
      <a href="dashboard.html?workspace=1#tasks">核对伴随草稿 →</a>
    </div>}
    {t.other>0&&<p>另有 {t.other} 轮以其他任务步骤结束。</p>}
    <p>每个有效会话只看最近一次有记录的请求。未见结束可能仍在工作或未收到结束事件。普通问答可以没有任务动作。待核对不等于漏记，交付不代表本人验收。</p></>}
  </section>
}

function LocalWork({data:d,configured}:{data?:LocalActivity|null,configured:boolean}){
  const total=d?d.command+d.edit+d.both:0
  if(!d||!total)return configured?<section className="turn29" aria-label="命令与编辑活动">
    <div className="line19"><h3>命令与编辑活动</h3><span>等待活动记录</span></div>
    <p>本机配置已匹配。有效会话中尚未观察到命令或编辑活动，无法据此判断是否做过工作。</p>
  </section>:null
  return <section className="turn29" aria-label="命令与编辑活动">
    <div className="line19"><h3>命令与编辑活动</h3><span>{total} 个会话有活动记录</span></div>
    <p>每个授权会话只看最近记录到工具活动的一轮。仅命令 {d.command} 轮，仅编辑 {d.edit} 轮，两者都有 {d.both} 轮。</p>
    <div className="stats19">{([['未见结束',d.open],['已匹配步骤',d.withStep],['未匹配步骤',d.withoutStep]] as const)
      .map(([label,n])=><div key={label}><strong>{n}</strong>{label}</div>)}</div>
    {d.withoutStep>0&&<div className="gaps29"><p>这些轮次已结束，当前没有匹配的工作步骤。普通查询也会调用工具，先核对已有草稿。</p>
      <a href="dashboard.html?workspace=1#tasks">打开伴随草稿 →</a></div>}
    <p>命令失败也可能留下活动记录。活动本身不证明执行成功、交付或验收，不计入评分。</p>
  </section>
}

function CoverageCheck({c,installed}:{c:Access,installed:boolean}){
  const d=c.coverage
  if(!d)return null
  return <section className="turn29 coverage29" aria-label="草稿核对">
    <div className="line19"><h3>草稿核对</h3><span>{d.withDraft} / {c.sessions} 个有效会话关联了草稿</span></div>
    <p>按草稿当前修订轮次统计。一次会话可有多份草稿，已转入正式任务的草稿不在这里。</p>
    <div className="stats19">{([['仅开工',d.started],['自测待交付',d.tested],['已记交付',d.delivered],['其他进度',d.other]] as const)
      .map(([label,value])=><div key={label}><strong>{value}</strong>{label}</div>)}</div>
    {!!d.invalid&&<p className="warn19">另有 {d.invalid} 份草稿无法核实。</p>}
    {!!(d.started+d.tested)&&<div className="gaps29"><p>先确认这些工作是否还在进行。如果已有结果，请对照原回复核对缺少的步骤。自测不会自动算成交付。</p>
      <a href="dashboard.html?workspace=1#tasks">查看任务清单 →</a></div>}
    {installed&&!c.turns&&<p className="warn19">尚未收到请求检查记录。上方数字来自草稿。可在 Codex 核对两个检查点的信任状态，重新打开外部项目后再看。</p>}
  </section>
}

function Activity({c,paused,installed,configured}:{c:Access,paused:boolean,installed:boolean,configured:boolean}){
  const trial={off:'',waiting:'试用等待会话',ready:'试用等待任务',draft:'已有试用草稿',paused:'试用暂停',expired:'试用到期'}[c.first]
  const label=trial?trial:c.assessment?'测评期间暂停':!c.companion?'伴随关闭':paused?'跨项目暂停':!c.globalLive?'仅本项目获授权':
    c.linked?'有已关联的草稿':c.sessions?'有有效期内的授权':'等待会话授权'
  return <article>
    <div className="line19"><h2>工作伴随</h2><span>{label}</span></div>
    {trial&&<p>单项试用范围为{c.firstExternal?'一个外部项目':'AHP 项目'}。下方跨项目会话数和关联中草稿只统计持续伴随。<a href="dashboard.html?workspace=1#today">查看试用 →</a></p>}
    <div className="stats19"><div><strong>{c.sessions}</strong>跨项目会话授权</div><div><strong>{c.linked}</strong>关联中草稿</div>
      <div><strong>{c.drafts}</strong>全部待处理草稿</div><div><strong>{c.approved}</strong>已本人验收</div></div>
    <p>会话授权最多持续 24 小时，不代表窗口仍在线。共排除 {c.excluded} 个项目。{c.globalLive&&!paused&&!c.sessions?'请在 Codex 核对启动钩子信任，再新建或恢复项目会话。':''}</p>
    <CoverageCheck c={c} installed={installed}/>
    {c.globalLive&&c.companion&&!paused&&!c.assessment&&!trial&&c.sessions>0&&
      <LocalWork data={c.localActivity} configured={configured}/>}
    {c.turns&&<TurnCheck counts={c.turns} sessions={c.sessions} signals={c.pendingHooks} tools={c.toolActivity}/>}
    {c.drafts>0&&!c.approved&&!c.assessment&&<p>还没有本人验收的伴随任务，暂时无法判断返工是否减少。实际核验过结果后，可在<a href="dashboard.html?workspace=1#tasks">任务清单</a>确认。</p>}
    <p>伴随草稿累计转入 {c.promoted} 项。{c.lastDraft?'最近保留的伴随步骤发生于 '+time(c.lastDraft)+'。':'暂无保留的伴随步骤。'}</p>
    <dl>{[
      ['对话权限',{off:'关闭',guide:'仅建议',track:'建议与行为记录'}[c.dialogue]],
      ['本项目自动引导',on(c.projectAuto)],['持续创建任务草稿',on(c.companion)],['持续跨项目伴随',on(c.globalLive)],
      ['训练摘要权限',['不共享','只读','允许记录示例作答'][c.share]],['启动偏好提示授权',on(c.preferences)],
      ['长期记忆',on(c.memory)],['使用发言时间',on(c.activity)],
      ['情境式教练',!c.scene?'关闭':c.assessment?'测评中':c.muted?'静音':c.quiet?'暂停中':'已授权'],
      ['建议跟踪',on(c.tracking)]
    ].map(([name,value])=><div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
    {c.scene&&!c.assessment&&<p>近 28 天可见建议 {c.offered} 条，跟踪 {c.tracked} 条。工具返回记录无法证明实际采纳。</p>}
    <div className="line19"><a href="dashboard.html?workspace=1#tasks">核对任务 →</a><a href={settings}>授权与数据 →</a></div>
  </article>
}

export function RuntimeStatus(){
  const [data,save]=useState<Snapshot>()
  const [check,remember]=useState<Check>()
  const [failed,warn]=useState(false)
  const [busy,set]=useState(false)
  const pending=useRef(false)
  const windowData=data?.coach?.check
  const watching=windowData?.mode==='watch'?windowData.start:undefined
  async function refresh(test=false,since:string|null|undefined=watching){
    if(pending.current)return
    pending.current=true
    set(true)
    try{
      const observing=typeof since==='string'
      const r=await signed<Snapshot>('coach',JSON.stringify({action:test?'runtime_probe':observing?'runtime_watch':'runtime_status',
        value:observing?since:undefined,nonce:crypto.randomUUID()}))
      if(r.version!==1)throw Error()
      if(test&&r.registration)remember({at:r.at,registration:r.registration})
      else remember(prev=>prev&&r.registration&&sameConfig(prev.registration.project,r.registration.project)
        &&sameConfig(prev.registration.user,r.registration.user)?prev:undefined)
      save(r);warn(false)
    }catch{save(undefined);remember(undefined);warn(true)}
    finally{pending.current=false;set(false)}
  }
  useEffect(()=>{void refresh()},[])
  const scanning=data?.history?.status==='running'||data?.sync===2
  useEffect(()=>{
    const tick=()=>{if(!document.hidden)void refresh()}
    const timer=setInterval(tick,scanning?2500:watching?5000:20000)
    document.addEventListener('visibilitychange',tick)
    return ()=>{clearInterval(timer);document.removeEventListener('visibilitychange',tick)}
  },[scanning,watching])
  return <div className="runtime19">
    <div className="line19 title19"><div><h1>接入与运行状态</h1>
      <p>{data?'更新于 '+time(data.at)+' · 可见时自动刷新':'本机只读检查'}</p></div>
      <button onClick={()=>refresh()} disabled={busy}>刷新状态</button></div>
    {failed?<article role="alert"><h2>无法确认本机状态</h2><p>请检查 AHP 本机服务与插件是否为同一版本，再刷新状态。</p></article>:
    !data?<p role="status">正在核对本机服务…</p>:<>
      <div className="banner19"><div><small>本机服务</small><b>已响应</b></div>
        <div><small>成长数据库</small><b>{{absent:'尚未创建',ok:'可读取',unavailable:'无法读取'}[data.database]}</b></div>
        <div><small>本机教练</small><b>{data.database==='unavailable'?'未知':data.coach?'已开启':'关闭'}</b></div>
        <div><small>跨项目接入</small><b>{data.database==='unavailable'?'未知':data.paused?'暂停中':data.coach?.globalLive?'已授权':
          data.coach?.firstExternal&&['ready','waiting','draft'].includes(data.coach.first)?'单项试用':'未授权'}</b></div></div>
      {data.coach&&windowData&&<WorkCheck data={windowData} access={data.coach} paused={data.paused}
        busy={busy} change={()=>refresh(false,watching?null:'')}/>}
      <div className="columns19">
        <div><article><div className="line19"><h2>Codex 接入</h2>
          {data.registration&&<button disabled={busy||!!watching} onClick={()=>refresh(true)}>检查工具响应</button>}</div>
          {watching&&<p>结束新任务核对后可单独检查工具响应。</p>}
          {data.registration?<><Config label="AHP 项目" data={data.registration.project} probe={check?.registration.project}/>
            <Config label="用户级" data={data.registration.user} probe={check?.registration.user}/>
            {check&&<p>上次工具检查　{time(check.at)}</p>}
            <p>工具检查仅在本机启动独立连接并核对工具列表。配置匹配或工具响应都无法确认当前对话已加载工具。钩子信任请在 Codex 中核对。</p></>:<p>隔离环境不读取用户配置。</p>}
        </article>
        {data.coach&&<Sync data={data}/>}
        {!data.coach&&data.database!=='unavailable'&&<article><h2>本机教练已关闭</h2>
          <p>可以检查接入配置和已有同步统计。查看此页不会开启教练、同步或会话授权。</p>
          <p>想验证日常工作记录，可在工作台启用本机教练并试用一项任务，再回到这里核对，无需同步历史。</p>
          <a href={settings}>前往成长工作台 →</a></article>}</div>
        {data.database==='unavailable'?<article role="alert"><h2>成长记录暂不可用</h2><p>请检查数据库版本和文件访问权限。不可用时不推断授权和同步状态。</p></article>:
          data.coach?<Activity c={data.coach} paused={data.paused} installed={data.registration?.user.checks==='ok'}
            configured={data.registration?.user.activity==='ok'}/>:<Sync data={data}/>}
      </div>
    </>}
  </div>
}
