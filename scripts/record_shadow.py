#!/usr/bin/env python3
"""X11 prototype: selected window only, allowlisted game keys, pre-event frame buffer."""
import argparse, json, time, threading, subprocess, io, uuid
from pathlib import Path
from PIL import Image
from pynput import keyboard
import mss
p=argparse.ArgumentParser(); p.add_argument('--window',required=True,help='X11 window ID from xdotool selectwindow'); p.add_argument('--output',default='./sessions'); p.add_argument('--fps',type=int,default=30); a=p.parse_args()
if a.fps<1: p.error('fps must be positive')
wid=str(int(a.window,0)); root=Path(a.output)/uuid.uuid4().hex; root.mkdir(parents=True); (root/'frames').mkdir()
lock=threading.Lock(); stop=threading.Event(); latest=None; active={}; seq=0
allowed=set('hjklyubnt.rigxm?pv o1234567890')|{'enter','esc','up','down','left','right','space','tab','backspace'}
def command(*args): return subprocess.check_output(args,text=True,stderr=subprocess.DEVNULL).strip()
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
     img=Image.frombytes('RGB',raw.size,raw.rgb); buf=io.BytesIO(); img.save(buf,format='PNG')
     if focused():
      with lock: latest=(start,buf.getvalue())
    else:
     with lock: latest=None
   except Exception:
    with lock: latest=None
   stop.wait(max(0,1/a.fps-(time.monotonic_ns()-start)/1e9))
def name(k): return getattr(k,'char',None) or getattr(k,'name','')
def emit(record):
 with (root/'actions.jsonl').open('a') as f: f.write(json.dumps(record)+'\n')
def press(k):
 global seq
 t=time.monotonic_ns(); key=name(k)
 if k==keyboard.Key.f12: stop.set(); return False
 if key not in allowed or not focused(): return
 with lock:
  if key in active: active[key]['repeat_events']+=1; return
  if latest is None or latest[0]>t or t-latest[0]>250_000_000: return
  seq+=1; frame=f'frames/{seq:08d}.png'; (root/frame).write_bytes(latest[1]); active[key]=dict(action_id=seq,key=key,held_keys=list(active),frame=frame,frame_ns=latest[0],press_ns=t,repeat_events=0)
  emit(dict(event='press',**active[key]))
def release(k):
 t=time.monotonic_ns(); key=name(k)
 with lock:
  r=active.pop(key,None)
  if r: emit(dict(event='release',action_id=r['action_id'],release_ns=t,duration_ms=(t-r['press_ns'])/1e6,repeat_events=r['repeat_events'],focus_at_release=focused()))
print(f'RECORDING selected X11 window {wid}; F12 stops. Output: {root}',flush=True)
thread=threading.Thread(target=capture,daemon=True); thread.start()
try:
 with keyboard.Listener(on_press=press,on_release=release) as listener: listener.join()
except KeyboardInterrupt: pass
finally:
 stop.set(); thread.join(timeout=2)
 with lock:
  for r in active.values(): emit(dict(event='incomplete',action_id=r['action_id']))
 print('Recording stopped.')
