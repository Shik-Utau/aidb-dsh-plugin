/** Instance fixture for legacy operation scenarios. */
import { AidbGateway, type RuntimeConfig, type TrustedContext } from '../src/gateway.ts'
import type { JsonValue } from '@deepseek-ai/dsh-util-values'
const gateways=new Map<RuntimeConfig,AidbGateway>()
export function operate(operation:string,args:JsonValue,trusted:TrustedContext|undefined,runtime:RuntimeConfig,signal?:AbortSignal){
 let gateway=gateways.get(runtime)
 if(!gateway){gateway=new AidbGateway(runtime);gateways.set(runtime,gateway)}
 return gateway.operate(operation,args,trusted,signal)
}

export type { RuntimeConfig } from '../src/gateway.ts'
