import path from "node:path";
import {configDir,secureDir,loadConfig,muteProject} from "./config.ts";
import {Lifecycle,projectId,hash,type Context,type Assistant} from "./lifecycle.ts";
import {Outbox} from "./transport.ts";
import {WindowsPresence} from "./windows-presence.ts";
import {randomUUID} from "node:crypto";
// Structural public API subset: Pi supplies the host, no bundled second Pi runtime.
interface PiApi {
 on(event:string,handler:(event:any,ctx:Context)=>unknown):unknown;
 registerCommand(name:string,command:{description:string;handler:(args:string,ctx:Context)=>Promise<void>}):unknown;
}
export default function(pi:PiApi):void {
 let life:Lifecycle|undefined;let outbox:Outbox|undefined;const dir=configDir();let configError="";
 const presence=new WindowsPresence(dir,()=>loadConfig(dir));
 const inform=(ctx:Context,text:string)=>{if(ctx.hasUI)ctx.ui?.notify(text,"info");};
 const guarded=(ctx:Context,fn:()=>void)=>{try{fn();}catch{configError="配置不可用；请检查用户目录中的 Tomato PiMessage 配置（未发送）。";}};
 pi.on("session_start",(_event,ctx)=>{
  try{secureDir(dir);const get=()=>loadConfig(dir);get();outbox=new Outbox(path.join(dir,"outbox"),get);
   life=new Lifecycle(e=>outbox?.enqueue(e),get);outbox.start();presence.start(ctx);configError="";
  }catch{configError="Tomato PiMessage 尚未配置或配置无效，未发送任何内容。使用 /pimessage status 查看。";inform(ctx,configError);}
 });
 pi.on("before_agent_start",(_e,ctx)=>guarded(ctx,()=>life?.begin(ctx)));
 pi.on("message_end",(e,ctx)=>guarded(ctx,()=>life?.message(e.message as Assistant)));
 pi.on("agent_settled",(e,ctx)=>guarded(ctx,()=>life?.settle(ctx,e.aborted)));
 pi.on("ui_prompt_start",(e,ctx)=>guarded(ctx,()=>life?.promptStart(ctx,typeof e.title==="string"?e.title:"")));
 pi.on("ui_prompt_end",(_e,ctx)=>guarded(ctx,()=>life?.promptEnd(ctx)));
 pi.on("session_info_changed",(_e,ctx)=>presence.refresh(ctx));
 pi.on("session_shutdown",async()=>{presence.stop();life?.close();life=undefined;await outbox?.stop();outbox=undefined;});
 pi.registerCommand("pimessage",{description:"消息提醒：status | test | on | off | mute-project",handler:async(args,ctx)=>{
  const command=args.trim()||"status";
  try{
   if(command==="status"){const c=loadConfig(dir);inform(ctx,JSON.stringify({configured:Boolean(c.url&&c.token),enabled:c.enabled,summaryLength:c.summaryLength,includeLabels:c.includeLabels,windowsJump:c.windowsJump,sessionEnabled:life?.enabled??false,projectMuted:c.mutedProjects.includes(projectId(ctx.cwd)),pending:outbox?.pending()??0,transport:outbox?.status,error:configError||undefined},null,2));return;}
   if(!life||!outbox)throw Error();
   if(command==="on"){life.enabled=true;inform(ctx,"本会话消息提醒已开启。");}
   else if(command==="off"){life.enabled=false;outbox.purge(e=>e.sessionId===hash(ctx.sessionManager.getSessionId()));inform(ctx,"本会话消息提醒已关闭，未发送队列已撤销。");}
   else if(command==="mute-project"){const muted=muteProject(dir,projectId(ctx.cwd));if(muted)outbox.purge(e=>e.projectId===projectId(ctx.cwd));inform(ctx,muted?"本项目已禁止上传提醒。":"本项目提醒已恢复。");}
   else if(command==="test"){const c=loadConfig(dir);if(!c.enabled||!life.enabled||c.mutedProjects.includes(projectId(ctx.cwd))) {inform(ctx,"当前会话不允许发送；测试未发送。");return;}
    const event={version:1 as const,eventId:randomUUID(),kind:"ready" as const,project:"合成测试",projectId:hash("pi-notify-test"),session:"通知链路测试",sessionId:hash("synthetic-"+randomUUID()),computer:"测试电脑",occurredAt:Date.now(),elapsedMs:0,summary:"这是一条合成提醒，不包含真实对话。"};
    outbox.enqueue(event);inform(ctx,"合成提醒已入队；请在收件箱确认接收。");
   }else inform(ctx,"用法：/pimessage status | test | on | off | mute-project");
  }catch{inform(ctx,configError||"配置不可用；请按安装指南设置，勿把令牌粘贴到对话中。");}
 }});
}
