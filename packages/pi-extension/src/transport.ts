import fs from "node:fs";
import path from "node:path";
import {createHash,randomUUID} from "node:crypto";
import type {NotifyEvent} from "../../protocol/src/index.ts";
import type {Config} from "./config.ts";
import {atomicJson} from "./config.ts";
interface RecordItem {event:NotifyEvent;destination:string;createdAt:number;order:number;attempt:number;nextAt:number;}
const destination=(url:string)=>createHash("sha256").update(url).digest("hex");
export class Outbox {
 private timer:ReturnType<typeof setInterval>|undefined;private busy=false;private stopped=false;
 private controller:AbortController|undefined;private blockedToken="";private serial=0;
 private statusFile:string;
 status={accepted:0,dropped:0,lastError:"",lastAcceptedAt:0};
 constructor(private dir:string,private config:()=>Config,private fetcher:typeof fetch=fetch,private now=Date.now){
  fs.mkdirSync(dir,{recursive:true,mode:0o700});this.statusFile=path.join(dir,"status-"+process.pid+"-"+randomUUID()+".json");
 }
 private items():Array<{file:string;data:RecordItem}> {
  const result:Array<{file:string;data:RecordItem}>=[];
  for(const name of fs.readdirSync(this.dir).filter(n=>/^[a-f0-9-]{32,64}\.json$/.test(n))){
   const file=path.join(this.dir,name);
   try{const data=JSON.parse(fs.readFileSync(file,"utf8")) as RecordItem;
    if(!data.event?.eventId||!Number.isFinite(data.createdAt)||!Number.isFinite(data.order))throw Error();
    result.push({file,data});
   }catch{this.remove(file);this.status.dropped++;}
  }
  return result.sort((a,b)=>a.data.order-b.data.order);
 }
 private remove(file:string):void{try{fs.unlinkSync(file);}catch{}}
 private saveStatus():void{try{atomicJson(this.statusFile,{...this.status,updatedAt:this.now()});}catch{}}
 enqueue(event:NotifyEvent):void {
  const c=this.config();if(!c.enabled||c.mutedProjects.includes(event.projectId))return;
  const file=path.join(this.dir,event.eventId+".json");
  if(fs.existsSync(file))return;
  atomicJson(file,{event,destination:destination(c.url),createdAt:this.now(),order:this.now()*1000+(this.serial++%1000),attempt:0,nextAt:0} satisfies RecordItem);
  for(const old of this.items().slice(0,-100)){this.remove(old.file);this.status.dropped++;}
  this.saveStatus();void this.pump().catch(()=>{this.status.lastError="queue_error";this.saveStatus();});
 }
 start():void {if(this.timer)return;this.stopped=false;this.timer=setInterval(()=>{void this.pump().catch(()=>{this.status.lastError="queue_error";});},1000);this.timer.unref();void this.pump().catch(()=>{});}
 pending():number{return this.items().length;}
 purge(predicate:(event:NotifyEvent)=>boolean):void{for(const x of this.items())if(predicate(x.data.event))this.remove(x.file);}
 async pump():Promise<void>{
  if(this.busy||this.stopped)return;this.busy=true;
  try{
   for(const {file,data} of this.items()){
    if(this.stopped || !fs.existsSync(file))continue;
    const c=this.config();
    const target=destination(c.url);
    if(!c.enabled||c.mutedProjects.includes(data.event.projectId)||data.destination!==target){this.remove(file);continue;}
    if(this.blockedToken===target+":"+c.token)break;
    if(this.now()-data.createdAt>86400000){this.remove(file);this.status.dropped++;continue;}
    if(data.nextAt>this.now())break; // preserve waiting/resolved order
    this.controller=new AbortController();
    const timeout=setTimeout(()=>this.controller?.abort(),5000);timeout.unref();
    let retryMs=0;
    try{
     const response=await this.fetcher(new URL("v1/events",c.url),{method:"POST",headers:{"Authorization":"Bearer "+c.token,"Content-Type":"application/json"},body:JSON.stringify(data.event),signal:this.controller.signal,redirect:"error"});
     // Consume only a small bounded response; do not include raw response bodies in errors.
     if(response.body)await response.body.cancel();
     if(response.ok){this.remove(file);this.status.accepted++;this.status.lastAcceptedAt=this.now();this.status.lastError="";continue;}
     if(response.status===401||response.status===403){this.blockedToken=target+":"+c.token;this.status.lastError="unauthorized";break;}
     if(response.status>=400&&response.status<500&&response.status!==429){this.remove(file);this.status.dropped++;this.status.lastError="invalid_request";continue;}
     if(response.status===429){const raw=response.headers.get("retry-after");const seconds=Number(raw);retryMs=Number.isFinite(seconds)?Math.min(60000,Math.max(1000,seconds*1000)):5000;}
     this.status.lastError=response.status===429?"rate_limited":"server_unavailable";
    }catch{this.status.lastError=this.stopped?"stopped":"network_unavailable";}
    finally{clearTimeout(timeout);this.controller=undefined;}
    if(this.stopped)break;
    data.attempt++;data.nextAt=this.now()+(retryMs||Math.min(60000,1000*2**Math.min(6,data.attempt-1)));
    if(fs.existsSync(file))atomicJson(file,data);break;
   }
  }catch{this.status.lastError="configuration_or_queue_error";}
  finally{this.busy=false;this.saveStatus();}
 }
 async stop():Promise<void>{this.stopped=true;if(this.timer)clearInterval(this.timer);this.timer=undefined;this.controller?.abort();const end=Date.now()+1000;while(this.busy&&Date.now()<end)await new Promise(r=>setTimeout(r,10));this.saveStatus();}
}
