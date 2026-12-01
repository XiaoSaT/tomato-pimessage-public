"""Hidden, logged background jobs; do not put credentials in arguments."""
import argparse,json,os,pathlib,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument("name");p.add_argument("command",nargs=argparse.REMAINDER);a=p.parse_args()
 name=a.name
 if not name.replace("-","").replace("_","").isalnum(): raise ValueError("Invalid job name")
 d=ROOT/".logs";d.mkdir(exist_ok=True)
 if not a.command: raise ValueError("Missing command")
 lock=d/(name+".start.lock")
 fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 try:
  meta=d/(name+".json");result=d/(name+".result.json")
  if meta.exists():
   previous=json.loads(meta.read_text())
   done=json.loads(result.read_text()) if result.exists() else {}
   if done.get("finishedAt",0)<previous.get("startedAt",0):
    raise RuntimeError("An unfinished job is recorded; inspect its PID/log instead of launching a duplicate")
  result.unlink(missing_ok=True)
  runner=[sys.executable,"-B",str(pathlib.Path(__file__).resolve()),"--worker",name,*a.command]
  with (d/(name+".log")).open("wb") as log:
   proc=subprocess.Popen(runner,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=(subprocess.CREATE_NO_WINDOW|subprocess.DETACHED_PROCESS) if os.name=="nt" else 0,start_new_session=os.name!="nt")
  meta.write_text(json.dumps({"pid":proc.pid,"startedAt":time.time(),"status":"running"}))
  print(json.dumps({"job":name,"pid":proc.pid,"log":str(d/(name+".log"))}))
 finally:
  os.close(fd);lock.unlink(missing_ok=True)
if __name__=="__main__":
 if len(sys.argv)>2 and sys.argv[1]=="--worker":
  name=sys.argv[2];d=ROOT/".logs";start=time.time()
  try: code=subprocess.call(sys.argv[3:],cwd=ROOT,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
  except Exception as e: print(type(e).__name__);code=127
  (d/(name+".result.json")).write_text(json.dumps({"status":"completed" if code==0 else "failed","exitCode":code,"finishedAt":time.time(),"elapsedSeconds":time.time()-start}))
  sys.exit(code)
 else: main()
