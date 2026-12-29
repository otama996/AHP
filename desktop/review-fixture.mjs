// Shared by the Windows smoke and the isolated cross-platform CLI check.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {writeFileSync} from 'node:fs'
import {join} from 'node:path'

export function exportFixture(dir){
  const chats=Array.from({length:15},(_,i)=>({id:'fixture-'+i,mapping:{q:{message:{
    id:'mock-'+i,author:{role:'user'},metadata:{},create_time:1766505600+i,
    content:{content_type:'text',parts:[(i%2?'I checked the assumptions and tested a counterexample.':'合成测试内容，仅用于验证桌面应用的数据流与界面显示。')+' · '+i]}}}}}))
  writeFileSync(join(dir,'conversations-test.json'),JSON.stringify(chats))
}

export function seed(dir,python){
  const cli=(cmd,input)=>JSON.parse(execFileSync(python,
    ['-B','-E','-s','backend/sample_review.py',cmd,'--chatgpt','conversations-test.json'],{cwd:dir,input,windowsHide:true,timeout:20000,encoding:'utf8'}))
  exportFixture(dir)
  const sample=cli('sample')
  assert.equal(sample.total,15)
  return cli('publish',JSON.stringify({snapshot:sample.snapshot,total:sample.total,votes:fixtureVotes(sample)})).score
}

export function fixtureVotes(sample){
  // Fixed fixture votes test rendering and persistence, not the accuracy of a review.
  const labels=['抽象思维','问题解决','知识迁移','情绪表达','同理行为','沟通方式','知识广度','知识深度','跨领域关联',
    '金融知识','风险认知','投资决策知识','因果推理','论证结构','批判性思维','决策风格','行为模式','宜人性相关行为']
  return sample.items.flatMap(([id])=>labels.flatMap((k,i)=>id<=15-i%3?
    [[id,k,id<=[1,4,2,6,0,3][Math.floor(i/3)]?'反例':'支持']]:[]))
}
