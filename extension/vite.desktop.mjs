import {defineConfig, loadEnv} from 'vite'

// Build only the dashboard. Never emit the extension manifest or its local key.
export default defineConfig(({mode})=>{
  const board=loadEnv(mode,process.cwd(),'VITE_AHP_BOARD').VITE_AHP_BOARD||''
  if(board&&!/^https:\/\/[a-zA-Z0-9.-]+(?::\d{1,5})?\/?$/.test(board))
    throw Error('Expected a public HTTPS leaderboard address without credentials, path or query.')
  return {
    base:'./',
    envPrefix:'AHP_DESKTOP_PUBLIC_',
    publicDir:false,
    define:{__API__:'""',__AHP_DESKTOP__:'true','import.meta.env.VITE_AHP_BOARD':JSON.stringify(board)},
    build:{outDir:'../desktop/dist/ui',emptyOutDir:true,rollupOptions:{input:'dashboard.html'}}
  }
})
