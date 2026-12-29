import {useEffect,useState} from 'react'
import {signed} from './Reports'
import {en,tr} from './locale'

type Counts={model:string,first:number,solved:number,checked:number,errors:number,timed:number,ms:number,contributors?:number}
type BoardState={server:string,expected:string|null,preview:Counts[],skipped:number,board?:{rows:Counts[]},error?:string}
type Sort='solve'|'error'|'time'
type Action='status'|'view'|'publish'|'leave'|'forget'
const fixed=(value:number)=>Number(value.toFixed(1))
const ratio=(n:number,d:number)=>d?fixed(100*n/d)+'%':'—'
function metric(row:Counts,sort:Sort){
  const [n,d]=sort==='solve'?[row.solved,row.first]:sort==='error'?[row.errors,row.checked]:[row.ms,row.timed*1000]
  return d?fixed(n*(sort==='time'?1:100)/d):null
}

function ModelRanks({rows,shared}:{rows:Counts[],shared:boolean}){
  const [sort,order]=useState<Sort>('solve')
  const [enough,limit]=useState(false)
  const list=rows.map(row=>({row,value:metric(row,sort),n:sort==='solve'?row.first:sort==='error'?row.checked:row.timed}))
    .filter(r=>!enough||r.n>=10)
    .sort((a,b)=>a.value===b.value?b.n-a.n||a.row.model.localeCompare(b.row.model):
      a.value===null?1:b.value===null?-1:(sort==='solve'?-1:1)*(a.value-b.value))
  let rank=0
  return <article className="modelPanel boardList">
    <div className="lessonHead">
      <h2>{shared?tr('共享模型排名','Community rankings'):tr('本机模型排名','My model rankings')}</h2>
      <div className="modelFilters">
        <select aria-label={tr('模型排名依据','Rank models by')} value={sort} onChange={e=>order(e.target.value as Sort)}>
          <option value="solve">{tr('一次解决率最高','Highest first-pass rate')}</option>
          <option value="error">{tr('出错率最低','Lowest error rate')}</option>
          <option value="time">{tr('平均耗时最短','Fastest average')}</option>
        </select>
        <label><input type="checkbox" checked={enough} onChange={e=>limit(e.target.checked)}/>{tr('至少 10 个样本','10+ samples')}</label>
      </div>
    </div>
    {list.length?<div className="modelScroll" tabIndex={0} role="region" aria-label={tr('模型榜明细','Ranking details')}><table aria-label={tr('模型排名','Model rankings')}>
      <thead><tr><th>{tr('名次','Rank')}</th><th>{tr('模型','Model')}</th>
        <th>{tr('一次解决率','First-pass rate')}</th><th>{tr('出错率','Error rate')}</th>
        <th>{tr('平均耗时','Avg. time')}</th>{shared&&<th>{tr('贡献份数','Contributions')}</th>}</tr></thead>
      <tbody>{list.map(({row:r,value},i)=>{
        if(i===0||value!==list[i-1].value)rank=i+1
        return <tr key={r.model}>
          <td><b data-place={value===null?undefined:rank}>{value===null?'—':rank}</b></td>
          <th scope="row">{r.model}</th>
          <td><strong>{ratio(r.solved,r.first)}</strong><small>{r.solved} / {r.first}</small></td>
          <td><strong>{ratio(r.errors,r.checked)}</strong><small>{r.errors} / {r.checked}</small></td>
          <td><strong>{r.timed?metric(r,'time')+tr(' 秒',' s'):'—'}</strong><small>{r.timed}{tr(' 轮',' turns')}</small></td>
          {shared&&<td>{r.contributors}</td>}
        </tr>
      })}</tbody>
    </table></div>:<p role="status">{rows.length?tr('没有满足样本要求的模型。','No models meet the sample threshold.'):
      shared?tr('还没有人分享模型统计。','There are no model contributions yet.'):
        <>{tr('尚无已识别的模型记录。请先更新','No known models yet. Update ')}<a href="#models">{tr('模型表现','Model performance')}</a>{tr('。','.')}</>}</p>}
    <p>{tr('各推理档位合并计数。按显示值并列，缺少分母时不排名。耗时包含工具与等待。任务差异或小样本可能影响结果。',
      'Counts combine all reasoning levels. Equal displayed values tie. Missing samples are unranked. Times include tools and waiting. Task mix and small samples affect comparisons.')}</p>
  </article>
}

