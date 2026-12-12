import json
import os
import tempfile
import unittest
from pathlib import Path
from shadow.annotate_frames import newest_pending, save_records
from shadow.frames import IDENTITY, queue

class SessionSelection(unittest.TestCase):
    def test_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'sessions'
            labels=Path(tmp)/'labels.jsonl'
            for i,name in enumerate(('old','new','active'),1):
                folder=root/name
                (folder/'frames').mkdir(parents=True)
                with (folder/'actions.jsonl').open('w') as log:
                    for n in (1,2):
                        frame=f'frames/{n:08d}.png'
                        (folder/frame).write_bytes(b'example')
                        print(json.dumps(dict(event='press',action_id=n,frame=frame,key='h',
                              frame_ns=1,press_ns=2,held_keys=[],repeat_events=0)),file=log)
                        print(json.dumps(dict(event='release',action_id=n,release_ns=3,
                              focus_at_release=True,duration_ms=.000001,repeat_events=0)),file=log)
                os.utime(folder/'actions.jsonl',(i,i))
            (root/'active'/'.recording').touch()
            self.assertEqual(len(list(queue(root))),4)
            records={}
            for name in ('new','old'):
                for count in (1,2):
                    rows=newest_pending(root,records,'player')
                    self.assertEqual(rows[0]['session_id'],name)
                    row=next(r for r in rows if (r['sample_id'],'player') not in records)
                    self.assertEqual(row['action_id'],count)
                    records[row['sample_id'],'player']=dict(**{k:row[k] for k in IDENTITY},
                         reviewer='player',labels={'screen_type':'GAMEPLAY'})
                    save_records(labels,records)
            self.assertEqual(len(labels.read_text().splitlines()),4)
            self.assertFalse(newest_pending(root,records,'player'))
            self.assertEqual(newest_pending(root,records,'second')[0]['session_id'],'new')
            (root/'active'/'.recording').unlink()
            self.assertEqual(newest_pending(root,records,'player')[0]['session_id'],'active')
