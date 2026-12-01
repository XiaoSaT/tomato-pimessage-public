import type {FastifyInstance} from "fastify";
import type {EventEmitter} from "node:events";
import {eventSchema,type NotifyEvent} from "../../../packages/protocol/src/index.ts";
import type {Store} from "./db.ts";
import {authentication} from "./auth.ts";
import {registerStream} from "./stream.ts";
export function registerRoutes(app:FastifyInstance,store:Store,bus:EventEmitter):void {
 const auth=authentication(store);
 app.addHook("onSend",async(_req,reply,payload)=>{reply.header("cache-control","no-store").header("x-content-type-options","nosniff");return payload;});
 app.get("/pi-notify/healthz",async()=>({status:"ok"}));
 app.post("/pi-notify/v1/pair",{config:{rateLimit:{max:5,timeWindow:"1 minute"}},schema:{body:{
  type:"object",additionalProperties:false,required:["code"],properties:{code:{type:"string",pattern:"^[A-Za-z0-9_-]{24}$"}}}}},
  async(req,reply)=>{const result=store.pair((req.body as {code:string}).code);if(!result)return reply.code(401).send({error:"invalid_or_expired_code"});return reply.code(201).send(result);});
 app.post("/pi-notify/v1/events",{preValidation:auth.role("publisher"),config:{rateLimit:{max:120,timeWindow:"1 minute"}},schema:{body:eventSchema}},
  async(req,reply)=>{
   const event=req.body as NotifyEvent;
   if((event.kind==="waiting_resolved")!==Boolean(event.relatesTo))return reply.code(400).send({error:"invalid_relation"});
   const result=store.insert(event,auth.get(req).id);if(!result)return reply.code(409).send({error:"event_id_conflict"});
   if(!result.duplicate)bus.emit("event",result.event);
   return reply.code(result.duplicate?200:201).send({seq:result.event.seq,status:"accepted",duplicate:result.duplicate});
  });
 app.get("/pi-notify/v1/events",{preValidation:auth.role("subscriber"),schema:{querystring:{
  type:"object",additionalProperties:false,properties:{after:{type:"integer",minimum:0,maximum:Number.MAX_SAFE_INTEGER},limit:{type:"integer",minimum:1,maximum:100}}}}},
  async(req)=>{const q=req.query as {after?:number;limit?:number};return store.history(q.after??0,q.limit??100);});
 app.post("/pi-notify/v1/acks",{preValidation:auth.role("subscriber"),schema:{body:{
  type:"object",additionalProperties:false,required:["seq","state"],properties:{seq:{type:"integer",minimum:1,maximum:Number.MAX_SAFE_INTEGER},state:{type:"string",enum:["received","read"]}}}}},
  async(req,reply)=>{const {seq,state}=req.body as {seq:number;state:"received"|"read"};if(!store.ack(auth.get(req).id,seq,state))return reply.code(404).send({error:"event_expired"});return{status:"recorded"};});
 registerStream(app,store,bus,auth);
}
