"""Read pre-press demonstrations and explicit frame judgments."""
import json
from collections import defaultdict
from pathlib import Path
from .align import map_action
from .ingest import discover, safe, digest, records
from .progress import track
from .raw_schema import errors

IDENTITY = ('sample_id','session_id','frame','frame_sha256')
ACTIONS = ('MOVE_N','MOVE_S','MOVE_W','MOVE_E','MOVE_NW','MOVE_NE','MOVE_SW','MOVE_SE')
STOP = 'ABSTAIN'


def queue(root):
    folders=[f for f in discover(Path(root)) if not (f/'.recording').exists()]
    total=sum(1 for f in folders for _ in (f/'frames').glob('*.png'))
    yield from track((row for f in folders for row in session_rows(f)),'Reading recordings',total)


def session_rows(folder):
    hashes = {}
    if (folder/'frames.jsonl').exists():
        for line, item, err in records(safe(folder,'frames.jsonl')):
            if err or item['frame'] in hashes:
                raise ValueError(f'invalid frame index at line {line}')
            hashes[item['frame']] = item['frame_sha256']
    events = defaultdict(list)
    for line, obj, error in records(safe(folder,'actions.jsonl')):
        if error or errors(obj):
            raise ValueError(f'{folder.name}: invalid event at line {line}')
        events[obj['action_id']].append(obj)
    for n, pair in sorted(events.items()):
        if [v['event'] for v in pair] != ['press','release']:
            continue
        p,r = pair
        path = safe(folder,p['frame'])
        if not path.is_file() or p['frame'] != f'frames/{n:08d}.png':
            continue
        valid = (r['focus_at_release'] and not p['held_keys'] and
                 0 <= p['press_ns']-p['frame_ns'] <= 250000000 and
                 r['release_ns'] >= p['press_ns'])
        row = dict(sample_id=f'{folder.name}:{n}',session_id=folder.name,
                   action_id=n,frame=p['frame'],frame_sha256=digest(path),
                   screen_type=None,raw_key=p['key'],eligible_action=valid,
                   focus_at_release=r['focus_at_release'])
        if (folder/'frames.jsonl').exists() and hashes.get(p['frame']) != row['frame_sha256']:
            raise ValueError(f"recording hash mismatch: {path}")
        row['canonical_action'] = map_action(row,'GAMEPLAY')['canonical_action']
        yield row


def labels(root, annotations, reviewer=None):
    index = {r['sample_id']:r for r in queue(root)}
    seen = set()
    for n, obj, error in records(Path(annotations)):
        if error:
            raise ValueError(f'invalid annotation line {n}')
        if reviewer and obj['reviewer'] != reviewer:
            continue
        sid = obj['sample_id']
        row = index.get(sid)
        if not row or any(row[k]!=obj[k] for k in IDENTITY):
            raise ValueError(f'unmatched frame {sid}')
        if sid in seen:
            raise ValueError('duplicate frame judgment, choose one --reviewer')
        seen.add(sid)
        lab = obj['labels']
        screen = lab.get('screen_type')
        if screen == 'GAMEPLAY':
            action = lab.get('canonical_action')
            if action not in ACTIONS:
                continue
        elif screen in ('MODAL','INVENTORY','DEATH','YES_NO_PROMPT','PRESS_ANY_KEY','MENU','MAP'):
            action = STOP
        else:
            continue
        yield row,action
