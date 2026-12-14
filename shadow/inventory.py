"""Inventory handling by visual imitation: screenshot -> the key the player pressed."""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image
from .frames import queue
from .ingest import safe,records
from .view import game_view
from .progress import track

NONE='NOT_INVENTORY'
NAVIGATE=('up','down','left','right','h','j','k','l','tab','i','esc')
USE=('u','enter')+tuple('0123456789')
# Drop ('d') is learned but never sent.
CLASSES=(NONE,)+NAVIGATE+USE+('d',)
XKEYS=dict(up='Up',down='Down',left='Left',right='Right',tab='Tab',esc='Escape',enter='Return')

def features(image):
    v=np.asarray(game_view(image).convert('L').resize((160,90),Image.Resampling.BOX),np.float32).ravel()
    v=np.sqrt(v); return v/max(float(np.linalg.norm(v)),1.0)

def dataset(sessions,annotations,reviewer='player',negatives=600):
    lab={o['sample_id']:o['labels'] for _,o,e in records(Path(annotations)) if not e and o['reviewer']==reviewer}
    inv,other=[],[]
    for r in queue(sessions):
        screen=lab.get(r['sample_id'],{}).get('screen_type')
        key=(r['raw_key'] or '').lower()
        if screen=='INVENTORY' and key in CLASSES: inv.append((r,key))
        elif screen not in (None,'INVENTORY','UNKNOWN'): other.append((r,NONE))
    other=other[::max(1,len(other)//negatives)]
    out=[]
    for r,y in track(inv+other,'Preparing inventory frames'):
        with Image.open(safe(Path(sessions),r['session_id']+'/'+r['frame'])) as im:
            out.append((features(im),CLASSES.index(y),r['session_id']))
    if not inv: raise ValueError('no labelled inventory frames with a usable key')
    return np.stack([o[0] for o in out]),np.array([o[1] for o in out]),np.array([o[2] for o in out])

def predict(model,v,threshold=.6,max_distance=.35):
    x,y=model
    d=np.linalg.norm(x-v,axis=1); ids=np.argsort(d,kind='stable')[:3]
    votes=np.bincount(y[ids],weights=1/(d[ids]+1e-5)**2,minlength=len(CLASSES))
    top=int(votes.argmax()); share=float(votes[top]/votes.sum())
    inventory=bool(np.mean(y[ids]!=0)>.5 and d[ids[0]]<=max_distance)
    return dict(inventory=inventory,key=CLASSES[top] if inventory and top and share>=threshold else None,
                share=round(share,3),distance=round(float(d[ids[0]]),3))

def evaluate(x,y,s):
    """Leave one session out; scores inventory frames only."""
    hit=total=found=major=0
    for name in np.unique(s):
        test=(s==name)&(y!=0); train=s!=name
        if not test.any() or not (y[train]!=0).any(): continue
        common=np.bincount(y[train][y[train]!=0]).argmax()
        for v,truth in zip(x[test],y[test]):
            p=predict((x[train],y[train]),v)
            total+=1; found+=p['inventory']; hit+=p['key']==CLASSES[truth]; major+=common==truth
    if not total: return dict(tested=0)
    return dict(tested=total,screen_recall=round(found/total,3),key_accuracy=round(hit/total,3),
                majority_baseline=round(float(major)/total,3))

def load(path):
    with np.load(path,allow_pickle=False) as m: return m['x'],m['y']

def decide(result,allow_use):
    key=result['key']
    if key in NAVIGATE or (allow_use and key in USE): return XKEYS.get(key,key)
    return None

def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['train','predict'])
    p.add_argument('--sessions',default='sessions'); p.add_argument('--annotations',default='labels.jsonl')
    p.add_argument('--model',default='models/inventory.npz'); p.add_argument('--frame')
    a=p.parse_args()
    if a.command=='predict':
        with Image.open(a.frame) as im: print(json.dumps(predict(load(a.model),features(im))))
        return
    x,y,s=dataset(a.sessions,a.annotations)
    Path(a.model).parent.mkdir(exist_ok=True)
    np.savez_compressed(a.model,x=x,y=y)
    print(json.dumps(dict(inventory_frames=int((y!=0).sum()),other_frames=int((y==0).sum()),evaluation=evaluate(x,y,s))))

if __name__=='__main__': main()
