import {mkdtempSync,readdirSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {spawnSync} from "node:child_process";
const e2e=process.argv[2]==="e2e";
function walk(p){return readdirSync(p,{withFileTypes:true}).flatMap(x=>x.isDirectory()?walk(join(p,x.name)):[join(p,x.name)]);}
const tests=walk("dist").filter(p=>p.endsWith(".test.js") && p.includes("e2e")===e2e);
if(!tests.length) throw Error("No tests discovered");
const env={...process.env};
const tmp=e2e?mkdtempSync(join(tmpdir(),"tomato-pimessage-test-")):undefined;
try {
 if(tmp){
  const python=spawnSync(env.PYTHON||"python",["-B","scripts/test-tls.py",tmp],{stdio:"inherit",windowsHide:true});
  if(python.status!==0)throw Error("Could not generate test TLS material. Install the Python test requirements.");
  env.TOMATO_PIMESSAGE_TEST_TLS_DIR=tmp;
 }
 const r=spawnSync(process.execPath,["--test",...tests],{env,stdio:"inherit",windowsHide:true});
 process.exitCode=r.status??1;
} finally {
 if(tmp)rmSync(tmp,{recursive:true,force:true});
}
