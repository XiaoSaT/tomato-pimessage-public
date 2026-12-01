import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {execFileSync} from "node:child_process";
import defaults from "../../../config/config.default.json" with {type:"json"};
import {envBoolean,envInteger,readLocalEnv,readLocalJson,type Environment} from "../../config/src/layers.ts";
export interface Config { enabled:boolean; url:string; token:string; computer:string; summaryLength:number; includeLabels?:boolean; windowsJump?:boolean; notifyCancelled:boolean; mutedProjects:string[]; }
export function configDir(env:Environment=process.env):string {
 return env.TOMATO_PIMESSAGE_CONFIG_DIR || path.join(env.PI_CODING_AGENT_DIR || path.join(os.homedir(),".pi","agent"),"tomato-pimessage");
}
export function privateConfigPath(dir:string):string {
 const current=path.join(dir,"config.local.json"),legacy=path.join(dir,"config.json");
 return fs.existsSync(current) || !fs.existsSync(legacy) ? current : legacy;
}
export function secureDir(dir:string):void {
 fs.mkdirSync(dir,{recursive:true,mode:0o700});
 if(fs.lstatSync(dir).isSymbolicLink()) throw Error("unsafe_config_directory");
 if(process.platform==="win32"){
  const account=process.env.USERDOMAIN ? process.env.USERDOMAIN+"\\"+process.env.USERNAME : os.userInfo().username;
  execFileSync("icacls.exe",[dir,"/inheritance:r","/grant:r",account+":(OI)(CI)F"],{windowsHide:true,stdio:"ignore",timeout:5000});
 } else fs.chmodSync(dir,0o700);
}
export function atomicJson(file:string,value:unknown):void {
 const temp=file+"."+process.pid+"."+Math.random().toString(16).slice(2)+".tmp";
 try { fs.writeFileSync(temp,JSON.stringify(value),{flag:"wx",mode:0o600}); fs.renameSync(temp,file); }
 finally { try{fs.unlinkSync(temp);}catch{} }
}
function endpoint(value:unknown):string {
 if(value==="")return "";
 if(typeof value!=="string")throw Error("invalid_https_url");
 const trimmed=value.trim();
 if(!/^https:\/\//i.test(trimmed) || /[\s?#\\]/.test(trimmed))throw Error("invalid_https_url");
 let u:URL;
 try { u=new URL(trimmed); } catch { throw Error("invalid_https_url"); }
 if(u.protocol!=="https:" || u.username || u.password || !["/","/pi-notify","/pi-notify/"].includes(u.pathname))throw Error("invalid_https_url");
 return u.origin+"/pi-notify/";
}
function sameEndpoint(a:unknown,b:unknown):boolean {
 try { return endpoint(a)===endpoint(b); } catch { return false; }
}
function mergePublisher(data:Record<string,unknown>,layer:Record<string,unknown>):Record<string,unknown> {
 const result={...data,...layer};
 // A token must not be inherited across a destination change.
 if(Object.hasOwn(layer,"url") && !sameEndpoint(data.url,layer.url) && !Object.hasOwn(layer,"token"))result.token="";
 return result;
}
function publisherEnv(env:Environment):Record<string,unknown> {
 const prefix="TOMATO_PIMESSAGE_PUBLISHER_";
 const entries=[
  ["enabled",envBoolean(env[prefix+"ENABLED"])],["url",env[prefix+"URL"]],["token",env[prefix+"TOKEN"]],
  ["computer",env[prefix+"COMPUTER"]],["summaryLength",envInteger(env[prefix+"SUMMARY_LENGTH"])],
  ["includeLabels",envBoolean(env[prefix+"INCLUDE_LABELS"])],["windowsJump",envBoolean(env[prefix+"WINDOWS_JUMP"])],
  ["notifyCancelled",envBoolean(env[prefix+"NOTIFY_CANCELLED"])],
 ];
 return Object.fromEntries(entries.filter(([,value])=>value!==undefined));
}
export function loadConfig(dir=configDir(),env:Environment=process.env):Config {
 let data:Record<string,unknown>=defaults.publisher;
 for(const layer of [readLocalJson(path.join(dir,"config.json")),readLocalJson(path.join(dir,"config.local.json")),
  publisherEnv(readLocalEnv(dir)),publisherEnv(env)])if(layer)data=mergePublisher(data,layer);
 const enabled=data.enabled===true,url=endpoint(data.url),token=data.token;
 if(typeof token!=="string" || (token!=="" && !/^[a-zA-Z0-9_-]{32,128}$/.test(token)) || (enabled&&(!url||!token)))
  throw Error("invalid_publisher_settings");
 return {
  enabled,url,token,
  computer:typeof data.computer==="string"?data.computer:"Pi",
  summaryLength:typeof data.summaryLength==="number"&&Number.isInteger(data.summaryLength)?Math.min(500,Math.max(0,data.summaryLength)):0,
  includeLabels:data.includeLabels===true,
  windowsJump:data.windowsJump===true,
  notifyCancelled:data.notifyCancelled===true,
  mutedProjects:Array.isArray(data.mutedProjects)?data.mutedProjects.filter((x:unknown)=>typeof x==="string"):[]
 };
}
export function muteProject(dir:string,projectId:string):boolean {
 const file=privateConfigPath(dir),data=readLocalJson(file)??{};
 const ids=new Set(loadConfig(dir).mutedProjects);
 const muted=!ids.has(projectId); if(muted)ids.add(projectId);else ids.delete(projectId);
 data.mutedProjects=[...ids];atomicJson(file,data);return muted;
}
