type Theme='dark'|'light'
const read=(key:string)=>{try{return localStorage.getItem(key)}catch{return null}}
export const en=read('ahp-language')==='en-US'
export const locale=en?'en-US':'zh-CN'
export const tr=(zh:string,english:string)=>en?english:zh
export function applyTheme(theme:Theme){
  document.documentElement.dataset.theme=theme
}
export function setupAppearance(){
  document.documentElement.lang=locale
  applyTheme(read('ahp-theme')==='light'?'light':'dark')
  window.addEventListener('storage',event=>{
    if(event.storageArea!==localStorage)return
    if(!event.key||event.key==='ahp-theme')applyTheme(read('ahp-theme')==='light'?'light':'dark')
    if((!event.key||event.key==='ahp-language')&&(read('ahp-language')==='en-US')!==en)location.reload()
  })
}
export function setPreference(kind:'theme'|'language',value:Theme|'zh-CN'|'en-US'){
  localStorage.setItem('ahp-'+kind,value)
  if(value==='light'||value==='dark')applyTheme(value)
  else if(locale!==value)location.reload()
}

const terms:Record<string,string>={
  '认知行为':'Cognition','情绪与沟通':'Communication','知识结构':'Knowledge','金融素养':'Finance',
  '逻辑表现':'Reasoning','人格与心理':'Personal style','抽象思维':'Abstraction','问题解决':'Problem solving',
  '知识迁移':'Applying knowledge','情绪表达':'Expressing feelings','同理行为':'Empathy','沟通方式':'Communication style',
  '知识广度':'Breadth','知识深度':'Depth','跨领域关联':'Cross-domain links','金融知识':'Financial concepts',
  '风险认知':'Risk awareness','投资决策知识':'Investment decisions','因果推理':'Causal reasoning',
  '论证结构':'Argument structure','批判性思维':'Critical thinking','开放性相关行为':'Openness',
  '尽责性相关行为':'Conscientiousness','外向性相关行为':'Social initiative','宜人性相关行为':'Cooperation',
  '情绪稳定性相关行为':'Emotional regulation','决策风格':'Decision style','行为模式':'Behavior patterns',
  '高':'High','中':'Medium','低':'Low','不足':'Insufficient','未知':'Unknown',
  'Codex 对话':'Codex chats','ChatGPT 文件':'ChatGPT files','Codex 复核 · ChatGPT 文件':'ChatGPT files',
  '期初':'start','本期首次':'first score'
}
export const term=(name:string)=>en?terms[name]??(name.startsWith('Codex ')&&/[\u4e00-\u9fff]/.test(name)?'Codex chats':name):name