export function ModelBoard(){
  const [local,setLocal]=useState<Counts[]>()
  const [state,set]=useState<BoardState>()
  const [address,edit]=useState<string>(import.meta.env.VITE_AHP_BOARD||'')
  const [busy,lock]=useState(true)
  const [notice,notify]=useState('')
  const [error,warn]=useState('')
  const [shared,show]=useState(false)
  async function run(action:Action){
    lock(true);warn('');notify('')
    try{
      if(action==='status'){
        const data=await signed<{byModel?:Counts[]}>('models',JSON.stringify({action:'view'}))
        setLocal(data.byModel??[])
      }
      const cmd={kind:'models',action,server:action==='status'?'':state?.server||address.trim(),
        expected:action==='publish'?state?.expected:undefined}
      const next=await signed<BoardState>('leaderboard',JSON.stringify(cmd))
      set(next)
      if(next.server)edit(next.server)
      if(next.error){
        warn(next.error==='limited'?tr('请求较多，请稍后再试。','Rate limit reached. Try again in one minute.'):
          next.error==='changed'?tr('统计已变动，请核对后再试。','The data changed. Review it before trying again.'):
          tr('未确认操作结果。请检查共享服务地址和连接后重试。','Unable to confirm this request. Check the server address and connection.'))
      }else if(action==='publish')notify(tr('模型统计已更新。','Model statistics updated.'))
      else if(action==='leave')notify(tr('已从共享榜删除本机贡献。','Your model contribution was removed.'))
      else if(action==='forget')notify(tr('已解除本机绑定，服务器数据未删除。','Local link removed. The server copy remains.'))
    }catch{warn(tr('无法载入模型榜，请检查服务后重试。','Unable to load model rankings. Check the service and retry.'))}
    finally{lock(false)}
  }
  useEffect(()=>{void run('status')},[])
  const saved=!!state?.server,ready=saved||!!address.trim()
  return <div className="leaderboard modelRanking">
    <div className="scopeSwitch" role="group" aria-label={tr('模型榜来源','Model board source')}>
      <button aria-pressed={!shared} onClick={()=>show(false)}>{tr('本机数据','My device')}</button>
      <button aria-pressed={shared} onClick={()=>show(true)}>{tr('共享数据','Community')}</button>
      {!shared&&<button disabled={busy} className="muted" onClick={()=>run('status')}>{tr('刷新本机统计','Refresh local data')}</button>}
    </div>
    {busy&&<p role="status">{tr('正在读取模型榜…','Loading model board…')}</p>}
    {error&&<p role="alert">{error} <button disabled={busy} onClick={()=>run('status')}>{tr('重新读取','Reload')}</button></p>}
    {notice&&<p role="status">{notice}</p>}
    {!shared&&local&&<ModelRanks rows={local} shared={false}/>}
    {shared&&state?.board&&<ModelRanks rows={state.board.rows} shared/>}
    {shared&&state&&<article className="boardAccess">
      <h2>{tr('共享模型榜','Community model board')}</h2>
      <p>{tr('查看榜单无需上传。共享榜按所有贡献的样本总数计算，未验证真实身份和统计真实性。贡献份数不等于独立人数。',
        'View without uploading. Rates use pooled sample counts. Contributions are self-reported and may come from the same person.')}</p>
      <label>{tr('共享榜地址（HTTPS）','Board address (HTTPS)')}<input type="url" spellCheck={false} autoComplete="off" value={address} disabled={busy||saved}
        onChange={e=>{edit(e.target.value);set({...state,board:undefined});warn('');notify('')}}/></label>
      <div className="boardButtons">
        <button onClick={()=>run('view')} disabled={busy||!ready}>{tr('查看共享模型榜','View community rankings')}</button>
        {saved&&<button className="withdraw" disabled={busy} onClick={()=>{
          if(window.confirm(tr('删除这台设备上传的模型统计？不会影响个人榜。','Remove this device’s model contribution? The personal board will be unchanged.')))void run('leave')
        }}>{tr('撤回模型统计','Withdraw contribution')}</button>}
      </div>
      {state.preview.length?<details key={state.expected}>
        <summary>{tr('核对并分享本机模型统计','Review and share model statistics')} · {state.preview.length}</summary>
        <p>{tr('仅上传下表的模型名、计数、总毫秒数和独立随机凭证。服务器可见连接 IP。不会发送聊天、项目名、个人分数或账号。更新会替换本机上次贡献。',
          'Only the model names, counts, total milliseconds below and a separate random credential are sent. The server sees your IP. No chats, projects, personal scores or accounts are sent. Updates replace your previous contribution.')}</p>
        <div className="modelScroll"><table><thead><tr><th>{tr('模型','Model')}</th><th>{tr('解决 / 首轮','Solved / first')}</th><th>{tr('出错 / 可判','Errors / assessed')}</th><th>{tr('计时轮数','Timed turns')}</th><th>{tr('总毫秒','Total ms')}</th></tr></thead>
          <tbody>{state.preview.map(r=><tr key={r.model}><td>{r.model}</td><td>{r.solved} / {r.first}</td><td>{r.errors} / {r.checked}</td><td>{r.timed}</td><td>{r.ms}</td></tr>)}</tbody></table></div>
        {!!state.skipped&&<p>{en?'Excluded aliases, out-of-range or excess models (16 max): '+state.skipped:'最多分享 16 个型号。已跳过非公开型号或超出限制的模型 '+state.skipped+' 个。'}</p>}
        <button disabled={busy||!ready} onClick={()=>run('publish')}>{tr('确认上传以上统计','Upload these statistics')}</button>
      </details>:<p>{tr('暂无可分享的标准型号统计。','No eligible model statistics to share.')}</p>}
      {saved&&state.error==='unavailable'&&<button className="muted" disabled={busy} onClick={()=>{
        if(window.confirm(tr('仅解除本机绑定将失去删除服务器副本的凭证，确定继续？','Unlinking loses the credential needed to remove the server copy. Continue?')))void run('forget')
      }}>{tr('仅解除本机绑定','Unlink this device only')}</button>}
    </article>}
  </div>
}
