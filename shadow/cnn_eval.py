"""Held-out per-class accuracy: 5 folds of 100-frame blocks, so near-duplicates stay together."""
import json,sys,zlib
import numpy as np
from PIL import Image
from . import cnn,labeler
from .frames import queue

def data(task):
    lab={}
    for line in open(labeler.BASE/'labels.jsonl'):
        o=json.loads(line); lab[o['sample_id']]=o['labels']
    X,y,fold=[],[],[]
    for r in queue(labeler.BASE/'sessions'):
        value=labeler.target(lab.get(r['sample_id'],{}),task)
        if value in (None,'UNKNOWN'): continue
        with Image.open(labeler.BASE/'sessions'/r['session_id']/r['frame']) as im:
            X.append(np.frombuffer(cnn.encode(im,labeler.encode(im,r,task)[-32:]),np.uint8))
        y.append(labeler.CLASSES[task].index(value))
        fold.append(zlib.crc32(f"{r['session_id']}{r['action_id']//100}".encode())%5)
    return np.stack(X),np.array(y),np.array(fold)

def run(task,folds=range(5)):
    X,y,fold=data(task); result={}
    for k in folds:
        test=fold==k
        model=cnn.fit(X[~test],y[~test])
        guess=model['classes'][cnn.probabilities(model,X[test]).argmax(1)]
        for truth,g in zip(y[test],guess):
            row=result.setdefault(labeler.CLASSES[task][truth],[0,0])
            row[0]+=int(truth==g); row[1]+=1
    return result

if __name__=='__main__':
    for task in sys.argv[1:] or ['screen','intent']:
        for name,(hit,total) in run(task).items():
            print(f'{task:7}{name:16}{hit/total:5.0%}  ({hit}/{total})')
