import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {loadConfig,muteProject,privateConfigPath} from "../src/config.ts";
import {hash,Lifecycle,type Context} from "../src/lifecycle.ts";
import {presenceRecord} from "../src/windows-presence.ts";
import type {NotifyEvent} from "../../protocol/src/index.ts";

test("loads disabled defaults, legacy/local JSON, private dotenv and process overrides in order",()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),"pimessage-layers-"));
 const write=(file:string,data:Record<string,unknown>)=>fs.writeFileSync(path.join(dir,file),JSON.stringify(data));
 try{
  const base=loadConfig(dir,{});
  assert.deepEqual([base.enabled,base.url,base.token,base.summaryLength,base.includeLabels],[false,"","",0,false]);
  assert.equal(path.basename(privateConfigPath(dir)),"config.local.json");
  write("config.json",{enabled:true,url:"https://notify.example.com/",token:"x".repeat(43),computer:"legacy",summaryLength:12});
  assert.equal(path.basename(privateConfigPath(dir)),"config.json");
  write("config.local.json",{computer:"local",includeLabels:true,summaryLength:18});
  fs.writeFileSync(path.join(dir,".env"),"TOMATO_PIMESSAGE_PUBLISHER_COMPUTER=dotenv\nTOMATO_PIMESSAGE_PUBLISHER_SUMMARY_LENGTH=22\n");
  const chosen=loadConfig(dir,{TOMATO_PIMESSAGE_PUBLISHER_COMPUTER:"environment"});
  assert.deepEqual([chosen.enabled,chosen.computer,chosen.includeLabels,chosen.summaryLength],[true,"environment",true,22]);
  assert.equal(muteProject(dir,"synthetic-project"),true);
  assert.deepEqual(loadConfig(dir,{}).mutedProjects,["synthetic-project"]);
  assert.equal(muteProject(dir,"synthetic-project"),false);
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir,"config.json"),"utf8")).computer,"legacy");
  const same=loadConfig(dir,{TOMATO_PIMESSAGE_PUBLISHER_URL:"https://notify.example.com/pi-notify"});
  assert.equal(same.token,"x".repeat(43));
  assert.throws(()=>loadConfig(dir,{TOMATO_PIMESSAGE_PUBLISHER_URL:"https://alternate.example.com"}),/invalid_publisher_settings/);
  assert.equal(loadConfig(dir,{TOMATO_PIMESSAGE_PUBLISHER_URL:"https://alternate.example.com",
   TOMATO_PIMESSAGE_PUBLISHER_TOKEN:"y".repeat(43)}).token,"y".repeat(43));
  assert.throws(()=>loadConfig(dir,{TOMATO_PIMESSAGE_PUBLISHER_ENABLED:"yes"}),/invalid_boolean_override/);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});

test("requires an explicit HTTPS destination and explicit opt-in; default events omit labels and text",()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),"pimessage-config-"));
 const write=(data:Record<string,unknown>)=>fs.writeFileSync(path.join(dir,"config.json"),JSON.stringify({token:"x".repeat(43),...data}));
 try{
  write({url:"https://notify.example.com:8443"});
  assert.equal(loadConfig(dir).enabled,false);
  assert.equal(loadConfig(dir).url,"https://notify.example.com:8443/pi-notify/");
  for(const url of ["","http://notify.example.com","https://user@notify.example.com","https://notify.example.com/pi-notify/?","https://notify.example.com/pi-notify/#","https://notify.example.com/unrelated/"]){
   write({enabled:true,url});
   assert.throws(()=>loadConfig(dir),Error);
  }
  write({enabled:true,url:"https://notify.example.com/pi-notify/"});
  const sent:NotifyEvent[]=[];
  const ctx:Context={cwd:path.join(dir,"synthetic-private-project"),sessionManager:{getSessionId:()=>"synthetic",getSessionName:()=>"synthetic-private-session"}};
  const heartbeat=presenceRecord(ctx,123,"synthetic-instance",1);
  assert.equal(heartbeat.labelHash,hash("synthetic-private-session - synthetic-private-project"));
  assert.equal(heartbeat.sessionId,hash("synthetic"));
  assert.equal(JSON.stringify(heartbeat).includes("synthetic-private"),false);
  const life=new Lifecycle(event=>sent.push(event),()=>loadConfig(dir));
  life.begin(ctx);life.message({role:"assistant",content:[{type:"text",text:"synthetic-private-reply"}]});life.settle(ctx);
  assert.deepEqual(sent.map(({project,session,summary})=>({project,session,summary})),[{project:"Pi 项目",session:"Pi 会话",summary:""}]);
  write({enabled:true,url:"https://notify.example.com/pi-notify/",includeLabels:true,summaryLength:50});
  life.begin(ctx);life.message({role:"assistant",content:[{type:"text",text:"synthetic-private-reply"}]});life.settle(ctx);
  assert.deepEqual(sent.map(event=>event.summary),["","synthetic-private-reply"]);
  assert.equal(sent[1]?.project,"synthetic-private-project");
  life.close();
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
