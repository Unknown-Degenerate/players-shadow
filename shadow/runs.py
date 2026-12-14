"""Run history: deepest floor per run, baseline, recent form, and whether a change could be luck."""
import argparse,json,random,statistics
from pathlib import Path
from PIL import Image
from . import depth
from .progress import track

# Floors before each area. Assumes Labs follows Hall 8; edit if the game differs.
OFFSETS={'Hall':0,'Labs':8}

def scan_session(folder,known,every=5):
    """A recording can hold several runs: a return to Hall 1 starts a new one."""
    frames=sorted((folder/'frames').glob('*.png'))
    picked=sorted(set(frames[::every]+frames[-10:]))
    runs=[]; best=None; unread=[]
    for f in track(picked,'Reading floors'):
        with Image.open(f) as im:
            seen=depth.read(im,known)
            if seen is None:
                if len(depth.glyphs(im))>=5: unread.append(f)
                continue
        if seen[0] not in OFFSETS: unread.append(f); continue
        floor=OFFSETS[seen[0]]+seen[1]
        if floor==1 and best and best[0]>1: runs.append(best); best=None
        if not best or floor>best[0]: best=(floor,f'{seen[0]} {seen[1]}')
    if best: runs.append(best)
    return runs,unread

def scan(sessions,log,player):
    rows=load(log); done={r['session'] for r in rows}; known=depth.templates()
    for folder in sorted(Path(sessions).iterdir()):
        if folder.name in done or (folder/'.recording').exists() or not (folder/'actions.jsonl').exists(): continue
        runs,unread=scan_session(folder,known)
        if unread:
            print(f'{folder.name}: {len(unread)} unreadable headers, e.g. {unread[0]}\n'
                  '  If it shows a new floor, run: python -m shadow.depth teach FRAME "Hall 9"\n'
                  '  then delete this session from runs.jsonl and scan again.')
            # A few dim or covered headers are normal; many suggest a floor we cannot read.
            if len(unread)>5:
                print('  Too many to trust, so this session was not logged.'); continue
        when=(folder/'actions.jsonl').stat().st_mtime
        for n,(floor,name) in enumerate(runs,1):
            rows.append(dict(session=folder.name,run=n,time=when,player=player,floor=floor,reached=name))
            print(f'logged {player}: {name} (floor {floor})')
    rows.sort(key=lambda r:(r['time'],r['session'],r['run']))
    Path(log).write_text(''.join(json.dumps(r)+'\n' for r in rows))

def load(log):
    p=Path(log)
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

def luck_p(a,b,trials=10000):
    """Permutation test: how often random shuffling gives a gap in averages this big."""
    gap=abs(statistics.mean(b)-statistics.mean(a)); pool=a+b; rng=random.Random(0); hits=0
    for _ in range(trials):
        rng.shuffle(pool)
        hits+=abs(statistics.mean(pool[len(a):])-statistics.mean(pool[:len(a)]))>=gap-1e-9
    return (hits+1)/(trials+1)

def report(rows,n=10):
    for player in sorted({r['player'] for r in rows}):
        d=[r['floor'] for r in rows if r['player']==player]
        print(f'\n{player}: {len(d)} runs, best floor {max(d)}')
        print(f'  last {min(n,len(d))}: median {statistics.median(d[-n:])}')
        if len(d)<2*n:
            print(f'  need {2*n-len(d)} more runs to judge improvement'); continue
        first,prev,last=d[:n],d[-2*n:-n],d[-n:]
        print(f'  baseline (first {n}): median {statistics.median(first)}')
        for label,old in (('baseline',first),(f'previous {n}',prev)):
            p=luck_p(old,last); gap=statistics.mean(last)-statistics.mean(old)
            verdict='unlikely to be luck alone' if p<.05 else 'could easily be luck'
            print(f'  vs {label}: {gap:+.1f} floors on average, p={p:.3f}, {verdict}')

def main():
    a=argparse.ArgumentParser(); a.add_argument('command',choices=['scan','report'])
    a.add_argument('--sessions',default='sessions'); a.add_argument('--log',default='runs.jsonl')
    a.add_argument('--player',default='player'); a.add_argument('--window',type=int,default=10)
    a=a.parse_args()
    if a.command=='scan': scan(a.sessions,a.log,a.player)
    report(load(a.log),a.window)

if __name__=='__main__': main()
