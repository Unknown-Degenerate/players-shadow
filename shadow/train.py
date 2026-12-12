"""CPU-only exploratory raw imitation. No test inference or live dispatch."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import numpy as np
import torch
from torch.nn import functional as F
from .dataset import acceptance, training_inputs, batch_indices, digest
from .model import RawMLP


def prepare(inputs, review, evidence, runtime):
    directory,recovery,evaluation,states,historical = inputs
    e=Path(evidence)
    gate=acceptance(directory,recovery,review,e/'monster_lily_env.py',e/'features.py',evaluation,runtime,e/'gym_wrapper.py',e/'policy.py',e/'hierarchy.py')
    if not gate['exploratory_raw_training_eligible']:
        raise ValueError('exploratory acceptance denied')
    d=training_inputs(*inputs)
    if (gate['dataset_id'],gate['evaluation_revision_id']) != (d['report']['dataset_id'],d['report']['revision_id']):
        raise ValueError('acceptance identity mismatch')
    labels={r['sample_id']:r for r in map(json.loads,(Path(evaluation)/'evaluation_labels.jsonl').read_text().splitlines()) if r['split'] in ('train','validation') and r['raw_target']}
    for p in d['parts'].values():
        durations=[labels[i]['duration_ms'] for i in p['ids']]
        if any(v is not None and (type(v) not in (int,float) or not np.isfinite(v) or v<0) for v in durations):
            raise ValueError('invalid duration')
        p['duration_mask']=np.array([v is not None for v in durations],dtype=bool)
        p['duration']=np.log1p(np.array([0 if v is None else v for v in durations],dtype=np.float32))
        p['x']=np.concatenate([p['vec'],p['valid'],p['map'].mean(axis=(2,3)),p['map_available'][:,None]],axis=1).astype('float32')
    counts=np.bincount(d['parts']['train']['target'],minlength=len(d['vocab']))
    w=1/np.sqrt(counts); d['weights']=np.minimum(w/w.mean(),5).astype('float32')
    d['binding']={'historical_manifest':digest(Path(historical)/'manifest.json'),'evaluation_manifest':digest(Path(evaluation)/'manifest.json'),'review_manifest':digest(Path(review)/'manifest.json'),'acceptance':gate,'source':{n:digest(Path(__file__).parent/n) for n in ('train.py','model.py','dataset.py','observation.py','adapter.py')},'vocab':d['vocab'],'mean':d['mean'].tolist(),'std':d['std'].tolist(),'weights':d['weights'].tolist()}
    return d


def metrics(logits, duration, p):
    pred=logits.argmax(1).numpy(); y=p['target']; classes=set(y.tolist())|set(pred.tolist()); scores=[]
    for c in classes:
        tp=int(((pred==c)&(y==c)).sum()); denom=int((pred==c).sum()+(y==c).sum()); scores.append(2*tp/denom)
    mask=p['duration_mask']; errors=np.abs(np.expm1(duration.numpy()[mask].clip(0,20))-np.expm1(p['duration'][mask]))
    return {'accuracy':float((pred==y).mean()),'macro_f1':float(np.mean(scores)),'known':int((y>=0).sum()),'total':len(y),'duration_count':int(mask.sum()),'duration_mae_ms':float(errors.mean()) if len(errors) else None}


def atomic_save(value,path):
    path=Path(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.checkpoint-')
    try:
        with os.fdopen(fd,'wb') as f:
            torch.save(value,f); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def fit(d,out,seed,epochs=50,resume=False,stop_after=None):
    if seed not in (42,43,44) or not 1<=epochs<=50: raise ValueError('invalid training configuration')
    torch.set_num_threads(1); torch.manual_seed(seed); torch.use_deterministic_algorithms(True)
    out=Path(out); out.mkdir(parents=True,exist_ok=True); path=out/'checkpoint.pt'
    config={'seed':seed,'epochs':epochs,'lr':.0003,'weight_decay':.0001,'batch':64,'patience':5,'torch':str(torch.__version__)}
    binding=hashlib.sha256(json.dumps(d['binding'],sort_keys=True).encode()).hexdigest()
    model=RawMLP(len(d['vocab'])); opt=torch.optim.AdamW(model.parameters(),lr=config['lr'],weight_decay=config['weight_decay'])
    history=[]; best=-1.; best_state=None; stale=0; start=0
    if resume:
        c=torch.load(path,map_location='cpu',weights_only=True)
        if c['binding']!=binding or c['config']!=config: raise ValueError('checkpoint binding mismatch')
        model.load_state_dict(c['model']); opt.load_state_dict(c['optimizer']); torch.set_rng_state(c['rng']); history=c['history']; best=c['best']; best_state=c['best_model']; stale=c['stale']; start=c['epoch']+1
    elif path.exists(): raise FileExistsError('checkpoint exists; use resume')
    p=d['parts']['train']; v=d['parts']['validation']; weights=torch.from_numpy(d['weights'])
    for epoch in range(start,epochs):
        if stale>=5: break
        model.train(); losses=[]
        for ix in batch_indices(len(p['target']),64,seed,epoch):
            logits,dur=model(torch.from_numpy(p['x'][ix])); y=torch.from_numpy(p['target'][ix]); mask=torch.from_numpy(p['duration_mask'][ix]); target=torch.from_numpy(p['duration'][ix])
            loss=F.cross_entropy(logits,y,weight=weights)
            if mask.any(): loss=loss+.2*F.huber_loss(dur[mask],target[mask])
            opt.zero_grad(); loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(),1); opt.step(); losses.append(float(loss.detach()))
        model.eval()
        with torch.no_grad(): m=metrics(*model(torch.from_numpy(v['x'])),v)
        m.update(epoch=epoch+1,train_loss=float(np.mean(losses))); history.append(m)
        if m['macro_f1']>best:
            best=m['macro_f1']; stale=0; best_state={k:t.detach().clone() for k,t in model.state_dict().items()}
        else: stale+=1
        atomic_save({'binding':binding,'config':config,'epoch':epoch,'model':model.state_dict(),'optimizer':opt.state_dict(),'rng':torch.get_rng_state(),'history':history,'best':best,'best_model':best_state,'stale':stale,'input_metadata':d['binding']},path)
        if stop_after is not None and epoch+1>=stop_after: break
    return {'config':config,'binding':binding,'history':history,'best':max(history,key=lambda m:m['macro_f1']),'test_evaluated':False,'promotion_ready':False}
