import {isIP} from "node:net";
import os from "node:os";
import path from "node:path";
import defaults from "../../../config/config.default.json" with {type:"json"};
import {envInteger,readLocalEnv,readLocalJson,type Environment} from "../../../packages/config/src/layers.ts";

const name="tomato-pimessage-server";
export function serverConfigDir(env:Environment=process.env,platform=process.platform,home=os.homedir()):string {
 return env.TOMATO_PIMESSAGE_SERVER_CONFIG_DIR || (platform==="win32"
  ? path.join(env.LOCALAPPDATA||path.join(home,"AppData","Local"),"TomatoPiMessageServer")
  : path.join(env.XDG_CONFIG_HOME||path.join(home,".config"),name));
}
function defaultDataDir(env:Environment):string {
 return process.platform==="win32"
  ? path.join(env.LOCALAPPDATA||path.join(os.homedir(),"AppData","Local"),"TomatoPiMessageServer","data")
  : path.join(env.XDG_STATE_HOME||path.join(os.homedir(),".local","state"),name);
}
function serverEnv(env:Environment):Record<string,unknown> {
 return Object.fromEntries(Object.entries({
  host:env.TOMATO_PIMESSAGE_SERVER_HOST??env.HOST,
  port:envInteger(env.TOMATO_PIMESSAGE_SERVER_PORT??env.PORT),
  dataDir:env.TOMATO_PIMESSAGE_DATA_DIR,
  dbPath:env.TOMATO_PIMESSAGE_DB,
 }).filter(([,value])=>value!==undefined));
}
function mergeServer(data:Record<string,unknown>,layer:Record<string,unknown>):Record<string,unknown> {
 const result={...data,...layer};
 if(Object.hasOwn(layer,"dataDir")&&!Object.hasOwn(layer,"dbPath"))delete result.dbPath;
 return result;
}

export function loadServerConfig(env:Environment=process.env,dir=serverConfigDir(env)):{host:string;port:number;dbPath:string} {
 let data:Record<string,unknown>=defaults.server;
 for(const layer of [readLocalJson(path.join(dir,"config.local.json")),serverEnv(readLocalEnv(dir)),serverEnv(env)])
  if(layer)data=mergeServer(data,layer);
 const {host,port,dbPath}=data;
 const dataDir=data.dataDir??defaultDataDir(env);
 if(typeof host!=="string"||(!isIP(host)&&!(/^[a-z0-9][a-z0-9.-]{0,252}$/i.test(host))))throw Error("invalid_server_host");
 if(typeof port!=="number"||!Number.isSafeInteger(port)||port<1||port>65535)throw Error("invalid_server_port");
 if(typeof dataDir!=="string"||!path.isAbsolute(dataDir))throw Error("invalid_server_data_directory");
 if(dbPath!==undefined&&(typeof dbPath!=="string"||!path.isAbsolute(dbPath)))throw Error("invalid_server_database_path");
 return {host,port,dbPath:dbPath??path.join(dataDir,defaults.server.databaseName)};
}
