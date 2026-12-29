import {createRoot} from 'react-dom/client'
import {useState} from 'react'
import {Profile,type Definitions} from './Profile'
import {Reports,type Report} from './Reports'
import {Quiz} from './Quiz'
import type {QuizData} from './PersonalQuestions'
import './dashboard.css'

type Archive={dimensions:Definitions,items:Report[],source:string}
const data:Archive|QuizData=JSON.parse(document.getElementById('review')!.textContent!)

function LocalReport({data}:{data:Archive}){
  const {dimensions,items,source}=data
  const [index,choose]=useState(0)
  const [selected,select]=useState(0)
  const report=items[selected],active=Object.keys(dimensions)[index]
  const metrics=Object.values(report.dimensions)
  const refs=metrics.flatMap(m=>m.evidence)
  return <>
    <header><div><b>AHP</b> AI Human Profile <em>本机报告</em></div></header>
    <main>
      <div className="intro"><div><h1>{report.joint?'综合行为画像 · 5.1':source+' 行为画像'}</h1><p>选择维度查看指标与反例 · 含私人引文</p></div></div>
      <section className="stats">
        <div><small>有证据的会话</small><strong>{new Set(refs.map(e=>e.chat)).size}</strong></div>
        <div><small>行为记录</small><strong>{refs.length}</strong></div>
        <div><small>可计分维度</small><strong>{metrics.filter(m=>m.strength.index!==null).length} / 6</strong></div>
        <div><small>{report.sample?'抽样文本 / 自由输入':'有证据的文本'}</small>
          <strong>{report.sample?report.sample+' / '+report.total:new Set(refs.map(e=>e.item)).size}</strong></div>
      </section>
      <Profile key={selected} report={report} dimensions={dimensions} index={index} choose={choose}/>
      <Reports offline items={items} active={active} selected={selected} select={select} error={false} refresh={()=>{}}/>
      <footer>仅供本人复核 · 本地文件含引文，分享前请检查内容。领域关联以已标注的引文为限。</footer>
    </main>
  </>
}
createRoot(document.getElementById('root')!).render('questions' in data?<Quiz data={data}/>:<LocalReport data={data}/>)

