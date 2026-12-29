import {useEffect, useState} from 'react'

declare const __API__: string
type Stats = {messages:number, threads:number, unknown:number, chatgpt:{messages:number,threads:number}}

export function LocalSummary(){
  const [stats,setStats] = useState<Stats|null>(null)
  const [error,setError] = useState('')
  useEffect(()=>{
    const abort = new AbortController()
    async function load(){
      try {
        const response = await fetch(__API__+'/local/summary',{
          method:'POST', headers:{'X-AHP':'summary'}, credentials:'omit',
          redirect:'error', cache:'no-store',
          signal:AbortSignal.any([abort.signal,AbortSignal.timeout(4000)])
        })
        if (response.status===403) {
          setError('当前扩展未获准查看本地统计。')
          return
        }
        if (!response.ok) throw Error()
        const data:Stats = await response.json()
        if (![data.messages,data.threads,data.unknown,data.chatgpt.messages,data.chatgpt.threads].every(n=>Number.isSafeInteger(n)&&n>=0)
          || data.chatgpt.threads>data.chatgpt.messages
          || data.threads>data.messages || data.unknown>data.messages) throw Error()
        setStats(data)
      } catch {
        if (!abort.signal.aborted) setError('本地统计暂时不可用。')
      }
    }
    void load()
    return ()=>abort.abort()
  },[])
  return <div className="local">
    <h2>ChatGPT 本地导出</h2>
    {stats && <section>{stats.chatgpt.messages} 条用户文本 · {stats.chatgpt.threads} 个含文本会话</section>}
    {stats && <h2>Codex 本地记录</h2>}
    {!stats ? <p>{error || '正在核对记录…'}</p> : stats.messages===0 ?
      <p>尚未导入 Codex 消息。</p> :
      <dl>{([['用户消息',stats.messages],['会话',stats.threads],['来源待核实',stats.unknown]] as const)
        .map(([label,n])=><div key={label}><dt>{label}</dt><dd>{n.toLocaleString('zh-CN')}</dd></div>)}</dl>}
    <small>仅限本机 · 未发送给 GPT</small>
  </div>
}
