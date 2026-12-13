"""Fixed labelling rules: a gameplay frame where R was pressed has intent RECOVER."""
import argparse,fcntl,json,os
from pathlib import Path
from .frames import queue
from .labeler import BASE,merge

def apply(sessions,labels,reviewer='player'):
    if not labels.exists() or not sessions.is_dir(): return 0
    keys={r['sample_id']:(r['raw_key'],r['frame_sha256']) for r in queue(sessions)}
    with labels.with_suffix(labels.suffix+'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        rows=[json.loads(l) for l in labels.read_text().splitlines()]
        changed=0
        for row in rows:
            key,digest=keys.get(row['sample_id'],(None,None))
            lab=row['labels']
            if (row['reviewer']!=reviewer or digest!=row['frame_sha256'] or (key or '').lower()!='r'
                    or lab.get('screen_type')!='GAMEPLAY'
                    or lab.get('intent',{}).get('value')=='RECOVER'): continue
            row['labels']=merge(lab,'intent','RECOVER',row['sample_id']); changed+=1
        if changed:
            tmp=labels.with_name(labels.name+'.tmp')
            tmp.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            os.replace(tmp,labels)
    return changed

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--sessions',type=Path,default=BASE/'sessions')
    p.add_argument('--labels',type=Path,default=BASE/'labels.jsonl')
    p.add_argument('--reviewer',default='player')
    a=p.parse_args()
    print(apply(a.sessions,a.labels,a.reviewer),'frames set to RECOVER (R key)')
