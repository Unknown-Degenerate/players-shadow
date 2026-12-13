"""Rust training and suggestion bridge. Never writes human judgments."""
from pathlib import Path
from collections import Counter
import argparse, json, os, subprocess, tempfile
from PIL import Image
from .frames import queue, IDENTITY
from .ingest import safe,digest

BASE=Path(__file__).resolve().parents[1]
SCREENS=('GAMEPLAY','INVENTORY','MODAL','YES_NO_PROMPT','DEATH','PRESS_ANY_KEY','UNKNOWN','MENU','MAP')
INTENTS=('EXPLORE','DESCEND','LOOT','GEAR','RECOVER','ALTAR','UNKNOWN')
CLASSES={'screen':SCREENS,'intent':INTENTS}
KEYS=('up','down','left','right','y','u','b','n','g','i','o','r','t','.','x','m','p','v','enter','esc','space','tab')

def target(labels,mode):
    if mode=='screen':
        return labels.get('screen_type')
    if labels.get('screen_type')=='GAMEPLAY':
        intent=labels.get('intent') or {}
        return intent.get('value') if isinstance(intent,dict) else intent

def eligible(labels,mode):
    return mode=='screen' or labels.get('screen_type')=='GAMEPLAY'

def merge(labels,mode,value,sid):
    if value not in CLASSES[mode] or not eligible(labels,mode):
        raise ValueError('Invalid label or screen')
    result=dict(labels)
    if mode=='screen':
        result['screen_type']=value
        if value!='GAMEPLAY':
            result.pop('intent',None)
            if result.get('canonical_action','') in ('MOVE_E','MOVE_W','MOVE_N','MOVE_S','MOVE_NW','MOVE_NE','MOVE_SE','MOVE_SW'):
                result.pop('canonical_action')
    else:
        result['intent']=dict(value=value,confidence=0.5,evidence_ids=[sid],alternatives=[])
    return result

def binary():
    src=BASE/'scripts/labeler.rs'
    dest=BASE/'models/labeler'
    dest.parent.mkdir(exist_ok=True)
    if not dest.exists() or dest.stat().st_mtime_ns<src.stat().st_mtime_ns:
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            temp=Path(tmp)/'bin'
            subprocess.run(['rustc','--edition=2021','-O','-C','strip=symbols',str(src),'-o',str(temp)],check=True)
            os.replace(temp,dest)
    return dest

from shadow.view import game_view

def encode(image,row,mode):
    key=bytearray(32)
    k=row['raw_key'].lower()
    k=dict(h='left',j='down',k='up',l='right').get(k,k)
    if mode=='intent' and k in KEYS:
        key[KEYS.index(k)]=255
    return game_view(image).convert('L').resize((48,27),Image.Resampling.BOX).tobytes()+key

def decision(mode,i,v,far,n,threshold):
    reasons=[]
    if float(v)<threshold: reasons.append('close vote')
    if far=='true': reasons.append('unfamiliar image or key')
    if int(n)<5: reasons.append('fewer than 5 examples')
    return dict(suggestion=CLASSES[mode][int(i)],margin=float(v),review_required=bool(reasons),
                reasons=reasons,training_support=int(n),threshold=threshold)

def predict(model,mode,data,threshold=.25):
    if str(model).endswith('.npz'):
        from . import cnn
        return [decision(mode,*parts,threshold) for parts in cnn.predict(model,data)]
    out=subprocess.check_output([binary(),'predict',mode,model],input=data,text=False)
    return [decision(mode,*parts,threshold) for parts in
            (s.split() for s in out.decode().splitlines())]

def model_path(mode):
    network=BASE/'models'/(mode+'.npz')
    if network.exists(): return network
    trained=BASE/'models'/(mode+'.bin')
    return trained if trained.exists() else BASE/'shadow'/('starter-'+mode+'.bin')

