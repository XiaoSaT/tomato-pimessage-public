import Fastify from "fastify";
import websocket from "@fastify/websocket";
import rateLimit from "@fastify/rate-limit";
import {EventEmitter} from "node:events";
import {pathToFileURL} from "node:url";
import {Store} from "./db.ts";
import {registerRoutes} from "./routes.ts";
import {loadServerConfig} from "./config.ts";
export async function buildApp(options:{dbPath?:string;store?:Store;https?:{key:Buffer;cert:Buffer};rateLimit?:boolean}={}){
 const store=options.store??new Store(options.dbPath??loadServerConfig().dbPath);
 const app=Fastify({logger:false,bodyLimit:8192,trustProxy:false,requestTimeout:10000,keepAliveTimeout:30000,
  ajv:{customOptions:{removeAdditional:false,coerceTypes:true}},...(options.https?{https:options.https}:{})});
 const bus=new EventEmitter();bus.setMaxListeners(32);
 await app.register(websocket,{options:{maxPayload:8192,perMessageDeflate:false}});
 await app.register(rateLimit,{global:options.rateLimit!==false,max:300,timeWindow:"1 minute"});
 app.setErrorHandler((error,_req,reply)=>{const candidate=(error as {statusCode?:number})?.statusCode;const status=candidate&&candidate>=400&&candidate<500?candidate:500;reply.code(status).send({error:status===429?"rate_limited":status===400?"invalid_request":status===413?"payload_too_large":"request_failed"});});
 registerRoutes(app,store,bus);
 const cleanup=setInterval(()=>store.cleanup(),60000);cleanup.unref();
 app.addHook("onClose",async()=>{clearInterval(cleanup);bus.removeAllListeners();store.close();});
 return{app,store};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 if(process.platform!=="win32")process.umask(0o077);
 const config=loadServerConfig();
 const {app}=await buildApp({dbPath:config.dbPath});
 const shutdown=()=>{void app.close().then(()=>process.exit(0));};
 process.once("SIGTERM",shutdown);process.once("SIGINT",shutdown);
 await app.listen({host:config.host,port:config.port});
}
