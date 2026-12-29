import {signed} from './Reports'
import {tr} from './locale'

export const kinds={
  project:tr('项目背景','Project background'),decision:tr('决策','Decision'),
  lesson:tr('经验','Lesson'),preference:tr('工作偏好','Work preference'),
  profile:tr('个人身份','Identity'),stack:tr('技术能力','Technical skills'),goal:tr('项目目标','Project goal'),
  collaboration:tr('协作习惯','Collaboration habits'),memory:tr('长期记忆','Long-term memory'),habit:tr('项目习惯','Project habits')
}
export type Note={kind:keyof typeof kinds,project:string,text:string,source:string,evidence:string}
export type Item={id:string,rev:number,stamp:string,approved:boolean,note:Note}
export const ref=({id,rev}:Item)=>({id,rev})
// Invalidation only, never note content or credentials. The sender does not
// receive its own BroadcastChannel messages.
let channel:BroadcastChannel|undefined
export function contextChanges(){
  return channel??=new BroadcastChannel('ahp-context-change')
}
export async function context<T>(action:string,fields:object={}){
  const raw=JSON.stringify({action,...fields})
  if(new TextEncoder().encode(raw).length>4096)throw Error('size')
  const data=await signed<T&{error?:string}>('context',raw)
  if(data.error)throw Error(data.error)
  if(['card','summary','add','edit','approve','unapprove','delete','clear','grant','revoke'].includes(action))contextChanges().postMessage('refresh')
  return data
}
const errors:Record<string,string>={
  busy:tr('GitHub 任务正在执行，请等待结果。','A GitHub task is in progress. Wait for its result.'),
  invalid:tr('请粘贴 AI 按指令生成的完整 JSON 回复。','Paste the complete JSON reply from the AI.'),
  stale:tr('记录或权限已变化，请刷新后重新审核。','Records or access changed. Refresh and review again.'),
  duplicate:tr('该项目已有同类型、同内容的记录。','This project already has an identical note in this category.'),
  full:tr('已达到本机条目上限，请先删除不需要的条目。','Storage limit reached. Remove unused entries first.'),
  size:tr('请求过长，请缩短内容或减少选择。','Shorten the text or select fewer entries.')
}
export const problem=(e:unknown)=>(e instanceof Error&&errors[e.message])||
  tr('本机操作未完成，请检查输入与服务，刷新后重试。','Local operation failed. Check the input and service, then refresh.')
