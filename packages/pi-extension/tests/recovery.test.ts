import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";import os from "node:os";import path from "node:path";import {randomUUID} from "node:crypto";
import {Outbox} from "../src/transport.ts";
const cfg={enabled:true,url:"https://example.invalid/pi-notify/",token:"x".repeat(43),computer:"电脑",summaryLength:200,notifyCancelled:false,mutedProjects:[] as string[]};
const event={version:1 as const,eventId:randomUUID(),kind:"ready" as const,project:"synthetic",projectId:"a".repeat(64),session:"s",sessionId:"b".repeat(64),computer:"pc",occurredAt:Date.now(),elapsedMs:0,summary:"synthetic"};
test("restart replays persisted queue, two workers remain safe under duplicate acceptance",async()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),"pi-notify-recover-"));let now=Date.now();const first=new Outbox(dir,()=>cfg,(async()=>{throw Error();}) as typeof fetch,()=>now);
 first.enqueue(event);await new Promise(r=>setTimeout(r,20));await first.stop();assert.equal(first.pending(),1);now+=5000;
 const ids=new Set<string>();const good=(async(_u,init)=>{ids.add(JSON.parse(String(init?.body)).eventId);return new Response("{}");}) as typeof fetch;
 const a=new Outbox(dir,()=>cfg,good,()=>now),b=new Outbox(dir,()=>cfg,good,()=>now);
 try{await Promise.all([a.pump(),b.pump()]);assert.equal(a.pending(),0);assert.equal(ids.size,1);}
 finally{await a.stop();await b.stop();fs.rmSync(dir,{recursive:true,force:true});}
});
test("queue bounded at 100, 5xx retained; global disable purges unsent records",async()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),"pi-notify-limit-"));const c={...cfg};const q=new Outbox(dir,()=>c,(async()=>new Response("",{status:503})) as typeof fetch);
 try{for(let i=0;i<105;i++)q.enqueue({...event,eventId:randomUUID()});await new Promise(r=>setTimeout(r,20));assert.equal(q.pending(),100);assert.equal(q.status.dropped,5);
 c.enabled=false;await q.pump();assert.equal(q.pending(),0);
 }finally{await q.stop();fs.rmSync(dir,{recursive:true,force:true});}
});
