import {tr,setupAppearance} from './locale'
import {useState, useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'

setupAppearance()
declare const __API__: string, __VERSION__: string
async function check() {
  try {
    const response = await fetch(__API__ + '/health?instance='+chrome.runtime.id, {
      cache:'no-store', credentials:'omit', redirect:'error', signal:AbortSignal.timeout(4000)
    })
    if (response.status===409) return tr("安装目录不匹配","Folder mismatch")
    if (!response.ok) return tr("服务异常","Service error")
    const data = await response.json()
    if (data.service !== 'ahp' || data.apiVersion !== __VERSION__ || !data.matched) return tr("协议不兼容","Protocol mismatch")
    return data.status === 'ok' ? tr("已连接","Connected") : tr("服务异常","Service error")
  } catch {
    return tr("无法连接","Offline")
  }
}

function Popup() {
  const [status, setStatus] = useState(tr("检测中","Connecting"))
  function refresh() {
    setStatus(tr("检测中","Connecting"))
    void check().then(setStatus)
  }
  useEffect(refresh, [])
  const links=[
    ['score',tr("我的评分","My score"),'M12 2 22 9 18 21H6L2 9Z M12 2v10l6 9M12 12 2 9'],
    ['models',tr("模型表现","Model performance"),'M3 12h4l3-8 4 16 3-8h4'],
    ['leaderboard',tr("排行榜","Leaderboards"),'M3 20V10h6v10m0 0V4h6v16m0 0v-7h6v7H3'],
    ['weekly',tr("周报","Weekly"),'M3 5h18v16H3z M7 3v4m10-4v4M3 10h18M7 15h4'],
    ['monthly',tr("月报","Monthly"),'M5 3h10l4 4v14H5z M9 12h6m-6 4h6M14 3v5h5'],
    ['memory',tr("个人名片","Profile card"),'M2 5h20v14H2z M14 10h5m-5 4h4 M6 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M5 16a3 3 0 0 1 6 0']
  ]
  return <main>
    <header><strong>AHP</strong> AI Human Profile <a href="dashboard.html#settings" target="_blank" rel="noreferrer">{tr("设置","Settings")}</a></header>
    <nav aria-label={tr("主要功能","Main navigation")}>
      {links.map(([id,label,path])=><a key={id} href={'dashboard.html#'+id} target="_blank" rel="noreferrer">
        <svg aria-hidden="true" viewBox="0 0 24 24"><path d={path}/></svg>{label}
      </a>)}
    </nav>
    <section>{tr("本机服务","Local service")} <span role="status" className={status === tr("已连接","Connected") ? 'ready' : ''}>{status}</span></section>
    {status === tr("无法连接","Offline") && <p>{tr("请启动本机 AHP 服务后重试。","Start the local AHP service and retry.")}</p>}
    {(status===tr("安装目录不匹配","Folder mismatch")||status===tr("协议不兼容","Protocol mismatch"))&&<p>{tr("请关闭占用端口的旧服务，从本扩展所在目录重新启动 AHP，并重新加载扩展。","Close the previous service, start AHP in the extension’s folder and reload the extension.")}</p>}
    <button className="secondary" disabled={status === tr("检测中","Connecting")} onClick={refresh}>{tr("重新检测","Retry")}</button>
  </main>
}
createRoot(document.getElementById('root')!).render(<Popup/>)


