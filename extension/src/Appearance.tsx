import {useEffect,useState} from 'react'
import {en,locale,setPreference,tr} from './locale'

export function Appearance(){
  const [dark,setDark]=useState(document.documentElement.dataset.theme==='dark')
  useEffect(()=>{
    const sync=()=>setDark(document.documentElement.dataset.theme==='dark')
    window.addEventListener('storage',sync)
    return ()=>window.removeEventListener('storage',sync)
  },[])
  const [failed,fail]=useState(false)
  return <article className="appearance">
    <h2>{tr('外观与语言','Appearance and language')}</h2>
    <div className="preferences">
      <div><b>{tr('界面风格','Theme')}</b>
        <button className="muted themeButton" type="button" onClick={()=>{
          try{setPreference('theme',dark?'light':'dark');setDark(!dark);fail(false)}catch{fail(true)}
        }}>
          <svg viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.8" fill="none" aria-hidden="true">
            {dark?<><circle cx="12" cy="12" r="4"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2"/></>:<path d="M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11Z"/>}
          </svg>
          {dark?tr('切换到浅色','Switch to light'):tr('切换到深色','Switch to dark')}
        </button>
      </div>
      <div><b>{en?'Language':'语言 / Language'}</b>
        <select value={locale} aria-label="Language" onChange={e=>{
          try{setPreference('language',e.target.value==='en-US'?'en-US':'zh-CN')}catch{fail(true)}
        }}><option value="zh-CN">简体中文</option><option value="en-US">English</option></select>
      </div>
    </div>
    {failed&&<p role="alert">{tr('无法保存偏好，请检查本机存储。','Could not save preferences. Check local storage.')}</p>}
  </article>
}
