// Test host for the retired components. Never shipped with the extension.
import {createRoot} from 'react-dom/client'
import {Coach} from '../src/Coach'
import {RuntimeStatus} from '../src/RuntimeStatus'
import '../src/dashboard.css'

const workspace=new URLSearchParams(location.search).get('workspace')==='1'
const status=new URLSearchParams(location.search).get('status')==='1'
createRoot(document.getElementById('root')!).render(location.pathname.endsWith('/index.html')?
  <><a className="deskLink" href="dashboard.html?workspace=1#today">成长工作台 ↗</a>
    <a href="dashboard.html?workspace=1&status=1">接入与运行状态 ↗</a></>:
  workspace?<div className="desk8">
    <header><div><b>AHP</b> 成长工作台
      <a className="deskLink" href="dashboard.html?workspace=1&status=1">运行状态 ↗</a>
    </div></header>
    <main>{status?<RuntimeStatus/>:<Coach workspace/>}</main>
  </div>:<main><Coach/></main>)
