import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {loadServerConfig} from "../src/config.ts";

test("standalone server uses loopback defaults and takes overrides outside the checkout",()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),"pimessage-server-settings-"));
 try{
  const env={TOMATO_PIMESSAGE_SERVER_CONFIG_DIR:dir,LOCALAPPDATA:dir,XDG_STATE_HOME:dir};
  const initial=loadServerConfig(env);
  assert.deepEqual([initial.host,initial.port],["127.0.0.1",3000]);
  assert.equal(path.basename(initial.dbPath),"notify.db");
  assert.ok(initial.dbPath.startsWith(dir+path.sep));
  fs.writeFileSync(path.join(dir,"config.local.json"),JSON.stringify({host:"localhost",port:4000,dbPath:path.join(dir,"local.db")}));
  fs.writeFileSync(path.join(dir,".env"),"TOMATO_PIMESSAGE_SERVER_PORT=4010\n");
  const merged=loadServerConfig(env);
  assert.deepEqual(merged,{host:"localhost",port:4010,dbPath:path.join(dir,"local.db")});
  const runtime=loadServerConfig({...env,HOST:"127.0.0.1",PORT:"4020",TOMATO_PIMESSAGE_DATA_DIR:path.join(dir,"chosen")});
  assert.deepEqual(runtime,{host:"127.0.0.1",port:4020,dbPath:path.join(dir,"chosen","notify.db")});
  assert.throws(()=>loadServerConfig({...env,TOMATO_PIMESSAGE_DB:"relative.db"}),/invalid_server_database_path/);
  assert.throws(()=>loadServerConfig({...env,TOMATO_PIMESSAGE_SERVER_PORT:"99999"}),/invalid_server_port/);
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
