import {createRoot} from 'react-dom/client'
import {Comparison} from './ModelReport'
import './dashboard.css'
import './core.css'
import './modelReport.css'

const data=JSON.parse(document.getElementById('review')!.textContent!)
createRoot(document.getElementById('root')!).render(
  <main className="core modelReport">
    <div className="intro"><h1>模型表现</h1><em>AHP · 离线快照</em></div>
    <Comparison data={data}/>
  </main>
)
