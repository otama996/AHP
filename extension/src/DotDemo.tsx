import {useEffect,useRef,useState} from 'react'
import {signed} from './Reports'
import './dotDemo.css'

type Source='simulation'|'mcp'
type Active={
  state:'waiting'|'queried'|'fallback'|'matched'|'expired'
  code:string,case:string,samples:number,reworked:number,seconds:number,expires:string
  reason:'high'|'sparse'|'stable',source:Source|null,simulatedReceipt?:string
  calls:{source:Source,at:string,suffix:string}[]
  fallback:{action:string,metric:string}|null
}
type Result={state:'idle'}|Active
const flag='ahp.dot-demo.pending'
const label={simulation:'本机模拟',mcp:'MCP 客户端'}
const time=(s:string)=>new Date(s).toLocaleTimeString('zh-CN',{hour12:false})
const explain={high:'返工超过一半，适合提醒',sparse:'样本少于 5 项，保持安静',stable:'返工未超过一半，保持安静'}

export function DotDemo({compact}:{compact:boolean}){
  const [open,setOpen]=useState(()=>localStorage.getItem(flag)==='1')
  const [result,setResult]=useState<Result>()
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [receipt,setReceipt]=useState('')
  const [sample,setSample]=useState('B')
  const [sim,setSim]=useState('')
  const request=useRef(0)
  const item=result?.state==='idle'?undefined:result
  const watching=item&&item.state!=='matched'&&item.state!=='expired'
  async function update(op='status',value=''){
    const seq=++request.current
    if(op!=='status')setBusy(true)
    try{
      const next=await signed<Result>('coach',JSON.stringify({action:'dot_'+op,nonce:crypto.randomUUID(),
        task:op==='status'||op==='start'?undefined:item?.code,value}))
      if(seq!==request.current)return
      if(next.state==='idle'){
        localStorage.removeItem(flag)
        setSim('');setReceipt('')
      }else{
        localStorage.setItem(flag,'1')
        if(next.code!==item?.code){setReceipt('');setSim('')}
        if(next.simulatedReceipt)setSim(next.simulatedReceipt)
      }
      setResult(next)
      if(op!=='status')setError('')
    }catch{
      if(seq===request.current)setError(op==='match'?'无法核对回执，请确认测试轮次、有效期和完整编号。':'测试服务暂不可用或状态已变化，请刷新测试。')
    }finally{if(seq===request.current)setBusy(false)}
  }
  useEffect(()=>{
    if(open)void update()
    return ()=>{request.current++}
  },[open])
  useEffect(()=>{
    if(!watching||busy)return
    const poll=()=>{if(!document.hidden)void update()}
    const timer=window.setInterval(poll,3000)
    document.addEventListener('visibilitychange',poll)
    return ()=>{window.clearInterval(timer);document.removeEventListener('visibilitychange',poll)}
  },[watching,busy,item?.code])
  const tip=item?.fallback
  const reminder=tip&&item?.state!=='matched'&&<div className="cardP" role="status">
    <b>模拟工单 {item?.case} · 本机提醒</b>
    <p>两分钟内未核对回执。{tip.action}</p><p>{tip.metric}</p>
    {compact&&<a href="#partner">查看 Dot 测试</a>}
  </div>
  if(compact)return reminder?<div className="dot37">{reminder}</div>:null
  if(!open)return <section className="partner6 dot37"><h3>Dot 接入测试</h3>
    <p>用虚构工单检查工具调用和超时提醒。不会连接账号、上传对话或影响评分。</p>
    <button className="muted" onClick={()=>setOpen(true)}>打开模拟测试</button></section>
  return <section className="partner6 dot37" aria-label="Dot 接入测试">
    <div className="lessonHead"><h3>Dot 接入测试</h3><small>仅模拟数据</small></div>
    <p>只使用虚构工单，不读取个人画像。测试码有效 10 分钟，本机未自动连接 Dot。</p>
    {error&&<p role="alert">{error}</p>}
    {result?.state==='idle'&&<>
      <label>选择模拟工单<select value={sample} onChange={e=>setSample(e.target.value)}>
        <option value="A">A · 4 项中返工 4 项</option><option value="B">B · 5 项中返工 5 项</option>
        <option value="C">C · 6 项中返工 4 项</option><option value="D">D · 6 项中返工 3 项</option>
      </select></label>
      <button disabled={busy} onClick={()=>void update('start',sample)}>开始本轮测试</button>
    </>}
    {item&&<>
      <div className="cardP">
        <b>工单 {item.case} · {item.samples} 项中返工 {item.reworked} 项</b>
        <p>{explain[item.reason]}</p>
        {item.source?<p role="status">{label[item.source]}回执已核对{item.fallback?' · 超时后核对':''}。此结果不证明 Dot 自动送达。</p>
          :item.state==='expired'?<p>测试码已失效。</p>:<>
            <p>{item.calls.length?'已查询，等待回执核对':'等待工具查询'} · {time(item.expires)} 失效</p>
            {item.reason==='high'&&!tip&&<p>若未核对回执，约 {item.seconds} 秒后在工作台显示本机提醒。</p>}
          </>}
      </div>
      {reminder}
      {watching&&<>
        <button disabled={busy} onClick={()=>void update('simulate')}>模拟一次工具查询</button>
        {sim&&<p>本机模拟回执 <code>{sim}</code></p>}
        <details><summary>用独立 MCP 客户端测试</summary>
          <p>在本机启动测试服务，调用 <code>ahp_demo_summary</code>，参数为本轮测试码。只将测试码交给测试客户端。</p>
          <code>{item.code}</code>
        </details>
        <label>核对返回的回执<input autoComplete="off" maxLength={32} value={receipt}
          onChange={e=>setReceipt(e.target.value.trim())} placeholder="输入 32 位回执号"/></label>
        <button disabled={busy||!/^[a-f0-9]{32}$/.test(receipt)} onClick={()=>void update('match',receipt)}>核对回执</button>
      </>}
      {!!item.calls.length&&<details><summary>查询记录 · {item.calls.length} 次</summary>
        {item.calls.map((c,i)=><p key={i}>{time(c.at)} · {label[c.source]} · 尾号 {c.suffix}</p>)}
      </details>}
      <button className="muted" disabled={busy} onClick={()=>void update('clear')}>结束并清除此轮测试</button>
    </>}
    <button className="muted" disabled={busy} onClick={()=>{setError('');void update()}}>刷新测试</button>
  </section>
}
