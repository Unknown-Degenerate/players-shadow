import json
from pathlib import Path
import shutil, tempfile, unittest
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from shadow import labeler as l
from shadow.annotate_frames import newest_pending,pass_rows
from shadow.frames import queue, IDENTITY


class ReviewTests(unittest.TestCase):
    def test_confidence(self):
        self.assertTrue(l.decision('screen',0,.1,'false',50,.25)['review_required'])
        self.assertTrue(l.decision('intent',1,.9,'true',50,.25)['review_required'])
        self.assertTrue(l.decision('screen',0,.9,'false',3,.25)['review_required'])
        self.assertFalse(l.decision('screen',0,.9,'false',50,.25)['review_required'])

    def test_separate_passes(self):
        initial={'screen_type':'GAMEPLAY','canonical_action':'MOVE_E'}
        reviewed=l.merge(initial,'intent','EXPLORE','s:1')
        self.assertEqual(reviewed['canonical_action'],'MOVE_E')
        self.assertEqual(l.target(reviewed,'intent'),'EXPLORE')
        changed=l.merge(reviewed,'screen','MODAL','s:1')
        self.assertEqual(changed,{'screen_type':'MODAL'})
        with self.assertRaises(ValueError): l.merge(changed,'intent','EXPLORE','s:1')

    @unittest.skipUnless(shutil.which('rustc'),'Rust compiler required')
    def test_real_rust_and_review_queue(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(l,'BASE',Path(tmp)):
            base=Path(tmp)
            (base/'scripts').mkdir()
            shutil.copy(Path(__file__).resolve().parents[1]/'scripts/labeler.rs',base/'scripts')
            session=base/'sessions'/'sample'
            (session/'frames').mkdir(parents=True)
            with (session/'actions.jsonl').open('w') as log:
                for i in range(1,6):
                    frame=f'frames/{i:08d}.png'
                    Image.new('L',(60,50),40*i).save(session/frame)
                    print(json.dumps(dict(event='press',action_id=i,frame=frame,key='h',
                          frame_ns=1,press_ns=2,held_keys=[],repeat_events=0)),file=log)
                    print(json.dumps(dict(event='release',action_id=i,release_ns=3,
                          focus_at_release=True,duration_ms=.000001,repeat_events=0)),file=log)
            rows=list(queue(session.parent))
            records={}
            for row,screen,intent in zip(rows,['GAMEPLAY']*3+['MODAL'],['LOOT','GEAR',None,None]):
                sid=row['sample_id']
                labels={'screen_type':screen}
                if intent: labels=l.merge(labels,'intent',intent,sid)
                records[sid,'player']=dict(**{k:row[k] for k in IDENTITY},reviewer='player',labels=labels)
            self.assertEqual(len(newest_pending(session.parent,records,'player','intent')),3)
            args=SimpleNamespace(command='train',mode='both',sessions=session.parent,reviewer='player',
                                 labels=base/'labels.jsonl',threshold=.25)
            args.labels.write_text(''.join(json.dumps(r)+'\n' for r in records.values()))
            before=args.labels.read_bytes()
            l.run(args)
            args.mode='review'
            args.out=args.labels
            flagged,details=pass_rows(args,records)
            self.assertEqual({(r['sample_id'],r['task']) for r in flagged},
                             {('sample:3','intent'),('sample:5','screen')})
            self.assertEqual(len(details),2)
            self.assertEqual(before,args.labels.read_bytes())
            for r in flagged:
                sid=r['sample_id']
                key=(sid,'player')
                labels=records.get(key,{}).get('labels',{})
                records[key]=dict(**{k:r[k] for k in IDENTITY},reviewer='player',
                                  labels=l.merge(labels,r['task'],'UNKNOWN',sid))
            args.labels.write_text(''.join(json.dumps(r)+'\n' for r in records.values()))
            self.assertEqual(pass_rows(args,records)[0],[])
