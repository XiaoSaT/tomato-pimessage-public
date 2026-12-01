import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";import os from "node:os";import path from "node:path";
import {randomUUID} from "node:crypto";
import {Outbox} from "../src/transport.ts";
import type {Config} from "../src/config.ts";
import type {NotifyEvent} from "../../protocol/src/index.ts";
const base:NotifyEvent={version:1,eventId:"1".repeat(64),kind:"ready",project:"测试",projectId:"a".repeat(64),session:"测试",sessionId:"b".repeat(64),computer:"电脑",occurredAt:1,elapsedMs:0,summary:"合成"};
const cfg:Config={enabled:true,url:"https://example.invalid/pi-notify/",token:"x".repeat(43),computer:"电脑",summaryLength:200,notifyCancelled:false,mutedProjects:[]};
function setup(fetcher:typeof fetch) {const dir=fs.mkdtempSync(path.join(os.tmpdir(),"pi-notify-"));let now=100;const c={...cfg,mutedProjects:[] as string[]};const q=new Outbox(dir,()=>c,fetcher,()=>now);return {dir,q,c,tick:(ms:number)=>now+=ms,async close(){await q.stop();fs.rmSync(dir,{recursive:true,force:true});}};}
const flush=()=>new Promise(r=>setTimeout(r,25));
test("publishing dedups immutable outbox and sends only a bearer header",async()=>{
 let sent=0;const x=setup((async(url,init)=>{sent++;assert.ok(String(url).endsWith("/pi-notify/v1/events"));assert.equal(new Headers(init?.headers).get("authorization"),"Bearer "+cfg.token);return new Response("{}",{status:201});}) as typeof fetch);
 try{x.q.enqueue(base);x.q.enqueue(base);await flush();assert.equal(sent,1);assert.equal(x.q.pending(),0);assert.equal(x.q.status.accepted,1);}finally{await x.close();}
});
test("network failure retained, survives restart and retries; no queue order inversion",async()=>{
 let online=false;const order:string[]=[];const fetcher=(async(_u,init)=>{if(!online)throw Error("offline");order.push(JSON.parse(String(init?.body)).kind);return new Response("{}");}) as typeof fetch;
 const x=setup(fetcher);try{x.q.enqueue({...base,kind:"waiting"});await flush();x.q.enqueue({...base,eventId:"2".repeat(64),kind:"waiting_resolved",relatesTo:base.eventId});assert.equal(x.q.pending(),2);online=true;x.tick(5000);await x.q.pump();assert.deepEqual(order,["waiting","waiting_resolved"]);assert.equal(x.q.pending(),0);}finally{await x.close();}
});
test("401 blocks requests until token rotates; muted content purged",async()=>{
 let n=0;const x=setup((async()=>{n++;return new Response("",{status:n===1?401:201});}) as typeof fetch);
 try{x.q.enqueue(base);await flush();await x.q.pump();assert.equal(n,1);x.c.token="y".repeat(43);await x.q.pump();assert.equal(n,2);
 x.c.mutedProjects=[base.projectId];x.q.enqueue({...base,eventId:randomUUID()});assert.equal(x.q.pending(),0);
 }finally{await x.close();}
});
test("changing HTTPS servers never forwards queued messages to the new server",async()=>{
 let attempts=0;const x=setup((async()=>{attempts++;throw Error("offline");}) as typeof fetch);
 try{
  x.q.enqueue(base);await flush();assert.equal(x.q.pending(),1);
  x.c.url="https://other.example.com/pi-notify/";x.tick(6000);await x.q.pump();
  assert.equal(attempts,1);assert.equal(x.q.pending(),0);
 }finally{await x.close();}
});
test("429 wait is bounded; expired records are visibly dropped",async()=>{
 const x=setup((async()=>new Response("",{status:429,headers:{"retry-after":"999999"}})) as typeof fetch);
 try{x.q.enqueue(base);await flush();assert.equal(x.q.status.lastError,"rate_limited");x.tick(86400001);await x.q.pump();assert.equal(x.q.pending(),0);assert.equal(x.q.status.dropped,1);}finally{await x.close();}
});
