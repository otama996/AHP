import {useEffect,useState} from 'react'
import {distribution,checkUpdate,installUpdate,type Distribution,type Upgrade} from './desktop'
import {en,tr} from './locale'

const preference='ahp-startup-updates'
type Phase='idle'|'checking'|'latest'|'available'|'failed'|'installing'|'retry'
function initialAuto(){
  try{return localStorage.getItem(preference)!=='off'}catch{return false}
}

export function DesktopUpdate({settings}:{settings:boolean}){
  const [info,setInfo]=useState<Distribution>()
  const [next,setNext]=useState<Upgrade|null>(null)
  const [phase,setPhase]=useState<Phase>('idle')
  const [auto,setAuto]=useState(initialAuto)
  const [storageError,warn]=useState(false)
  const [hidden,hide]=useState(false)
  async function check(){
    setPhase('checking')
    hide(false)
    setNext(null)
    try{
      const release=await checkUpdate()
      setNext(release)
      setPhase(release?'available':'latest')
    }catch{setPhase('failed')}
  }
  useEffect(()=>{
    void distribution().then(build=>{
      setInfo(build)
      if(build.channel==='github'&&initialAuto())void check()
    }).catch(()=>{})
  },[])
  if(!info||info.channel==='local'||(!settings&&(!next||hidden)))return null
  const store=info.channel==='store'
  const busy=phase==='checking'||phase==='installing'
  async function install(){
    if(!next||busy||!window.confirm(tr('保存好当前工作后再继续。安装完成后 AHP 会自动重启。现在更新到 ',
      'Save your work first. AHP will restart after installation. Update to ')+next.version+tr('？','?')))return
    setPhase('installing')
    hide(false)
    try{await installUpdate(next.version)}catch{setPhase('retry')}
  }
  return <article className="desktopUpdate" aria-live="polite">
    <div className="updateRow">
      <h2>{next?tr('发现新版本','Update available')+' · '+next.version:tr('应用更新','App updates')}</h2>
      <small>{store?'Microsoft Store':tr('GitHub 独立版','GitHub edition')} · {info.version}</small>
      {!store&&settings&&<button className="muted" onClick={check} disabled={busy}>
        {phase==='checking'?tr('正在检查…','Checking…'):tr('检查更新','Check for updates')}</button>}
    </div>
    {store?<p>{tr('由 Microsoft Store 管理更新。可在商店的「库」中检查新版。','Microsoft Store manages updates. Check your Store library for new versions.')}</p>:<>
      {phase==='latest'&&<p>{tr('已是最新版本。','You’re up to date.')}</p>}
      {phase==='failed'&&<p role="alert">{tr('暂时无法从 GitHub 获取更新，可稍后重试。','Couldn’t check GitHub for updates. Try again later.')}</p>}
      {next&&<>
        <p className="updateNotes">{next.notes.split('\n\n')[en?1:0]||next.notes}</p>
        {phase==='retry'&&<p role="alert">{tr('下载、签名验证或安装未完成。请稍后重新检查更新。','Download, signature verification or installation failed. Check again later.')}</p>}
        <div className="updateRow">
          <button onClick={install} disabled={busy}>{phase==='installing'?tr('正在下载并验证…','Downloading and verifying…'):tr('更新并重启','Update and restart')}</button>
          {!settings&&<button className="muted" disabled={busy} onClick={()=>hide(true)}>{tr('稍后提醒','Remind me later')}</button>}
        </div>
      </>}
      {settings&&<label><input type="checkbox" checked={auto} onChange={e=>{
        const on=e.target.checked
        try{localStorage.setItem(preference,on?'on':'off');setAuto(on);warn(false)}catch{warn(true)}
      }}/>{tr('启动时检查 GitHub 更新，确认后才下载','Check GitHub on startup. Ask before downloading.')}</label>}
      {storageError&&<p role="alert">{tr('无法保存检查偏好。','Couldn’t save this preference.')}</p>}
    </>}
  </article>
}
