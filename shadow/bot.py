"""CPU-only, distance-weighted visual imitation from reviewed PNGs."""
import json
import sys
from collections import Counter
from pathlib import Path
import numpy as np
from PIL import Image
from .frames import ACTIONS, STOP, labels
from .ingest import safe, digest

CLASSES = ACTIONS + (STOP,)
VERSION = 'shadow-visual-knn-1'
from .view import game_view
from .progress import track


def features(image):
    full = game_view(image).resize((128,72), Image.Resampling.BOX)
    small = full.resize((32,18), Image.Resampling.BOX)
    center = full.crop((24,18,80,54))
    # Square root preserves dim paths against the black dungeon background.
    v = np.sqrt(np.concatenate([np.asarray(im).reshape(-1) for im in
                                (small, center)]).astype(np.float32))
    return v / max(float(np.linalg.norm(v)), 1.0)


def fit(root, annotations, out, reviewer=None, validation_session=None, validation_start=None):
    pairs = sorted(labels(root,annotations,reviewer),key=lambda x:(x[0]['session_id'],x[0]['action_id']))
    if validation_start and len({r['session_id'] for r,_ in pairs}) != 1:
        raise ValueError('use --validation-session for multiple sessions')
    train, val = [], []
    for r,y in pairs:
        if validation_session == r['session_id'] or (validation_start and r['action_id'] >= validation_start):
            val.append((r,y))
        elif not validation_start or r['action_id'] < validation_start-32:
            train.append((r,y))
    blocked = {r['frame_sha256'] for r,_ in val}
    groups = {}
    for r,y in train:
        key=r['frame_sha256']
        if key not in blocked:
            groups.setdefault(key,[]).append((r,y))
    train = [g[0] for g in groups.values() if len({y for _,y in g})==1]
    counts = Counter(y for _,y in train)
    if len(set(counts)-{STOP}) < 2:
        raise ValueError('need at least two different reviewed movement classes in training')
    if (validation_session or validation_start is not None) and not val:
        raise ValueError('empty validation selection')
    def read(row):
        path=safe(Path(root),row['session_id']+'/'+row['frame'])
        if digest(path)!=row['frame_sha256']:
            raise ValueError('frame changed during training')
        with Image.open(path) as im:
            return features(im)
    x=np.stack([read(r) for r,_ in track(train,'Preparing training frames')])
    y=np.array([CLASSES.index(a) for _,a in train])
    report=dict(version=VERSION,view='16x9',classes=CLASSES,train=len(train),support=dict(counts),
                validation=len(val),annotation_sha256=digest(Path(annotations)),
                reviewer=reviewer,validation_session=validation_session,validation_start=validation_start,
                embargo=32 if validation_start else 0,excluded=len(pairs)-len(train)-len(val),
                promotion_ready=False)
    if val:
        predictions=[predict((x,y),read(r)) for r,_ in track(val,'Checking validation frames')]
        correct=sum(p['action']==a for p,(_,a) in zip(predictions,val))
        report.update(correct=correct,accuracy=correct/len(val),
                      validation_support=dict(Counter(a for _,a in val)),
                      majority_accuracy=sum(a==counts.most_common(1)[0][0] for _,a in val)/len(val),
                      abstained=sum(p['action']==STOP for p in predictions))
    with Path(out).open('xb') as f:
        np.savez_compressed(f,x=x,y=y,metadata=json.dumps(report))
    return report


def load(path):
    with np.load(path,allow_pickle=False) as m:
        x,y,meta=m['x'],m['y'],json.loads(str(m['metadata']))
    if (meta['version']!=VERSION or tuple(meta['classes'])!=CLASSES or
        x.shape!=(meta['train'],7776) or y.shape!=(len(x),) or len(x)<2 or
        not np.isfinite(x).all() or y.dtype.kind not in 'iu' or
        y.min()<0 or y.max()>=len(CLASSES)):
        raise ValueError('incompatible visual model')
    if meta.get('view')!='16x9':
        print(f'Warning: {path} was trained before 16:9 cropping; retrain it.',file=sys.stderr)
    return x,y


