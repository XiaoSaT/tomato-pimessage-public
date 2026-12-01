import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";import os from "node:os";import path from "node:path";
import extension from "../src/index.ts";
test("extension factory is inert; registered host hooks work without UI and cleanly shut down",async()=>{
 const parent=fs.mkdtempSync(path.join(os.tmpdir(),"pi-notify-host-")),dir=path.join(parent,"private");
 const old=process.env.TOMATO_PIMESSAGE_CONFIG_DIR;process.env.TOMATO_PIMESSAGE_CONFIG_DIR=dir;
 const handlers=new Map<string,Function>(),commands=new Map<string,any>();const sent:any[]=[];const oldFetch=globalThis.fetch;
 globalThis.fetch=(async(_url,init)=>{sent.push(JSON.parse(String(init?.body)));return new Response("{}");}) as typeof fetch;
 try {
  extension({on:(name,fn)=>handlers.set(name,fn),registerCommand:(name,cmd)=>commands.set(name,cmd)});
  assert.equal(fs.existsSync(dir),false);
  fs.mkdirSync(dir);fs.writeFileSync(path.join(dir,"config.json"),JSON.stringify({url:"https://example.invalid/pi-notify/",token:"x".repeat(43),enabled:true,summaryLength:200,windowsJump:true,computer:"synthetic"}));
  const ctx={cwd:parent,hasUI:false,ui:{notify:()=>{throw Error("headless UI called");}},sessionManager:{getSessionId:()=>"s",getSessionName:()=>"test",getLeafId:()=>"leaf"}};
  await handlers.get("session_start")!({},ctx);
  const heartbeat=path.join(dir,"presence",`${process.pid}.json`);
  if(process.platform==="win32"){
   const record=JSON.parse(fs.readFileSync(heartbeat,"utf8"));
   assert.equal(record.pid,process.pid);
   assert.match(record.projectId,/^[0-9a-f]{64}$/);
   assert.equal("cwd" in record,false);
   assert.equal("name" in record,false);
  }
  handlers.get("before_agent_start")!({},ctx);handlers.get("message_end")!({message:{role:"assistant",content:[{type:"text",text:"合成回复"}]}},ctx);
  handlers.get("agent_settled")!({aborted:false},ctx);await new Promise(r=>setTimeout(r,30));
  assert.equal(sent.length,1);assert.equal(sent[0].summary,"合成回复");
  await commands.get("pimessage").handler("off",ctx);
  await handlers.get("session_shutdown")!({},ctx);
  assert.equal(fs.existsSync(heartbeat),false);
 }finally{globalThis.fetch=oldFetch;if(old===undefined)delete process.env.TOMATO_PIMESSAGE_CONFIG_DIR;else process.env.TOMATO_PIMESSAGE_CONFIG_DIR=old;fs.rmSync(parent,{recursive:true,force:true});}
});
