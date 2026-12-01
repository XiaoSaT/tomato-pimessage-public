import test from "node:test";
import assert from "node:assert/strict";
import {Lifecycle,projectId,type Context} from "../src/lifecycle.ts";
import {summary} from "../src/summary.ts";
import type {NotifyEvent} from "../../protocol/src/index.ts";
import type {Config} from "../src/config.ts";
const cfg:Config={enabled:true,url:"https://example.invalid/pi-notify/",token:"x".repeat(43),computer:"电脑",summaryLength:200,notifyCancelled:false,mutedProjects:[]};
function setup(wait=5) {
 const events:NotifyEvent[]=[];let leaf="final-1";
 const ctx:Context={cwd:"synthetic-project",hasUI:false,sessionManager:{getSessionId:()=>"synthetic",getSessionName:()=>"演示",getLeafId:()=>leaf}};
 const c={...cfg,mutedProjects:[] as string[]};const l=new Lifecycle(e=>events.push(e),()=>c,Date.now,wait);
 return {events,ctx,l,c,leaf:(x:string)=>leaf=x};
}
test("one settled notification after retries and queued continuation; only final visible text",()=>{
 const {events,ctx,l}=setup();l.begin(ctx);l.message({role:"assistant",stopReason:"error",content:[{type:"text",text:"temporary error"}]});
 l.begin(ctx);l.message({role:"assistant",content:[{type:"thinking",text:"SECRET"},{type:"text",text:"最后回答"}]});
 assert.equal(events.length,0);l.settle(ctx);l.settle(ctx);
 assert.equal(events.length,1);assert.equal(events[0]!.kind,"ready");assert.equal(events[0]!.summary,"最后回答");
});
test("no replay of previous messages or startup idle; stable leaf dedup; independent next round",()=>{
 const {events,ctx,l,leaf}=setup();l.settle(ctx);l.message({role:"assistant",content:[{type:"text",text:"old"}]});l.begin(ctx);l.settle(ctx);
 l.begin(ctx);l.settle(ctx);assert.equal(events.length,1);assert.ok(!events[0]!.summary.includes("old"));leaf("final-2");l.begin(ctx);l.settle(ctx);assert.equal(events.length,2);
});
test("cancel is silent by default; final error differs from ready",()=>{
 const {events,ctx,l}=setup();l.begin(ctx);l.settle(ctx,true);assert.equal(events.length,0);
 l.begin(ctx);l.message({role:"assistant",stopReason:"error"});l.settle(ctx);assert.equal(events[0]!.kind,"failed");
});
test("short prompt does not notify; long prompt resolves without another ring",async()=>{
 const {events,ctx,l}=setup();l.begin(ctx);l.promptStart(ctx,"choose");l.promptEnd(ctx);await new Promise(r=>setTimeout(r,15));assert.equal(events.length,0);
 l.promptStart(ctx,"confirm");l.promptStart(ctx,"nested");await new Promise(r=>setTimeout(r,15));
 assert.equal(events.length,1);l.promptEnd(ctx);assert.equal(events[1]!.kind,"waiting_resolved");assert.equal(events[1]!.relatesTo,events[0]!.eventId);l.close();
});
test("muted project and session disable stop upload",()=>{
 const {events,ctx,l,c}=setup();c.mutedProjects=[projectId(ctx.cwd)];l.begin(ctx);l.settle(ctx);assert.equal(events.length,0);
 c.mutedProjects=[];l.enabled=false;l.begin(ctx);l.settle(ctx);assert.equal(events.length,0);
});
test("privacy: no thinking, code blocks, URL secrets, common credentials, paths, ANSI; Unicode limits",()=>{
 const fakeKey="sk-"+"12345678901234567890",fakePath="D:"+"/secret.txt",fakeHome="/home"+"/synthetic-user/private";
 const text="正常\x1b[31m 密码: abc token=abc Bearer abcdefgh "+fakeKey+" "+fakePath+" "+fakeHome+" https://a.invalid/?token=secret ```js\nsecretCode\n```";
 const value=summary(text,500);for(const secret of ["secretCode","private","secret.txt","abcdefgh","12345678901234567890","token=secret","\x1b"])assert.ok(!value.includes(secret),secret);
 assert.equal(Array.from(summary("😀".repeat(600),200)).length,200);
 assert.equal(summary("anything",0),"");
});
