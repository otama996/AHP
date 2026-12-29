import {tr} from './locale'
import {useEffect,useRef,useState} from 'react'
import {signed} from './Reports'
import './leaderboard.css'

type Row={rank:number,score:number,tied:number}
type Board={total:number,mine:(Row&{top:number|null})|null,rows:Row[]}
type State={enabled:boolean,score:number|null,server:string,board?:Board,error?:'changed'|'unavailable'|'limited'}
type Action='status'|'view'|'publish'|'leave'|'forget'

function Results({board}:{board:Board}){
  const {total,mine,rows}=board
  return <>
    {mine&&<section aria-label={tr("我的排名","My rank")} className="scoreBanner boardStats">
      <div><small>{tr("我的排名","My rank")}</small><strong>{mine.tied>1?tr("并列","Tied "):''}{tr("第","#")} {mine.rank} {tr("名","")}</strong></div>
      <div><small>{tr("排名占比","Top percentage")}</small><strong>{mine.top===null?'—':tr("前 ","Top ")+mine.top+'%'}</strong></div>
      <div><small>{tr("我的上榜分数","My posted score")}</small><strong>{mine.score}<small> / 100</small></strong></div>
      <div><small>{tr("参榜人数","Participants")}</small><strong>{total} {tr("人","participants")}</strong></div>
    </section>}
    <article className="boardList">
      <div className="split"><h2>{tr("能力表现前十名","Top 10 performance scores")}</h2><span>{tr("共","Total")} {total} {tr("人参榜","participants")}</span></div>
      {total===0?<p>{tr("还没有人参榜。上传当前能力表现分后，你会成为第一位参与者。","No scores yet. You can be the first to share a score.")}</p>:<>
        {total===1&&<p>{tr("目前仅有 1 人参榜，等待更多人加入后显示排名占比。","The rank percentage becomes available after another participant joins.")}</p>}
        <table aria-label={tr("能力表现排名","Personal rankings")}>
          <thead><tr><th>{tr("名次","Rank")}</th><th>{tr("能力表现分","Score")}</th><th>{tr("该分人数","Participants")}</th></tr></thead>
          <tbody>{rows.map(r=>{
            const self=r.rank===mine?.rank
            return <tr key={r.rank} className={self?'isMine':''} aria-current={self?'true':undefined}>
              <td><b data-place={r.rank}>{r.rank}</b>{self&&<span>{tr("我","Me")}</span>}</td>
              <td><div><i aria-hidden="true"><i style={{width:r.score+'%'}}/></i>{r.score} {tr("分","pts")}</div></td>
              <td>{r.tied>1?r.tied+tr(" 人并列"," tied"):tr("1 人","1 participant")}</td>
            </tr>
          })}</tbody>
        </table>
        {mine&&mine.rank>10&&<p>{tr("末行单独列出你的名次。","Your rank appears in the last row.")}</p>}
      </>}
      <p>{tr("同分并列，下一名按实际人数顺延。排名占比按名次除以参榜人数计算，向上取到小数点后两位。","Equal scores share a rank. The next rank skips tied positions. Rank divided by participant count is rounded up to two decimal places.")}</p>
    </article>
  </>
}

