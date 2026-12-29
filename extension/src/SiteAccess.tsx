import {tr} from './locale'
import {useCallback,useEffect,useRef,useState} from 'react'
import {checkHome} from './checkHome'

const site = 'https://chatgpt.com/*'
const permission = {origins:[site]}

export function SiteAccess({revokeOnly=false}:{revokeOnly?:boolean}) {
  const [granted,setGranted] = useState<boolean|null>(null)
  const [open,setOpen] = useState<boolean|null>(false)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [report,setReport] = useState('')
  const ticket = useRef(0)
  const refresh = useCallback(async ()=>{
    const current = ++ticket.current
    try {
      const allowed = await chrome.permissions.contains(permission)
      const found = allowed && !revokeOnly && (await chrome.tabs.query({url:site,currentWindow:true}).catch(()=>null))
      if (current === ticket.current) {
        setGranted(allowed)
        if (!allowed || !found || !found.length) setReport('')
        setOpen(found === null ? null : !!found && found.length > 0)
      }
    } catch {
      if (current === ticket.current) {
        setReport('')
        setGranted(null)
        setError(tr('无法核实站点权限，请重新打开扩展。','Could not check site access. Reopen the extension.'))
      }
    }
  },[revokeOnly])
  useEffect(()=>{
    void refresh()
    chrome.permissions.onAdded.addListener(refresh)
    chrome.permissions.onRemoved.addListener(refresh)
    window.addEventListener('focus',refresh)
    return ()=>{
      chrome.permissions.onAdded.removeListener(refresh)
      chrome.permissions.onRemoved.removeListener(refresh)
      window.removeEventListener('focus',refresh)
    }
  },[refresh])
  async function change(){
    if (busy || granted === null) return
    setBusy(true)
    setError('')
    try {
      const ok = await (granted ? chrome.permissions.remove({...permission,permissions:['scripting']}) : chrome.permissions.request(permission))
      if (!ok) setError(granted ? tr('撤销未完成，请检查浏览器扩展设置。','Could not revoke access. Check your browser extension settings.') : tr('未授予权限，可稍后重试。','Permission was not granted. Try again later.'))
    } catch {
      setError(tr('浏览器未完成权限操作，请检查扩展设置。','The browser could not change access. Check the extension settings.'))
    } finally {
      await refresh()
      setBusy(false)
    }
  }
  async function checkPage(){
    if (busy || !granted) return
    setBusy(true)
    setReport('')
    setError('')
    try {
      if (!await chrome.permissions.request({permissions:['scripting']})) {
        setError('未允许页面检查。')
        return
      }
      const tabs = await chrome.tabs.query({url:['https://chatgpt.com/','https://chatgpt.com/?*'],currentWindow:true})
      const tab = tabs.find(t=>t.active) ?? (tabs.length===1 ? tabs[0] : undefined)
      if (tab?.id === undefined) {
        setError('请在当前窗口打开一个 ChatGPT 首页，再检查。')
        return
      }
      if (!await chrome.permissions.contains(permission)) return
      const [frame] = await chrome.scripting.executeScript({target:{tabId:tab.id},func:checkHome})
      const result = frame?.result
      if (!result || !await chrome.permissions.contains(permission)) throw Error()
      const login = result.login ? '显示登录入口' : result.profile && result.history ? '已登录' : '登录待确认'
      setReport([login,result.search?'搜索可见':'未确认搜索',result.history?'历史入口可见':'未确认历史入口'].join(' · '))
    } catch {
      setError('无法检查，请确认首页已加载且权限有效。')
    } finally {
      setBusy(false)
    }
  }
  if(revokeOnly)return <article>
    <h2>{tr("ChatGPT 站点权限","ChatGPT site access")}</h2>
    <p>{tr("本机预览无需访问网页。","Local reports work without site access. ")}{granted===null?tr("正在核对权限。","Checking permissions."):granted?tr("当前已授权访问 chatgpt.com。","Access to chatgpt.com granted."):tr("当前未授权。","No access granted.")}</p>
    {granted&&<button className="muted" disabled={busy} onClick={change}>{tr("撤销站点权限","Revoke access")}</button>}
    {error&&<p role="alert">{error}</p>}
  </article>
  return <>
    <h1>ChatGPT 授权</h1>
    <section>站点访问<span role="status" className={granted?'ready':''}>
      {granted===null?'待核实':granted?'已授权':'未授权'}
    </span></section>
    <p aria-live="polite">{granted ? (report || (open===null?'无法检查标签页，仍可撤销权限。':open?'检测到 ChatGPT 页面，登录状态未知。':'尚未检测到 ChatGPT 页面。')) :
      '允许访问 chatgpt.com 后，可手动检查首页入口。权限可随时撤销。'}</p>
    {granted && <p><a href="https://chatgpt.com/" target="_blank" rel="noreferrer">打开 ChatGPT</a> · 仅检查入口，不读取对话</p>}
    {granted && open && <button disabled={busy} onClick={checkPage}>检查登录与历史入口</button>}
    <button className={granted?'secondary':''} disabled={busy||granted===null} onClick={change}>
      {granted?tr("撤销站点权限","Revoke access"):'授权访问 ChatGPT 站点'}
    </button>
    {error && <p role="alert">{error}</p>}
    <small>网页历史未自动同步</small>
  </>
}


