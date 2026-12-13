"""Local browser labeler. Same labels.jsonl and lock as the Tk labeler; stdlib server."""
import argparse,fcntl,io,json,os,webbrowser
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from PIL import Image
from .frames import queue,IDENTITY
from .ingest import safe
from .view import game_view
from .labeler import BASE,SCREENS,INTENTS,merge

class Store:
    def __init__(s,sessions,out,reviewer):
        s.root,s.out,s.reviewer=Path(sessions),Path(out),reviewer
        s.lock=s.out.with_suffix(s.out.suffix+'.lock').open('a')
        fcntl.flock(s.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        s.rows=list(queue(s.root)); s.records={}; s.history=[]
        if s.out.exists():
            for line in s.out.read_text().splitlines():
                r=json.loads(line); s.records[r['sample_id'],r['reviewer']]=r
        for r in s.rows:
            old=s.records.get((r['sample_id'],reviewer))
            if old and any(old[k]!=r[k] for k in IDENTITY):
                raise ValueError('Frame changed: '+r['sample_id'])
    def view(s,r):
        return dict(key=r['raw_key'],session=r['session_id'],n=r['action_id'],move=r['canonical_action'],
                    labels=s.records.get((r['sample_id'],s.reviewer),{}).get('labels',{}))
    def save(s):
        tmp=s.out.with_name(s.out.name+'.tmp')
        tmp.write_text(''.join(json.dumps(r)+'\n' for r in s.records.values()))
        os.replace(tmp,s.out)
    def apply(s,ids,task,value):
        undo={}; new={}
        for i in ids:
            r=s.rows[i]; key=r['sample_id'],s.reviewer
            lab=s.records.get(key,{}).get('labels',{})
            if task=='screen': out=merge(lab,'screen',value,r['sample_id'])
            elif lab.get('screen_type')!='GAMEPLAY': continue
            elif task=='intent': out=merge(lab,'intent',value,r['sample_id'])
            elif task=='move' and r['canonical_action'] and r['eligible_action']:
                out=dict(lab,canonical_action=r['canonical_action'])
            else: continue
            undo[key]=s.records.get(key)
            new[key]=dict({k:r[k] for k in IDENTITY},reviewer=s.reviewer,labels=out)
        if new:
            s.records.update(new); s.history.append(undo); s.save()
        return len(new)
    def undo(s):
        if not s.history: return 0
        last=s.history.pop()
        for k,v in last.items():
            if v is None: s.records.pop(k,None)
            else: s.records[k]=v
        s.save(); return len(last)

def handler(store,port):
    page=(Path(__file__).parent/'webui.html').read_bytes()
    class H(BaseHTTPRequestHandler):
        def log_message(*a): pass
        def send(s,body,kind='application/json',code=200):
            if not isinstance(body,bytes): body=json.dumps(body).encode()
            s.send_response(code); s.send_header('Content-Type',kind)
            s.send_header('Content-Length',str(len(body))); s.end_headers(); s.wfile.write(body)
        def local(s):
            return s.headers.get('Host') in (f'127.0.0.1:{port}',f'localhost:{port}')
        def do_GET(s):
            if not s.local(): return s.send({},code=403)
            if s.path=='/': return s.send(page,'text/html; charset=utf-8')
            if s.path=='/data':
                return s.send(dict(screens=SCREENS,intents=INTENTS,rows=[store.view(r) for r in store.rows]))
            try:
                kind,i=s.path.strip('/').split('/'); r=store.rows[int(i)]
                path=safe(store.root,r['session_id']+'/'+r['frame'])
                with Image.open(path) as im:
                    im=game_view(im); im.thumbnail((160,100) if kind=='thumb' else (1600,1000))
                    b=io.BytesIO(); im.save(b,'JPEG',quality=85)
                s.send(b.getvalue(),'image/jpeg')
            except (ValueError,IndexError,OSError): s.send({},code=404)
        def do_POST(s):
            # JSON content type forces a preflight, so other websites cannot post labels.
            if not s.local() or s.headers.get('Content-Type')!='application/json':
                return s.send({},code=403)
            try:
                q=json.loads(s.rfile.read(int(s.headers['Content-Length'])))
                n=store.undo() if s.path=='/undo' else store.apply(q['ids'],q['task'],q['value'])
                s.send(dict(changed=n,rows=[store.view(r) for r in store.rows]))
            except (ValueError,KeyError,IndexError,TypeError) as e: s.send(dict(error=str(e)),code=400)
    return H

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--sessions',default=BASE/'sessions'); p.add_argument('--out',default=BASE/'labels.jsonl')
    p.add_argument('--reviewer',default='player'); p.add_argument('--port',type=int,default=8765)
    a=p.parse_args()
    store=Store(a.sessions,a.out,a.reviewer)
    # Single-threaded server: label writes cannot race each other.
    server=HTTPServer(('127.0.0.1',a.port),handler(store,a.port))
    url=f'http://127.0.0.1:{a.port}/'
    print(f'{len(store.rows)} frames. Labeler at {url} (Ctrl+C to stop)',flush=True)
    webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass

if __name__=='__main__': main()
