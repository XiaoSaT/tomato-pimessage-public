import fs from "node:fs";
import path from "node:path";
import {randomUUID} from "node:crypto";
import {atomicJson,type Config} from "./config.ts";
import {hash,projectId,type Context} from "./lifecycle.ts";

/** Local-only matching data; no title, directory or raw session ID is persisted. */
export function presenceRecord(ctx:Context,pid:number,instanceId:string,updatedAt:number){
 const folder=path.basename(ctx.cwd),name=ctx.sessionManager.getSessionName();
 const label=(name ? `${name} - ${folder}` : folder).trim();
 return {version:1,pid,instanceId,projectId:projectId(ctx.cwd),sessionId:hash(ctx.sessionManager.getSessionId()),labelHash:hash(label),updatedAt};
}

export class WindowsPresence {
 private readonly instanceId=randomUUID();
 private readonly dir:string;
 private readonly file:string;
 private timer:ReturnType<typeof setInterval>|undefined;
 constructor(configDir:string,private cfg:()=>Config){
  this.dir=path.join(configDir,"presence");
  this.file=path.join(this.dir,`${process.pid}.json`);
 }
 start(ctx:Context){
  if(process.platform!=="win32"||this.timer)return;
  this.refresh(ctx);
  this.timer=setInterval(()=>this.refresh(ctx),2000);
  this.timer.unref();
 }
 refresh(ctx:Context){
  if(process.platform!=="win32")return;
  try{
   if(this.cfg().windowsJump!==true){this.remove();return;}
   fs.mkdirSync(this.dir,{recursive:true,mode:0o700});
   if(fs.lstatSync(this.dir).isSymbolicLink())return;
   atomicJson(this.file,presenceRecord(ctx,process.pid,this.instanceId,Date.now()));
  }catch{/* Optional local integration must not affect Pi. */}
 }
 private remove(){
  try{
   if(fs.lstatSync(this.dir).isSymbolicLink())return;
   if(JSON.parse(fs.readFileSync(this.file,"utf8")).instanceId===this.instanceId)fs.unlinkSync(this.file);
  }catch{}
 }
 stop(){
  if(this.timer)clearInterval(this.timer);
  this.timer=undefined;
  if(process.platform==="win32")this.remove();
 }
}
