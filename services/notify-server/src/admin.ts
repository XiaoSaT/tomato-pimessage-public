import {Store} from "./db.ts";
import {loadServerConfig} from "./config.ts";
if(process.platform!=="win32")process.umask(0o077);
const [command,labelOrId]=process.argv.slice(2);
let store:Store|undefined;
try{
 store=new Store(loadServerConfig().dbPath);
 if(command==="publisher")console.log(JSON.stringify(store.createCredential("publisher",labelOrId||"Pi 电脑")));
 else if(command==="pair")console.log(JSON.stringify(store.createPair(labelOrId||"本地收件箱")));
 else if(command==="list")console.log(JSON.stringify(store.listCredentials()));
 else if(command==="revoke"&&labelOrId)console.log(JSON.stringify({revoked:store.revoke(labelOrId)}));
 else{console.error("Usage: admin publisher [label] | pair [label] | list | revoke <id>");process.exitCode=2;}
}catch{console.error("Administration failed (no credentials logged).");process.exitCode=1;}
finally{store?.close();}
