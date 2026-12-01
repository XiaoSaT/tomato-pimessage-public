import {DatabaseSync} from "node:sqlite";
import {createHash,randomBytes,randomUUID} from "node:crypto";
import {mkdirSync} from "node:fs";
import {dirname} from "node:path";
import type {NotifyEvent,StoredEvent,Page} from "../../../packages/protocol/src/index.ts";
export interface Credential {id:string;role:"publisher"|"subscriber";label:string;}
const digest=(x:string)=>createHash("sha256").update(x).digest("hex");
const canonical=(e:NotifyEvent)=>JSON.stringify(Object.fromEntries(Object.entries(e).sort(([a],[b])=>a.localeCompare(b))));
type Row=Record<string,any>;
export class Store {
 readonly db:DatabaseSync;
 constructor(file:string,private now=Date.now){
  if(file!==":memory:")mkdirSync(dirname(file),{recursive:true,mode:0o700});
  this.db=new DatabaseSync(file);
  this.db.exec(`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=2500;
   CREATE TABLE IF NOT EXISTS credentials(id TEXT PRIMARY KEY,role TEXT NOT NULL CHECK(role IN ('publisher','subscriber')),label TEXT NOT NULL,hash TEXT NOT NULL UNIQUE,createdAt INTEGER NOT NULL,revokedAt INTEGER);
   CREATE TABLE IF NOT EXISTS pairs(hash TEXT PRIMARY KEY,label TEXT NOT NULL,expiresAt INTEGER NOT NULL);
   CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,eventId TEXT NOT NULL UNIQUE,publisherId TEXT NOT NULL,payload TEXT NOT NULL,payloadHash TEXT NOT NULL,receivedAt INTEGER NOT NULL);
   CREATE TABLE IF NOT EXISTS acks(deviceId TEXT NOT NULL,seq INTEGER NOT NULL REFERENCES events(seq) ON DELETE CASCADE,state TEXT NOT NULL,updatedAt INTEGER NOT NULL,PRIMARY KEY(deviceId,seq));
   PRAGMA user_version=1;`);
 }
 createCredential(role:Credential["role"],label:string):Credential&{token:string} {
  const id=randomUUID(),token=randomBytes(32).toString("base64url");
  this.db.prepare("INSERT INTO credentials(id,role,label,hash,createdAt) VALUES(?,?,?,?,?)").run(id,role,label.slice(0,80),digest(token),this.now());
  return {id,role,label:label.slice(0,80),token};
 }
 authenticate(token:string):Credential|undefined {
  const row=this.db.prepare("SELECT id,role,label FROM credentials WHERE hash=? AND revokedAt IS NULL").get(digest(token)) as Row|undefined;
  return row as Credential|undefined;
 }
 active(id:string):boolean {return !!this.db.prepare("SELECT 1 FROM credentials WHERE id=? AND revokedAt IS NULL").get(id);}
 revoke(id:string):boolean {return Number(this.db.prepare("UPDATE credentials SET revokedAt=? WHERE id=? AND revokedAt IS NULL").run(this.now(),id).changes)>0;}
 listCredentials():Array<Credential&{revokedAt:number|null}> {return this.db.prepare("SELECT id,role,label,revokedAt FROM credentials ORDER BY createdAt").all() as any;}
 createPair(label:string):{code:string;expiresAt:number}{
  this.db.prepare("DELETE FROM pairs WHERE expiresAt<=?").run(this.now());
  const code=randomBytes(18).toString("base64url"),expiresAt=this.now()+600000;
  this.db.prepare("INSERT INTO pairs VALUES(?,?,?)").run(digest(code),label.slice(0,80),expiresAt);return{code,expiresAt};
 }
 pair(code:string):(Credential&{token:string})|undefined{
  this.db.exec("BEGIN IMMEDIATE");
  try{
   const row=this.db.prepare("SELECT label FROM pairs WHERE hash=? AND expiresAt>?").get(digest(code),this.now()) as Row|undefined;
   if(!row){this.db.exec("ROLLBACK");return undefined;}
   this.db.prepare("DELETE FROM pairs WHERE hash=?").run(digest(code));
   const value=this.createCredential("subscriber",row.label);this.db.exec("COMMIT");return value;
  }catch(e){this.db.exec("ROLLBACK");throw e;}
 }
 private event(row:Row):StoredEvent {return {...JSON.parse(row.payload),seq:Number(row.seq),receivedAt:Number(row.receivedAt)};}
 insert(e:NotifyEvent,publisherId:string):{event:StoredEvent;duplicate:boolean}|undefined {
  const payload=canonical(e),h=digest(payload);
  const prior=this.db.prepare("SELECT * FROM events WHERE eventId=?").get(e.eventId) as Row|undefined;
  if(prior){if(prior.publisherId!==publisherId||prior.payloadHash!==h)return undefined;return{event:this.event(prior),duplicate:true};}
  this.db.exec("BEGIN IMMEDIATE");
  try{
   const result=this.db.prepare("INSERT INTO events(eventId,publisherId,payload,payloadHash,receivedAt) VALUES(?,?,?,?,?)").run(e.eventId,publisherId,payload,h,this.now());
   const row=this.db.prepare("SELECT * FROM events WHERE seq=?").get(result.lastInsertRowid) as Row;
   this.cleanup();this.db.exec("COMMIT");return{event:this.event(row),duplicate:false};
  }catch(error){this.db.exec("ROLLBACK");throw error;}
 }
 cleanup():void {
  this.db.prepare("DELETE FROM events WHERE receivedAt < ? OR seq IN (SELECT seq FROM events ORDER BY seq DESC LIMIT -1 OFFSET 1000)").run(this.now()-604800000);
 }
 bounds():{latestSeq:number;oldestSeq:number} {
  const seq=this.db.prepare("SELECT seq FROM sqlite_sequence WHERE name='events'").get() as Row|undefined;
  const first=this.db.prepare("SELECT MIN(seq) AS seq FROM events").get() as Row;
  const latestSeq=Number(seq?.seq||0);return {latestSeq,oldestSeq:first.seq===null?latestSeq+1:Number(first.seq)};
 }
 history(after:number,limit=100):Page {
  this.cleanup();const b=this.bounds();const effectiveAfter=after>b.latestSeq?0:after;
  const rows=this.db.prepare("SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT ?").all(effectiveAfter,limit+1) as Row[];
  return{...b,events:rows.slice(0,limit).map(r=>this.event(r)),hasMore:rows.length>limit,truncated:after>b.latestSeq||(after>0&&after<b.oldestSeq-1)};
 }
 ack(deviceId:string,seq:number,state:"received"|"read"):boolean {
  if(!this.db.prepare("SELECT 1 FROM events WHERE seq=?").get(seq))return false;
  this.db.prepare(`INSERT INTO acks VALUES(?,?,?,?) ON CONFLICT(deviceId,seq) DO UPDATE SET state=CASE WHEN acks.state='read' THEN 'read' ELSE excluded.state END,updatedAt=excluded.updatedAt`).run(deviceId,seq,state,this.now());
  return true;
 }
 close():void{this.db.close();}
}
