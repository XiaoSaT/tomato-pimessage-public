import path from "node:path";
import {createHash,randomUUID} from "node:crypto";
import type {NotifyEvent} from "../../protocol/src/index.ts";
import {summary} from "./summary.ts";
import type {Config} from "./config.ts";
export interface Context {
 cwd:string; hasUI?:boolean;
 sessionManager:{getSessionId():string;getSessionName():string|undefined;getLeafId?():string|null;};
 ui?:{notify(message:string,type?:"info"|"warning"|"error"):void};
}
export interface Assistant {role:string;content?:Array<{type:string;text?:string}>;stopReason?:string;}
export const hash=(value:string)=>createHash("sha256").update(value).digest("hex");
export function projectId(cwd:string):string {
 let normalized=path.resolve(cwd).replace(/\\/g,"/").replace(/\/$/,"");
 if(process.platform==="win32")normalized=normalized.toLowerCase();
 return hash(normalized);
}
export class Lifecycle {
 private running=false; private started=0; private cycle=""; private last:Assistant|undefined;
 private waiting:{id:string;title:string;timer?:ReturnType<typeof setTimeout>;sent:boolean}|undefined;
 private settled=new Set<string>(); enabled=true;
 constructor(private emit:(event:NotifyEvent)=>void,private config:()=>Config,private now=Date.now,private waitMs=1500){}
 begin(ctx:Context):void {
  if(!this.running){this.running=true;this.started=this.now();this.cycle=randomUUID();this.last=undefined;}
 }
 message(message:Assistant):void {if(this.running&&message.role==="assistant")this.last=message;}
 private allowed(ctx:Context):boolean {
  const c=this.config();return this.enabled&&c.enabled&&!c.mutedProjects.includes(projectId(ctx.cwd));
 }
 private event(ctx:Context,kind:NotifyEvent["kind"],id:string,text:string,relatesTo?:string):NotifyEvent {
  const c=this.config();return {version:1,eventId:id,kind,project:c.includeLabels?summary(path.basename(ctx.cwd),100):"Pi 项目",projectId:projectId(ctx.cwd),
   session:c.includeLabels?summary(ctx.sessionManager.getSessionName()||"Pi 会话",100):"Pi 会话",sessionId:hash(ctx.sessionManager.getSessionId()),
   computer:summary(c.computer,80),occurredAt:this.now(),elapsedMs:Math.max(0,Math.min(31536000000,this.now()-this.started)),
   summary:summary(text,c.summaryLength),...(relatesTo?{relatesTo}:{})};
 }
 promptStart(ctx:Context,title:string):void {
  if(!this.running||this.waiting||!this.allowed(ctx))return;
  const id=hash(ctx.sessionManager.getSessionId()+this.cycle+":prompt:"+randomUUID());
  const waiting={id,title,timer:undefined as ReturnType<typeof setTimeout>|undefined,sent:false};
  this.waiting=waiting;
  waiting.timer=setTimeout(()=>{
   if(this.waiting!==waiting)return;
   try{if(this.allowed(ctx)){waiting.sent=true;this.emit(this.event(ctx,"waiting",id,title||"Pi 正在等待你的选择或确认。"));}}catch{}
  },this.waitMs);waiting.timer.unref();
 }
 promptEnd(ctx:Context):void {
  const w=this.waiting;this.waiting=undefined;if(!w)return;
  if(w.timer)clearTimeout(w.timer);
  if(w.sent)try{if(this.allowed(ctx))this.emit(this.event(ctx,"waiting_resolved",hash(w.id+":resolved"),"",w.id));}catch{}
 }
 settle(ctx:Context,aborted=false):void {
  if(!this.running)return;
  this.promptEnd(ctx);this.running=false;
  if(!this.allowed(ctx))return;
  const c=this.config();if(aborted&&!c.notifyCancelled)return;
  const kind=aborted?"cancelled":this.last?.stopReason==="error"?"failed":"ready";
  const id=hash(ctx.sessionManager.getSessionId()+":"+(ctx.sessionManager.getLeafId?.()||this.cycle)+":"+kind);
  if(this.settled.has(id))return;this.settled.add(id);
  if(this.settled.size>256)this.settled.delete(this.settled.values().next().value!);
  const visible=(this.last?.content||[]).filter(b=>b.type==="text").map(b=>b.text||"").join("\n");
  const text=aborted?"本轮已由用户取消。":visible||(kind==="failed"?"Pi 本轮遇到错误，请到电脑查看。":"Pi 已回到可输入状态。");
  this.emit(this.event(ctx,kind,id,text));
 }
 close():void {if(this.waiting?.timer)clearTimeout(this.waiting.timer);this.waiting=undefined;this.running=false;}
}
