import fs from "node:fs";
import path from "node:path";
import {parseEnv} from "node:util";

export type Environment = Readonly<Record<string,string | undefined>>;

export function readLocalFile(file:string):string | undefined {
 let info:fs.Stats;
 try { info=fs.lstatSync(file); }
 catch (error) {
  if ((error as NodeJS.ErrnoException).code==="ENOENT") return;
  throw error;
 }
 if (!info.isFile() || info.size>64*1024) throw Error("invalid_local_config_file");
 return fs.readFileSync(file,"utf8").replace(/^\uFEFF/,"");
}

export function readLocalJson(file:string):Record<string,unknown> | undefined {
 const source=readLocalFile(file);
 if (source===undefined) return;
 try {
  const parsed:unknown=JSON.parse(source);
  if (!parsed || typeof parsed!=="object" || Array.isArray(parsed)) throw Error();
  return parsed as Record<string,unknown>;
 } catch { throw Error("invalid_local_config_json"); }
}

export function readLocalEnv(dir:string):Environment {
 const source=readLocalFile(path.join(dir,".env"));
 if (source===undefined) return {};
 try { return parseEnv(source); }
 catch { throw Error("invalid_local_environment_file"); }
}

export function envBoolean(value:string | undefined):boolean | undefined {
 if (value===undefined) return;
 if (value==="true" || value==="1") return true;
 if (value==="false" || value==="0") return false;
 throw Error("invalid_boolean_override");
}

export function envInteger(value:string | undefined):number | undefined {
 if (value===undefined) return;
 if (!/^-?[0-9]+$/.test(value) || !Number.isSafeInteger(Number(value))) throw Error("invalid_integer_override");
 return Number(value);
}
