// Keep the data out of dist, outside the extension and its build cache.
import {build} from 'vite'
import {execFileSync} from 'node:child_process'
import {writeFileSync} from 'node:fs'
import {createHash} from 'node:crypto'

const models=process.argv[2]==='Models'&&process.argv.length===3
const entry=models?'src/modelStandalone.tsx':'src/standalone.tsx'
const result=await build({configFile:false,logLevel:'error',define:{'process.env.NODE_ENV':'"production"',__API__:'""'},
  build:{write:false,lib:{entry,name:'AHP',formats:['iife']}}})
const output=[result].flat().flatMap(r=>r.output)
const js=output.find(o=>o.type==='chunk').code
const css=output.find(o=>o.fileName.endsWith('.css')).source
if (/<\/script/i.test(js))throw Error('Unsafe bundle')
const hash=createHash('sha256').update(js).digest('base64')
for (const source of process.argv.slice(2)){
  if(!models&&!['ChatGPT','Codex','AHP','Quiz'].includes(source))throw Error('Select ChatGPT, Codex, AHP, Quiz or Models separately')
  const payload=execFileSync(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python',
    models?['-E','-s','model_stats.py']:['export_review.py',source],{cwd:'../backend',encoding:'utf8',maxBuffer:32*1024*1024})
  const safe=JSON.stringify(JSON.parse(payload)).replaceAll('<','\\u003c')
  const path='../data/AHP-'+(models?'Models-':source==='Quiz'?'Quiz-':source==='AHP'?'Joint-v5.1-':source+'-v4.1-')+Date.now()+'.html'
  const title=models?'模型表现':source+' 行为画像'
  writeFileSync(path,`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-${hash}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>${title} · AHP</title><style>${css}</style><body><div id="root"></div><script id="review" type="application/json">${safe}</script><script>${js}</script></body></html>`,{flag:'wx'})
  console.log(path)
}

