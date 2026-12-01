import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";import os from "node:os";import path from "node:path";
import {request} from "node:https";import {pathToFileURL} from "node:url";
import WebSocket from "ws";
import {buildApp} from "../../services/notify-server/src/app.ts";
import {Outbox} from "../../packages/pi-extension/src/transport.ts";
import {Lifecycle,type Context} from "../../packages/pi-extension/src/lifecycle.ts";
const tlsDir=process.env.TOMATO_PIMESSAGE_TEST_TLS_DIR;
if(!tlsDir)throw Error("Run this suite with npm run test:e2e.");
const cert=fs.readFileSync(path.join(tlsDir,"cert.pem")),key=fs.readFileSync(path.join(tlsDir,"key.pem"));
function trustedFetch(ca:Buffer):typeof fetch{
 return ((input:any,init:any={})=>new Promise<Response>((resolve,reject)=>{
  const req=request(new URL(String(input)),{method:init.method||"GET",headers:Object.fromEntries(new Headers(init.headers).entries()),ca,signal:init.signal},res=>{
   const buffers:Buffer[]=[];let bytes=0;
   res.on("data",(b:Buffer)=>{bytes+=b.length;if(bytes>1048576){req.destroy(Error("response_too_large"));return;}buffers.push(b);});
   res.on("end",()=>resolve(new Response(Buffer.concat(buffers),{status:res.statusCode,headers:res.headers as Record<string,string>})));
  });
  req.on("error",reject);if(init.body)req.write(init.body);req.end();
 })) as typeof fetch;
}
async function until(predicate:()=>boolean,ms=5000){const end=Date.now()+ms;while(!predicate()){if(Date.now()>end)throw Error("Timed out waiting for synthetic delivery");await new Promise(r=>setTimeout(r,20));}}
test("real verified HTTPS + WSS, durable outage recovery, resume cursor, acknowledgements and TLS rejection",async()=>{
 const {app,store}=await buildApp({dbPath:":memory:",https:{key,cert},rateLimit:false});
 await app.listen({host:"127.0.0.1",port:0});
 const base="https://127.0.0.1:"+(app.server.address() as {port:number}).port+"/pi-notify/";
 const pub=store.createCredential("publisher","synthetic-pc"),sub=store.createCredential("subscriber","synthetic-subscriber");
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),"pi-notify-e2e-"));const f=trustedFetch(cert);let online=false,now=Date.now();
 const c={enabled:true,url:base,token:pub.token,computer:"synthetic",summaryLength:200,notifyCancelled:false,mutedProjects:[] as string[]};
 const q=new Outbox(dir,()=>c,((u,i)=>online?f(u,i):Promise.reject(Error("synthetic outage"))) as typeof fetch,()=>now);
 const ctx:Context={cwd:dir,sessionManager:{getSessionId:()=>"e2e",getSessionName:()=>"synthetic",getLeafId:()=>"leaf-1"}};
 const life=new Lifecycle(e=>q.enqueue(e),()=>c);
 const frames:any[]=[];const ws=new WebSocket(base.replace("https:","wss:")+"v1/stream?after=0",{ca:cert,headers:{authorization:"Bearer "+sub.token}});
 ws.on("message",data=>frames.push(JSON.parse(data.toString())));
 try{
  await new Promise<void>((resolve,reject)=>{ws.once("open",()=>resolve());ws.once("error",reject);});
  await assert.rejects(()=>fetch(base+"healthz")); // Untrusted test CA must NOT be accepted by default.
  assert.equal((await f(base+"healthz")).status,200);
  life.begin(ctx);life.message({role:"assistant",content:[{type:"text",text:"合成结果 token=test-secret ```privateCode```"}]});life.settle(ctx);
  await until(()=>q.status.lastError==="network_unavailable");assert.equal(q.pending(),1);
  online=true;now+=6000;await q.pump();await until(()=>frames.some(x=>x.type==="event"));
  const event=frames.find(x=>x.type==="event").event;
  assert.equal(event.kind,"ready");assert.ok(!event.summary.includes("test-secret"));assert.ok(!event.summary.includes("privateCode"));
  assert.equal(q.pending(),0);
  const ack=await f(base+"v1/acks",{method:"POST",headers:{authorization:"Bearer "+sub.token,"content-type":"application/json"},body:JSON.stringify({seq:event.seq,state:"received"})});
  assert.equal(ack.status,200);
  const resumed:any[]=[];const resume=new WebSocket(base.replace("https:","wss:")+"v1/stream?after="+event.seq,{ca:cert,headers:{authorization:"Bearer "+sub.token}});
  resume.on("message",d=>resumed.push(JSON.parse(d.toString())));
  await until(()=>resumed.some(x=>x.type==="caught_up"));assert.equal(resumed.filter(x=>x.type==="event").length,0);resume.terminate();
  const denied=await f(base+"v1/events",{headers:{authorization:"Bearer "+pub.token}});assert.equal(denied.status,403);
 }finally{life.close();await q.stop();ws.terminate();await app.close();fs.rmSync(dir,{recursive:true,force:true});}
});
const host=process.env.PI_HOST_DIR;
test("official Pi source loader + ExtensionRunner emit real UI prompt lifecycle without a model or global settings",{skip:!host&&"Set PI_HOST_DIR to the installed Pi package root"},async()=>{
 if(!host)throw Error("PI_HOST_DIR required");
 const load=await import(pathToFileURL(path.join(host,"dist/core/extensions/loader.js")).href);
 const {ExtensionRunner}=await import(pathToFileURL(path.join(host,"dist/core/extensions/runner.js")).href);
 const {SessionManager}=await import(pathToFileURL(path.join(host,"dist/core/session-manager.js")).href);
 const {app,store}=await buildApp({dbPath:":memory:",https:{key,cert},rateLimit:false});
 await app.listen({host:"127.0.0.1",port:0});
 const base="https://127.0.0.1:"+(app.server.address() as {port:number}).port+"/pi-notify/";
 const pub=store.createCredential("publisher","synthetic"),dir=fs.mkdtempSync(path.join(os.tmpdir(),"pi-notify-host-e2e-"));
 const oldDir=process.env.TOMATO_PIMESSAGE_CONFIG_DIR,oldFetch=globalThis.fetch;process.env.TOMATO_PIMESSAGE_CONFIG_DIR=dir;globalThis.fetch=trustedFetch(cert);
 fs.writeFileSync(path.join(dir,"config.json"),JSON.stringify({url:base,token:pub.token,enabled:true,summaryLength:200,computer:"synthetic"}));
 let runner:any;const errors:any[]=[];
 try {
  const loaded=await load.loadExtensions([path.resolve("packages/pi-extension/src/index.ts")],dir);
  assert.deepEqual(loaded.errors,[]);assert.equal(loaded.extensions.length,1);
  const manager=SessionManager.inMemory(dir);
  runner=new ExtensionRunner(loaded.extensions,loaded.runtime,dir,manager,{});
  runner.onError((e:any)=>errors.push(e));
  let resolveDialog:((v:boolean)=>void)|undefined;
  runner.setUIContext({...runner.getUIContext(),confirm:()=>new Promise<boolean>(r=>resolveDialog=r),notify:()=>{}},"tui");
  await runner.emit({type:"session_start",reason:"startup"});
  await runner.emitBeforeAgentStart({messageType:"user",prompt:"合成测试，无模型调用"},{cwd:dir,selectedTools:[],skills:[],contextFiles:[]});
  const dialog=runner.createContext().ui.confirm("合成确认","仅验证宿主 UI 事件");
  await until(()=>store.history(0).events.some(x=>x.kind==="waiting"));
  resolveDialog!(true);assert.equal(await dialog,true);
  const message={role:"assistant",content:[{type:"text",text:"合成回答完成"}],stopReason:"stop",api:"synthetic",provider:"synthetic",model:"synthetic",timestamp:Date.now()};
  manager.appendMessage(message);await runner.emitMessageEnd({type:"message_end",message});
  await runner.emit({type:"agent_settled",aborted:false});
  await until(()=>store.history(0).events.some(x=>x.kind==="ready"));
  assert.deepEqual(store.history(0).events.map(x=>x.kind),["waiting","waiting_resolved","ready"]);
  assert.equal(store.history(0).events.at(-1)!.summary,"合成回答完成");
  assert.ok(runner.getCommand("pimessage"));assert.deepEqual(errors,[]);
 }finally{
  if(runner)await runner.emit({type:"session_shutdown",reason:"quit"});
  globalThis.fetch=oldFetch;if(oldDir===undefined)delete process.env.TOMATO_PIMESSAGE_CONFIG_DIR;else process.env.TOMATO_PIMESSAGE_CONFIG_DIR=oldDir;
  await app.close();fs.rmSync(dir,{recursive:true,force:true});
 }
});
