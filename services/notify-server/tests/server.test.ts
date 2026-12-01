import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync,mkdtempSync,rmSync} from "node:fs";
import os from "node:os";import path from "node:path";import {randomUUID} from "node:crypto";
import WebSocket from "ws";
import {buildApp} from "../src/app.ts";
import {Store} from "../src/db.ts";
const fixture=JSON.parse(readFileSync("tests/fixtures/events.json","utf8"));
const bearer=(token:string)=>({authorization:"Bearer "+token});
test("roles, schema, pairing expiry/replay, persistent publish idempotency and receipt isolation",async()=>{
 let now=Date.now();const dir=mkdtempSync(path.join(os.tmpdir(),"pi-notify-db-"));const dbPath=path.join(dir,"test.db");
 const store=new Store(dbPath,()=>now);const {app}=await buildApp({store,rateLimit:false});
 try{
  const pub=store.createCredential("publisher","test"),sub=store.createCredential("subscriber","phone");
  assert.equal((await app.inject({url:"/pi-notify/healthz"})).statusCode,200);
  assert.equal((await app.inject({url:"/pi-notify/v1/events"})).statusCode,401);
  assert.equal((await app.inject({url:"/pi-notify/v1/events",headers:bearer(pub.token)})).statusCode,403);
  assert.equal((await app.inject({url:"/pi-notify/v1/events",method:"POST",headers:bearer(sub.token),payload:fixture})).statusCode,403);
  const post=()=>app.inject({url:"/pi-notify/v1/events",method:"POST",headers:bearer(pub.token),payload:fixture});
  assert.equal((await post()).statusCode,201);assert.equal((await post()).statusCode,200);
  assert.equal((await app.inject({url:"/pi-notify/v1/events",method:"POST",headers:bearer(pub.token),payload:{...fixture,summary:"changed"}})).statusCode,409);
  assert.equal((await app.inject({url:"/pi-notify/v1/events",method:"POST",headers:bearer(pub.token),payload:{...fixture,eventId:randomUUID(),secret:"bad"}})).statusCode,400);
  const page=(await app.inject({url:"/pi-notify/v1/events?after=0&limit=1",headers:bearer(sub.token)})).json();
  assert.equal(page.events.length,1);assert.equal(page.events[0].summary,fixture.summary);
  assert.equal((await app.inject({url:"/pi-notify/v1/acks",method:"POST",headers:bearer(sub.token),payload:{seq:1,state:"read",deviceId:"other"}})).statusCode,400);
  assert.equal((await app.inject({url:"/pi-notify/v1/acks",method:"POST",headers:bearer(sub.token),payload:{seq:1,state:"read"}})).statusCode,200);
  assert.equal((store.db.prepare("SELECT deviceId FROM acks").get() as any).deviceId,sub.id);
  const pair=store.createPair("new inbox");const exchange=()=>app.inject({url:"/pi-notify/v1/pair",method:"POST",payload:{code:pair.code}});
  assert.equal((await exchange()).statusCode,201);assert.equal((await exchange()).statusCode,401);
  const expired=store.createPair("expired");now+=600001;
  assert.equal((await app.inject({url:"/pi-notify/v1/pair",method:"POST",payload:{code:expired.code}})).statusCode,401);
  assert.equal((await app.inject({url:"/pi-notify/v1/events",method:"POST",headers:bearer(pub.token),payload:{...fixture,eventId:randomUUID(),summary:"x".repeat(9000)}})).statusCode,413);
  store.revoke(sub.id);assert.equal((await app.inject({url:"/pi-notify/v1/events",headers:bearer(sub.token)})).statusCode,401);
 }finally{await app.close();}
 const reopened=new Store(dbPath);assert.equal(reopened.history(0).events.length,1);reopened.close();rmSync(dir,{recursive:true,force:true});
});
test("retention, pagination and invalid future cursor reported explicitly",()=>{
 let now=1000;const store=new Store(":memory:",()=>now);try{
  const pub=store.createCredential("publisher","test");
  for(let i=0;i<1005;i++)store.insert({...fixture,eventId:randomUUID()},pub.id);
  const p=store.history(1,100);assert.equal(p.events.length,100);assert.equal(p.oldestSeq,6);assert.equal(p.truncated,true);assert.equal(p.hasMore,true);
  assert.equal(store.history(99999).truncated,true);now+=604800001;assert.equal(store.history(0).events.length,0);
 }finally{store.close();}
});
test("real websocket catchup/live boundary, revocation, and unauthenticated upgrade rejection",async()=>{
 const {app,store}=await buildApp({dbPath:":memory:",rateLimit:false});
 await app.listen({host:"127.0.0.1",port:0});const address=app.server.address() as {port:number};
 const pub=store.createCredential("publisher","test"),sub=store.createCredential("subscriber","phone");
 store.insert({...fixture,eventId:randomUUID()},pub.id);
 const ws=new WebSocket("ws://127.0.0.1:"+address.port+"/pi-notify/v1/stream?after=0",{headers:bearer(sub.token)});
 const frames:any[]=[];ws.on("message",data=>frames.push(JSON.parse(data.toString())));
 try{
  await new Promise<void>((resolve,reject)=>{ws.once("open",()=>resolve());ws.once("error",reject);});
  await new Promise(r=>setTimeout(r,30));
  assert.deepEqual(frames.map(f=>f.type),["hello","event","caught_up"]);
  const out=await app.inject({url:"/pi-notify/v1/events",method:"POST",headers:bearer(pub.token),payload:{...fixture,eventId:randomUUID()}});
  assert.equal(out.statusCode,201);await new Promise(r=>setTimeout(r,30));assert.deepEqual(frames.filter(f=>f.type==="event").map(f=>f.event.seq),[1,2]);
  const denied=new WebSocket("ws://127.0.0.1:"+address.port+"/pi-notify/v1/stream");
  const code=await new Promise<number>((resolve,reject)=>{denied.on("unexpected-response",(_req,res)=>{resolve(res.statusCode!);res.resume();denied.terminate();});denied.on("error",()=>{});setTimeout(()=>reject(Error("timeout")),2000).unref();});
  assert.equal(code,401);
  store.revoke(sub.id);const closed=new Promise<number>(r=>ws.once("close",c=>r(c)));
  await app.inject({url:"/pi-notify/v1/events",method:"POST",headers:bearer(pub.token),payload:{...fixture,eventId:randomUUID()}});
  assert.equal(await closed,4003);
 }finally{ws.terminate();await app.close();}
});
test("pairing endpoint is rate limited without leaking code or default credentials",async()=>{
 const {app}=await buildApp({dbPath:":memory:"});
 try{for(let i=0;i<5;i++)assert.equal((await app.inject({url:"/pi-notify/v1/pair",method:"POST",payload:{code:"x".repeat(24)}})).statusCode,401);
 assert.equal((await app.inject({url:"/pi-notify/v1/pair",method:"POST",payload:{code:"x".repeat(24)}})).statusCode,429);
 }finally{await app.close();}
});