def run(args):
    if args.command=='suggest' and not 0<=args.threshold<=1:
        raise ValueError('threshold must be between 0 and 1')
    known={}
    if args.labels.exists():
        for line in args.labels.read_text().splitlines():
            obj=json.loads(line)
            if obj['reviewer']!=args.reviewer: continue
            sid=obj['sample_id']
            if sid in known: raise ValueError('duplicate judgment '+sid)
            known[sid]=obj
    if not args.sessions.is_dir(): raise ValueError('Record a session first')
    tasks=tuple(CLASSES) if args.mode=='both' else (args.mode,)
    payload={m:bytearray() for m in tasks}
    selected={m:[] for m in tasks}
    support={m:Counter() for m in tasks}
    print("Reading frames for",args.command,flush=True)
    use_cnn=os.environ.get('SHADOW_CLASSIFIER')=='cnn'
    def pack(image,row,m):
        image=game_view(image)
        network=use_cnn if args.command=='train' else str(model_path(m)).endswith('.npz')
        if not network: return encode(image,row,m)
        from . import cnn
        return cnn.encode(image,encode(image,row,m)[-32:])
    for row in queue(args.sessions):
        old=known.get(row['sample_id'])
        if old and any(row[k]!=old[k] for k in IDENTITY): raise ValueError('changed frame '+row['sample_id'])
        labels=old['labels'] if old else {}
        for m in tasks:
            value=target(labels,m)
            if not eligible(labels,m): continue
            if args.command=='train':
                if value not in CLASSES[m] or value=='UNKNOWN': continue
                payload[m].append(CLASSES[m].index(value))
                support[m][value]+=1
            elif value is not None or not model_path(m).exists(): continue
            path=safe(args.sessions,row['session_id']+'/'+row['frame'])
            with Image.open(path) as image: payload[m].extend(pack(image,row,m))
            selected[m].append(row)
    predictions=[]
    for m in tasks:
        path=model_path(m)
        if args.command=='train':
            path=BASE/'models'/(m+('.npz' if use_cnn else '.bin'))
            if len(support[m])<2:
                print(m,'needs two distinct reviewed classes. Existing model unchanged.')
                continue
            if use_cnn:
                import numpy as np
                from . import cnn
                rows=np.frombuffer(bytes(x for i in range(0,len(payload[m]),cnn.D+1)
                                         for x in payload[m][i+1:i+cnn.D+1]),np.uint8).reshape(-1,cnn.D)
                data=cnn.dumps(cnn.fit(rows,np.frombuffer(bytes(payload[m][::cnn.D+1]),np.uint8)))
            else:
                data=subprocess.check_output([binary(),'train',m],input=payload[m])
                # An older network would otherwise still take priority.
                (BASE/'models'/(m+'.npz')).unlink(missing_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                f.write(data)
            os.replace(f.name,path)
            print(m,dict(support[m]),path)
        elif selected[m]:
            fingerprint=digest(path)
            for r,decision_row in zip(selected[m],predict(path,m,payload[m],args.threshold),strict=True):
                predictions.append(dict(**{k:r[k] for k in IDENTITY},task=m,**decision_row,model_sha256=fingerprint,reviewer=args.reviewer))
    if args.command=='suggest':
        out=BASE/'suggestions.jsonl'
        if out.resolve()==args.labels.resolve(): raise ValueError('choose a separate label file')
        with tempfile.NamedTemporaryFile(mode='w',dir=BASE,delete=False) as f:
            for row in predictions: print(json.dumps(row),file=f)
        os.replace(f.name,out)
        print(len(predictions),'suggestions,',sum(x['review_required'] for x in predictions),'flagged for review in',out)
        return predictions

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['train','suggest'])
    p.add_argument('--sessions',type=Path,default=BASE/'sessions')
    p.add_argument('--labels',type=Path,default=BASE/'labels.jsonl')
    p.add_argument('--threshold',type=float,default=.25)
    p.add_argument('--reviewer',default='player')
    p.add_argument('--mode',choices=['screen','intent','both'],default='both')
    try: run(p.parse_args())
    except (ValueError,OSError,subprocess.CalledProcessError) as exc: p.error(str(exc))
