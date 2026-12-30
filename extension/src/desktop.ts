declare const __AHP_DESKTOP__:boolean
export const desktop=typeof __AHP_DESKTOP__!=='undefined'&&__AHP_DESKTOP__

type Bridge={core:{invoke<T>(command:string,args?:Record<string,unknown>):Promise<T>}}
function invoke<T>(command:string,args?:Record<string,unknown>){
  return (window as Window & {__TAURI__?:Bridge}).__TAURI__!.core.invoke<T>(command,args)
}

export const exportIdentity=(name:string,text:string)=>invoke<boolean>('export_identity',{name,text})
export const projectFolder=()=>invoke<string>('project_folder')
export type Distribution={channel:'store'|'local'|'github',version:string}
export type Upgrade={version:string,notes:string}
export const distribution=()=>invoke<Distribution>('update_channel')
export const checkUpdate=()=>invoke<Upgrade|null>('check_update')
export const installUpdate=(version:string)=>invoke<void>('install_update',{version})
export const chooseExports=()=>invoke<string[]>('choose_exports')
export const exportReport=(monthly:boolean,start:string,text:string)=>
  invoke<boolean>('export_report',{monthly,start,text})

export async function desktopRequest(action:string,body?:string){
  const {status,data}=await invoke<{status:number,data:unknown}>('dashboard',{action,body})
  return new Response(action==='check'&&typeof data==='string'?data:JSON.stringify(data??{}),{status})
}
