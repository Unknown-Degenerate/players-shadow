#!/usr/bin/env python3
"""X11 prototype: selected window only, allowlisted game keys, pre-event frame buffer."""
import queue, hashlib, argparse, json, time, threading, subprocess, io, uuid
from pathlib import Path
from PIL import Image
from pynput import keyboard
import mss
p=argparse.ArgumentParser(); p.add_argument('--window',required=True,help='X11 window ID from xdotool selectwindow'); p.add_argument('--output',default=Path(__file__).resolve().parents[1]/'sessions'); p.add_argument('--fps',type=int,default=30); a=p.parse_args()
if not 1<=a.fps<=120: p.error('fps must be 1..120')
wid=str(int(a.window,0)); root=Path(a.output).resolve()/(time.strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex)
root.mkdir(parents=True)
(root/'.recording').touch(); (root/'frames').mkdir()
(root/'recording.json').write_text(json.dumps(dict(schema='shadow/recording/2',fps=a.fps,window=wid,clock='monotonic_ns')))
(root/'actions.jsonl').touch()
pending=queue.Queue(maxsize=4)
dropped=0
failures=[]
def writer():
 while True:
  item=pending.get()
  if item is None: return
  frame,img,age=item
  try:
   buf=io.BytesIO(); img.save(buf,format='PNG',compress_level=1)
   data=buf.getvalue()
   (root/frame).write_bytes(data)
   with (root/'frames.jsonl').open('a') as f:
    f.write(json.dumps(dict(frame=frame,frame_sha256=hashlib.sha256(data).hexdigest(),age_ms=age,size=img.size))+'\n')
  except OSError as exc:
   failures.append(str(exc)); print('Frame write failed:',exc,flush=True)
lock=threading.Lock(); stop=threading.Event(); latest=None; active={}; seq=0
allowed=set('abcdefghijklmnopqrstuvwxyz.?+ 1234567890')|{'enter','esc','up','down','left','right','space','tab','backspace'}
def command(*args): return subprocess.check_output(args,timeout=1,text=True,stderr=subprocess.DEVNULL).strip()
def focused():
 try: return command('xdotool','getactivewindow')==wid
 except subprocess.SubprocessError: return False
def capture():
 global latest
 with mss.mss() as screen:
  while not stop.is_set():
   start=time.monotonic_ns()
   try:
    if focused():
     g=dict(x.split('=',1) for x in command('xdotool','getwindowgeometry','--shell',wid).splitlines() if '=' in x)
     raw=screen.grab(dict(left=int(g['X']),top=int(g['Y']),width=int(g['WIDTH']),height=int(g['HEIGHT'])))
     stamp=time.monotonic_ns(); img=Image.frombytes('RGB',raw.size,raw.rgb)
     if focused():
      with lock: latest=(stamp,img)
    else:
     with lock: latest=None
   except Exception as exc:
    if not getattr(capture,'warned',False): print('Capture failed:',exc,flush=True); capture.warned=True
    with lock: latest=None
   stop.wait(max(0,1/a.fps-(time.monotonic_ns()-start)/1e9))
def name(k): return getattr(k,'char',None) or getattr(k,'name','')
def emit(record):
 with (root/'actions.jsonl').open('a') as f: f.write(json.dumps(record)+'\n')
def press(k):
 global seq,dropped
 t=time.monotonic_ns(); key=name(k)
 with lock: sample=latest
 if k==keyboard.Key.f12: stop.set(); return False
 if key not in allowed or not focused(): return
 with lock:
  if key in active: active[key]['repeat_events']+=1; return
  if sample is None or not 0<=t-sample[0]<=250_000_000 or pending.full():
   dropped+=1; return
  seq+=1; frame=f'frames/{seq:08d}.png'
  pending.put_nowait((frame,sample[1],(t-sample[0])/1e6))
  active[key]=dict(action_id=seq,key=key,held_keys=list(active),frame=frame,frame_ns=sample[0],press_ns=t,repeat_events=0)
  emit(dict(event='press',**active[key]))
def release(k):
 t=time.monotonic_ns(); key=name(k)
 with lock:
  r=active.pop(key,None)
  if r: emit(dict(event='release',action_id=r['action_id'],release_ns=t,duration_ms=(t-r['press_ns'])/1e6,repeat_events=r['repeat_events'],focus_at_release=focused()))
print(f'RECORDING selected X11 window {wid}; F12 stops. Output: {root}',flush=True)
worker=threading.Thread(target=writer); worker.start()
thread=threading.Thread(target=capture,daemon=True); thread.start()
try:
 with keyboard.Listener(on_press=press,on_release=release) as listener: listener.join()
except KeyboardInterrupt: pass
finally:
 stop.set(); thread.join(timeout=2)
 with lock:
  for r in active.values(): emit(dict(event='incomplete',action_id=r['action_id']))
 pending.put(None); worker.join()
 (root/'.recording').unlink()
 if failures: raise SystemExit(f'{len(failures)} frames failed to save')
 print(f'Dropped {dropped} presses without fresh frames or buffer space.')
 print(f'Recording stopped. {seq} presses. Label with python -m shadow.annotate_frames --sessions "{root.parent}" ')