def predict(model,v,threshold=.6,max_distance=.45):
    x,y=model
    distances=np.linalg.norm(x-v,axis=1)
    ids=np.argsort(distances,kind='stable')[:3]
    votes=np.bincount(y[ids],weights=1/(distances[ids]+1e-5)**2,minlength=len(CLASSES))
    proposed=CLASSES[int(votes.argmax())]
    share=float(votes.max()/votes.sum())
    distance=float(distances[ids[0]])
    action=proposed if share>=threshold and distance<=max_distance and np.any(v) else STOP
    return dict(action=action,proposal=proposed,vote_share=round(share,4),distance=round(distance,4))


def play(model,window,steps,execute,diagonals,interval,inventory_model=None,allow_use=False):
    import subprocess,time,mss
    from .adapter import dispatch_movement
    wid=str(int(str(window),0))
    if execute and CLASSES.index(STOP) not in model[1]:
        raise ValueError('label non-gameplay frames before enabling input')
    def run(*args):
        return subprocess.check_output(['xdotool',*args],text=True,timeout=2).strip()
    class Controller:
        def send_key(self,key):
            if run('getactivewindow')!=wid:
                raise ValueError('focus lost')
            run('key','--window',wid,'--delay','60',key)
    from . import inventory
    previous=None
    repeats=0
    menu_keys=0
    if execute:
        print('Movement enabled. Focus the selected game window within 3 seconds. Ctrl+C stops.',flush=True)
        time.sleep(3)
    with mss.mss() as screen:
        for i in range(steps):
            if run('getactivewindow')!=wid:
                return dict(stop='window inactive',steps=i)
            g=dict(v.split('=',1) for v in run('getwindowgeometry','--shell',wid).splitlines() if '=' in v)
            raw=screen.grab(dict(zip(('left','top','width','height'),[int(g[k]) for k in ('X','Y','WIDTH','HEIGHT')])))
            shot=Image.frombytes('RGB',raw.size,raw.rgb)
            if inventory_model is not None:
                iv=inventory.features(shot)
                found=inventory.predict(inventory_model,iv)
                if found['inventory']:
                    key=inventory.decide(found,allow_use)
                    menu_keys+=1
                    if menu_keys>8: key='Escape'  # do not wander in menus
                    print(json.dumps(dict(found,send=key)),flush=True)
                    same=previous is not None and previous.shape==iv.shape and np.linalg.norm(previous-iv)<.002
                    repeats=repeats+1 if same else 0
                    previous=iv
                    if key is None or repeats>=3:
                        return dict(stop='inventory: unsure or unchanged',steps=i)
                    if execute: Controller().send_key(key)
                    time.sleep(interval)
                    continue
                menu_keys=0
            v=features(shot)
            result=predict(model,v)
            # An independent nearest screen example can veto a movement vote.
            nearest=int(np.argmin(np.linalg.norm(model[0]-v,axis=1)))
            screen_type='UNKNOWN' if model[1][nearest]==CLASSES.index(STOP) else 'GAMEPLAY'
            if screen_type!='GAMEPLAY':
                result['action']=STOP
            print(json.dumps(result),flush=True)
            repeats=repeats+1 if previous is not None and previous.shape==v.shape and np.linalg.norm(previous-v)<.015 else 0
            previous=v
            if repeats>=3 or result['action']==STOP:
                return dict(stop='unchanged' if repeats>=3 else 'abstained',steps=i)
            action=(0,1,2,3,13,14,15,16)[ACTIONS.index(result['action'])]
            if execute and not dispatch_movement(Controller(),action,screen_type,diagonal_profile_verified=diagonals):
                return dict(stop='diagonals disabled',steps=i)
            time.sleep(interval)
    return dict(stop='step limit',steps=steps)
