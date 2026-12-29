import {spawnSync} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {existsSync,readFileSync,writeFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'

process.chdir(fileURLToPath(new URL('.',import.meta.url)))
const cli = 'node_modules/wrangler/bin/wrangler.js'
const file = 'wrangler.production.json'
const read = path => JSON.parse(readFileSync(path,'utf8'))
function run(...args) {
  const result = spawnSync(process.execPath,[cli,...args],{stdio:'inherit'})
  if (result.status !== 0) process.exit(result.status ?? 1)
}

// Validate the bundle before creating anything in the account.
run('deploy','--dry-run','--outdir','dist')
if (process.argv.includes('--dry-run')) process.exit(0)
const identity = spawnSync(process.execPath,[cli,'whoami','--json'],{encoding:'utf8'})
if (identity.status !== 0) throw Error('Run npx wrangler login first')
const accounts = JSON.parse(identity.stdout).accounts
if (accounts.length !== 1 && !process.env.CLOUDFLARE_ACCOUNT_ID) {
  throw Error('Select the Workers Free account with CLOUDFLARE_ACCOUNT_ID')
}
if (!existsSync(file)) {
  const {d1_databases,...config} = read('wrangler.json')
  config.name = 'ahp-board-'+randomBytes(5).toString('hex')
  writeFileSync(file,JSON.stringify(config,null,2)+'\n',{flag:'wx'})
}
const config = read(file)
if (config.main !== 'worker.mjs' || !/^ahp-board-[0-9a-f]{10}$/.test(config.name))
  throw Error('Unexpected production target')
config.ratelimits = read('wrangler.json').ratelimits
writeFileSync(file,JSON.stringify(config,null,2)+'\n')
if (!config.d1_databases?.length) {
  run('d1','create',config.name,'--binding','DB','--update-config','--config',file)
}
const db = read(file).d1_databases?.find(item=>item.binding==='DB')
if (!db?.database_id || db.database_name!==config.name) throw Error('Check production DB binding')
run('deploy','--dry-run','--config',file,'--outdir','dist')
run('d1','migrations','apply','DB','--remote','--config',file)
run('deploy','--config',file)
