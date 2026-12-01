import json,os,pathlib,subprocess,sys,time,unittest,uuid
ROOT=pathlib.Path(__file__).resolve().parents[2]
class BackgroundTests(unittest.TestCase):
 def test_no_duplicate_and_no_stale_result_on_relaunch(self):
  name="background-smoke-"+uuid.uuid4().hex
  def launch(code):
   return subprocess.run([sys.executable,"-B",str(ROOT/"scripts/background.py"),name,sys.executable,"-B","-c",code],capture_output=True,text=True,creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
  self.assertEqual(launch("import time;time.sleep(1);print('synthetic')").returncode,0)
  self.assertNotEqual(launch("print('duplicate must not launch')").returncode,0)
  result=ROOT/".logs"/(name+".result.json")
  end=time.monotonic()+10
  while not result.exists() and time.monotonic()<end:time.sleep(.05)
  self.assertEqual(json.loads(result.read_text())["exitCode"],0)
  self.assertEqual(launch("import time;time.sleep(1);print('second synthetic')").returncode,0)
  self.assertFalse(result.exists())
  while not result.exists() and time.monotonic()<end:time.sleep(.05)
  self.assertEqual(json.loads(result.read_text())["exitCode"],0)
if __name__=="__main__":unittest.main()
