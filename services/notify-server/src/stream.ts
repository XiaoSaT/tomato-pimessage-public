import type {FastifyInstance,FastifyRequest} from "fastify";
import type {WebSocket} from "ws";
import {EventEmitter} from "node:events";
import type {StoredEvent} from "../../../packages/protocol/src/index.ts";
import type {Store} from "./db.ts";
import type {authentication} from "./auth.ts";
export function registerStream(app:FastifyInstance,store:Store,bus:EventEmitter,auth:ReturnType<typeof authentication>):void {
 app.get("/pi-notify/v1/stream",{websocket:true,preValidation:auth.role("subscriber"),
  schema:{querystring:{type:"object",additionalProperties:false,properties:{after:{type:"integer",minimum:0,maximum:Number.MAX_SAFE_INTEGER}}}}},
  (socket:WebSocket,req:FastifyRequest)=>{
   const identity=auth.get(req);const query=req.query as {after?:number};
   let live=true,alive=true,catching=true;const pending:StoredEvent[]=[];
   const send=(frame:unknown)=>{if(!live||socket.readyState!==1)return;if(socket.bufferedAmount>262144){socket.close(1008,"slow_client");return;}socket.send(JSON.stringify(frame));};
   const onEvent=(event:StoredEvent)=>{
    if(!store.active(identity.id)){socket.close(4003,"revoked");return;}
    if(catching)pending.push(event);else send({type:"event",event});
   };
   bus.on("event",onEvent);
   const page=store.history(query.after??0,1000);
   send({type:"hello",latestSeq:page.latestSeq,oldestSeq:page.oldestSeq,truncated:page.truncated});
   for(const event of page.events)send({type:"event",event});
   send({type:"caught_up",latestSeq:page.latestSeq,oldestSeq:page.oldestSeq,truncated:page.truncated});
   catching=false;
   for(const event of pending.filter(e=>e.seq>page.latestSeq).sort((a,b)=>a.seq-b.seq))send({type:"event",event});
   socket.on("pong",()=>{alive=true;});
   const timer=setInterval(()=>{
    if(!alive||!store.active(identity.id)){socket.close(4003,"connection_expired");return;}
    alive=false;if(socket.readyState===1)socket.ping();
   },25000);timer.unref();
   const cleanup=()=>{if(!live)return;live=false;clearInterval(timer);bus.off("event",onEvent);};
   socket.on("close",cleanup);socket.on("error",cleanup);
  });
}
