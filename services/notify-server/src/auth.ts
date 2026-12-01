import type {FastifyRequest,FastifyReply} from "fastify";
import type {Store,Credential} from "./db.ts";
export function authentication(store:Store){
 const identities=new WeakMap<FastifyRequest,Credential>();
 const role=(wanted:Credential["role"])=>async(req:FastifyRequest,reply:FastifyReply)=>{
  const header=req.headers.authorization||"";const match=/^Bearer ([A-Za-z0-9_-]{32,128})$/.exec(header);
  const identity=match?store.authenticate(match[1]!):undefined;
  if(!identity)return reply.code(401).send({error:"unauthorized"});
  if(identity.role!==wanted)return reply.code(403).send({error:"forbidden"});
  identities.set(req,identity);
 };
 return{role,get:(req:FastifyRequest)=>identities.get(req)!};
}
