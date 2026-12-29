import './workCheck.css'

type Work={started:number,stepped:number,delivered:number,approved:number,last:string|null}
type Advice={returned:number,strategy:number,useful:number,tracked:number,tried:number,confirmed:number,last:string|null}
export type CheckWindow={
  mode:'watch'|'history'|'expired',start:string,invalid:number,
  work:{project:Work,external:Work,unassigned:Work},advice:Advice|null
}
type Context={companion:boolean,globalLive:boolean,projectAuto:boolean,sessions:number,muted:boolean,
  quiet:boolean,first:string,firstExternal:boolean,tracking:boolean,scene:boolean}
type Props={data:CheckWindow,access:Context,paused:boolean,busy:boolean,change:()=>void}
const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{hour12:false})
const desk='dashboard.html?workspace=1#'
const fields=[['started','新建'],['stepped','有后续步骤'],['delivered','已交付'],['approved','本人验收']] as const

function nextStep(c:Context,paused:boolean,w:CheckWindow['work']){
  if(c.first==='expired')return '单项试用已经到期。可在今日概览核对保留的草稿。'
  if(c.first==='paused')return '单项试用目前暂停。请在今日概览核对试用范围。'
  if(c.first==='waiting')return '单项试用正在等待指定项目的会话。请核对启动钩子信任，在该项目新建或恢复对话。'
  if(c.first==='draft')return '已收到试用草稿。本轮试用只记录一项工作，回到任务页可核对步骤和交付。'
  if(c.first==='ready')return '试用已就绪。请在选定项目自然提出下一项明确的交付要求。普通问答可能不会建单。'
  if(!c.companion)return '持续伴随未开启。可从今日概览试用一项任务，无需同步历史。'
  if(paused)return '外部项目已暂停，恢复后需要在对应项目新建或恢复对话。AHP 项目的记录单独核对。'
  if(c.globalLive&&!c.sessions)return '目前没有有效的跨项目会话授权。若要核对外部项目，请检查排除范围和启动钩子信任，再新建或恢复对话。'
  const active=c.globalLive?w.external:w.project
  if(!active.started&&w.unassigned.started)return '已有任务缺少项目归属。可在核对新任务时，先查看转入前的草稿来自哪一侧。'
  if(!active.started&&c.globalLive)return '已有外部会话授权，当前时段还未发现外部新任务。请在已接入的会话提出具体交付要求，再看是否出现草稿。'
  if(!active.started&&!c.projectAuto)return '本项目自动引导未开启。若希望会话启动时引导记录，请在授权与数据中核对设置。'
  if(!active.started)return '还未发现新任务。请在已接入的项目中提出一项具体交付要求。普通问答可能不会建单。'
  const place=c.globalLive?'外部项目':'AHP 项目'
  if(active.stepped<active.started)return place+'已有草稿只记录了开工。继续正常工作，核对下一次检查或交付是否出现。'
  if(active.delivered<active.started)return place+'已有后续步骤，仍有任务未记录交付。可到任务页核对进度。'
  if(active.approved<active.delivered)return place+'已记录交付。请核对结果和草稿，只在实际通过时验收。'
  return place+'已留有从开工到本人验收的记录。可以核对建议反馈和实际工作变化。'
}

function AdviceCheck({a,c}:{a:Advice|null,c:Context}){
  if(!a)return <p>未启用情境建议，暂无可核对的建议记录。单项试用和通用提示不计入这里。</p>
  return <div className="advice24">
    <div className="line19"><b>情境建议{c.muted?' · 已静音':c.quiet?' · 暂停中':''}</b><span>{a.last?'最近返回于 '+time(a.last):'本期暂无返回'}</span></div>
    <p>工具返回 <b>{a.returned}</b> 条，其中策略提醒 {a.strategy} 条。本人标记「有帮助」 <b>{a.useful}</b> 条。</p>
    {c.tracking?<p>已跟踪 {a.tracked} 条，其中自报尝试 {a.tried} 条，能关联本期已验收交付 {a.confirmed} 条。</p>:
      <p>建议跟踪未开启，无法关联后续验收或统计是否尝试。</p>}
    <small>{!a.returned?'未达到触发条件或受频率限制时可以没有建议。':''}返回不代表已展示，未反馈也不能判断有无帮助。验收不证明建议有效。</small>
  </div>
}

export function WorkCheck({data:d,access:c,paused,busy,change}:Props){
  const watching=d.mode==='watch'
  const rows:[string,Work][]=[['AHP 项目',d.work.project]]
  if(!paused)rows.push(['外部项目',d.work.external])
  if(d.work.unassigned.started)rows.push(['归属未保留',d.work.unassigned])
  return <article className="check24" aria-label="工作接入实测">
    <div className="line19"><h2>工作接入实测</h2>
      <button className={watching?'muted':''} disabled={busy} onClick={change}>{watching?'结束核对':'从现在核对新任务'}</button>
    </div>
    <p>{watching?'核对起点为 '+time(d.start)+'。保留此页并在 Codex 照常工作，切回时会自动刷新。':
      '查看近 28 天的工作记录，或从此刻起核对新任务。只查看已授权的记录，不会自动开启伴随。'}</p>
    {d.mode==='expired'&&<p role="status">核对已满 24 小时或本机时间回退，已返回近 28 天。</p>}
    <div className="checkGrid24">
      <div><table aria-label="按来源查看工作进度"><thead><tr><th>任务来源</th>{fields.map(([key,name])=><th key={key}>{name}</th>)}</tr></thead>
        <tbody>{rows.map(([name,row])=><tr key={name}><th scope="row">{name}</th>
          {fields.map(([key])=><td key={key}>{row[key]}</td>)}</tr>)}</tbody></table>
        {rows.map(([name,row])=>row.last&&<small key={name}>{name}最近步骤 · {time(row.last)}</small>)}
        <p className="next24" role="status">{nextStep(c,paused,d.work)}</p>
      </div>
      <AdviceCheck a={d.advice} c={c}/>
    </div>
    {d.invalid>0&&<p className="warn19">有 {d.invalid} 份步骤记录无法核实，已跳过。</p>}
    <details><summary>核对范围与限制</summary>
      <p>只统计时段内新建、仍保留的 Codex 工作，每项只计一次。后续步骤包括暂停等操作。本人验收要求最终交付来自 Codex 且由本人确认。转入后手动完成的交付不在此列。</p>
      <p>未保留项目归属的任务单列。跨项目暂停时隐藏外部记录，已识别的排除项目不计入。无法判断任务属于哪个聊天窗口，或由自动流程还是手动调用创建。</p>
      <p>建议单独按返回时间统计，可能来自较早的任务。仅在已授权跟踪且能核对项目、步骤及时间时关联验收。试用和通用提示不计入。核对起点只保存在当前页面，最长 24 小时，重新加载或断开后清除。</p>
    </details>
    <div className="links24"><a href={desk+'today'}>今日概览 →</a><a href={desk+'tasks'}>查看任务记录 →</a>
      <a href={desk+'settings'}>核对授权和反馈 →</a>{c.scene&&<a href={desk+'impact'}>查看成长复盘 →</a>}</div>
  </article>
}
