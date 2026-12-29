import {readFileSync} from 'node:fs'
import {randomBytes} from 'node:crypto'
const config = JSON.parse(readFileSync('../config/local.json','utf8'))
if (config.host !== '127.0.0.1') throw Error('Only loopback supported')
const manifest = {
  manifest_version: 3, name: 'AI Human Profile', version: '6.0.0',
  action: {default_popup: 'index.html'},
  optional_permissions: ['scripting'],
  optional_host_permissions: ['https://chatgpt.com/*'],
  host_permissions: ['http://127.0.0.1/*']
}
export default {
  base: './',
  build: {rollupOptions:{input:['index.html','dashboard.html']}},
  define: {
    __API__: JSON.stringify('http://' + config.host + ':' + config.port + '/api/' + config.apiVersion),
    __VERSION__: JSON.stringify(config.apiVersion)
  },
  plugins: [{name:'mv3', generateBundle(){
    // Local unpacked build only. The backend reads this file from this exact dist directory.
    this.emitFile({type:'asset',fileName:'local-view.bin',source:randomBytes(32)})
    this.emitFile({type:'asset',fileName:'manifest.json',source:JSON.stringify(manifest,null,2)})
  }}]
}