export function Leaderboard(){
  const [state,set]=useState<State>()
  const [address,edit]=useState<string>(import.meta.env.VITE_AHP_BOARD || '')
  const [busy,lock]=useState(true)
  const [error,warn]=useState('')
  const [notice,inform]=useState('')
  const serial=useRef(0)
  async function run(action:Action){
    const id=++serial.current
    const server=state?.server||address.trim()
    lock(true);warn('');inform('')
    try{
      let next=await signed<State>('leaderboard',JSON.stringify(action==='status'?{action}:
        {action,server,expected:action==='publish'?state?.score:undefined}))
      if(id!==serial.current)return
      if(action==='status'&&next.server&&next.enabled){
        set(next)
        next=await signed<State>('leaderboard',JSON.stringify({action:'view',server:next.server}))
        if(id!==serial.current)return
      }
      set(next)
      if(next.server)edit(next.server)
      if(next.error==='limited')warn(tr('请求较多，请一分钟后重试。','Too many requests. Try again in one minute.'))
      else if(next.error==='changed')warn(tr("本机评分或参榜状态已变化，本次没有提交。请核对后重试。","Your score or membership changed. Nothing was submitted. Check and retry."))
      else if(next.error==='unavailable')warn(action==='leave'?tr("未能确认删除，已保留退出凭证。请检查连接后重试。","Removal was not confirmed. Your credential was retained. Check your connection and retry."):
        tr("暂时无法确认榜单结果。请检查服务器地址和连接，再刷新榜单。","Check the server address and connection, then refresh the board."))
      else if(action==='leave')inform(tr("已退出排行榜，服务器上的分数已删除。","Your score was removed from the board."))
      else if(action==='forget'){
        edit('');inform(tr('已解除本机绑定，未向服务器请求删除分数。','Local link removed. Your score remains on the server.'))
      }
      else if(action==='publish')inform(tr("已提交当前能力表现分。后续评分变化需手动更新。","Score submitted. Future updates require your approval."))
    }catch{
      warn(tr("操作未确认。请检查本机服务和榜单地址后重新读取。","Check the local service and board address, then retry."))
    }finally{
      if(id===serial.current)lock(false)
    }
  }
  useEffect(()=>{
    void run('status')
    const bus=new BroadcastChannel('ahp-local-coach')
    bus.onmessage=()=>{void run('status')}
    return ()=>{bus.close();serial.current++}
  },[])
  const board=state?.board,score=state?.score
  const saved=!!state?.server
  const ready=saved||!!address.trim()
  return <div className="leaderboard">
    {error&&<p role="alert">{error} <button disabled={busy} onClick={()=>run('status')}>{tr("重新读取","Reload")}</button></p>}
    {busy&&<p role="status">{tr('正在读取排行榜…','Loading rankings…')}</p>}
    {notice&&<p role="status">{notice}</p>}
    {board&&<Results board={board}/>}
    {state&&<article className="boardAccess">
      <div className="split"><h2>{saved?tr("我的参榜设置","My participation"):tr("加入共享榜单","Join a shared board")}</h2>
        {score!=null&&<span>{tr("本机能力表现分","Local performance")} <b>{score} {tr("分","pts")}</b></span>}
      </div>
      {saved?<p>{tr("榜单地址","Board address")}　<b>{state.server}</b></p>:<>
        <p>{tr("确认共享榜地址，和参加同一榜单的用户比较能力表现。可以先看榜单，不上传分数。","Compare your performance score with other participants. You can view the board without sharing your score.")}</p>
        <label>{tr('共享榜地址','Board address')}
          <input type="url" autoComplete="off" spellCheck={false} value={address} disabled={busy}
            placeholder="https://rank.example.org" onChange={e=>{
              edit(e.target.value);set({...state,board:undefined});warn('');inform('')
            }}/>
        </label>
      </>}
      {!state.enabled?<p>{tr("要参加排名，请先在","To join, enable local reports in ")}<a href="#settings">{tr("设置","Settings")}</a>{tr("中启用本机报告。",".")}</p>:
        score==null?<p>{tr("当前还没有可计分的能力表现。请先到","No score yet. See ")}<a href="#score">{tr("我的评分","My score")}</a>{tr("查看复核方法。"," for review instructions.")}</p>:
        board?.mine&&score!==board.mine.score?<p>{tr("你上次提交了","Previously shared:")} {board.mine.score} {tr("分。更新后会用","pts. Update to")} {score} {tr("分替换，名次可能变化。","pts. Your rank may change.")}</p>:
        saved&&board&&!board.mine?<p>{tr("服务器暂无你的记录。可以重新提交或退出。","No score found on the server. Resubmit or withdraw.")}</p>:null}
      <p>{tr("参加或更新时仅发送全部来源的当前能力表现分和随机凭证，不发送对话、项目、账号或分项成绩。服务器可见连接 IP，其他人能看到各分数的人数。请只使用可信地址。","Sharing sends your current performance score and a random credential. Chats, projects, accounts and individual dimensions stay private. The server sees your IP. Others see counts by score. Use a trusted address.")}</p>
      <p>{tr("成长积分和证据可信度仅在本机展示。榜单可能包含按旧公式提交的分数。","Growth points and reliability stay local. Some posted scores may use an earlier formula.")}</p>
      <p>{tr("参榜后，打开此页会联网查询。分数不会自动上传。关闭或清除本机报告前，请先退出以删除已上传的分数。","After joining, this page checks the board online. Scores never upload automatically. Withdraw before clearing local data.")}</p>
      <div className="boardButtons">
        {score!=null&&score!==board?.mine?.score&&<button disabled={!ready||busy} onClick={()=>run('publish')}>
          {saved?tr("更新上榜分数至 ","Update score to ")+score+tr(" 分"," pts"):tr("参加并上传 ","Join and share ")+score+tr(" 分"," pts")}</button>}
        <button className="muted" disabled={!ready||busy} onClick={()=>run('view')}>{saved||board?tr("刷新榜单","Refresh board"):tr("只看榜单","View only")}</button>
        {saved&&<button className="withdraw" disabled={busy} onClick={()=>{
          if(window.confirm(tr("退出排行榜并从服务器删除你的分数？本机评分会保留。","Remove your score from the server and leave the board? Your local score will remain.")))void run('leave')
        }}>{tr("退出并删除上榜分数","Withdraw and remove score")}</button>}
      </div>
      {saved&&state.error==='unavailable'&&<details>
        <summary>{tr("地址填错或服务已永久关闭？","Wrong address or server permanently offline?")}</summary>
        <p>{tr('临时断网时请稍后重试退出。仅解除本机绑定会丢失参榜凭证，不会删除服务器上的分数。','If you are offline, try again later. Unlinking deletes your local credential and leaves your score on the server.')}</p>
        <button className="muted" disabled={busy} onClick={()=>{
          if(window.confirm(tr("仅解除本机绑定？如果分数已经上传，你将无法再用本机凭证撤回。","Unlink this device? You will lose the credential needed to withdraw your score.")))void run('forget')
        }}>{tr("仅解除本机绑定","Unlink this device only")}</button>
      </details>}
      {!saved&&!address&&<details><summary>{tr("还没有榜单地址？","Need a board address?")}</summary>
        <p>{tr("请向组织者索取共享服务的 HTTPS 地址。项目不预设公共服务器。自建时请单独运行 backend/leaderboard_server.py，仅对外提供排行榜服务，切勿公开本机报告服务。","Ask the organizer for the HTTPS address. If hosting your own board, run backend/leaderboard_server.py separately. Keep the local report service private.")}</p>
      </details>}
    </article>}
    <p className="boardNote">{tr("榜单仅比较自愿提交的行为证据分数。话题、复核样本量和可计分维度都会影响结果，名次不能代表个人能力或所有 AHP 用户的水平。","These voluntary scores depend on topics, sample size and available dimensions. Rankings do not measure ability or represent all AHP users.")}</p>
  </div>
}
