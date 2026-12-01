/** Build with an existing dsh toolchain; never installs dependencies. */
import {execFileSync} from 'node:child_process'
import {join,resolve} from 'node:path'
import {pathToFileURL,fileURLToPath} from 'node:url'
const dsh=resolve(process.argv[2]??'')
const {build}=await import(pathToFileURL(join(dsh,'node_modules/tsdown/dist/index.mjs')).href)
const {clientBundle}=await import(pathToFileURL(join(dsh,'packages/client/tsdown.client.ts')).href)
const root=fileURLToPath(new URL('..',import.meta.url))
process.chdir(root)
execFileSync(process.execPath,[join(dsh,'node_modules/typescript/bin/tsc'),'-p','tsconfig.build.json','--sourceMap','false'],{stdio:'inherit'})
const config=clientBundle(root,['lib/types/index.js'])
for(const options of config({env:{DSH_BUILD_FACE:'client'}})) await build({...options,sourcemap:false,config:false})
