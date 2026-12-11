import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from shadow.audit import audit_session, run
from shadow.ingest import safe, frame_info
from shadow.align import align

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'session'; (self.root/'frames').mkdir(parents=True)
        self.frame='frames/00000001.png'; Image.new('RGB',(20,20)).save(self.root/self.frame)
        self.p=dict(event='press',action_id=1,key='h',held_keys=[],frame=self.frame,frame_ns=0,press_ns=50_000_000,repeat_events=0)
        self.r=dict(event='release',action_id=1,release_ns=150_000_000,duration_ms=100,repeat_events=0,focus_at_release=True)
    def audit(self,*events):
        (self.root/'actions.jsonl').write_text('\n'.join(json.dumps(e) if isinstance(e,dict) else e for e in events))
        return audit_session(self.root)
    def test_pair(self):
        s,rows=self.audit(self.p,self.r); self.assertEqual(rows[0]['duration_ms'],100); self.assertTrue(rows[0]['eligible_duration'])
    def test_missing_release(self):
        _,rows=self.audit(self.p); self.assertTrue(rows[0]['eligible_action']); self.assertFalse(rows[0]['eligible_duration'])
    def test_duplicate_id(self):
        _,rows=self.audit(self.p,self.p,self.r); self.assertIn('duplicate_press',rows[0]['quality_flags'])
    def test_bad_json(self):
        s,_=self.audit(self.p,'{broken',self.r); self.assertEqual(s['issues']['malformed_record'],1)
    def test_timing(self):
        _,rows=self.audit(dict(self.p,frame_ns=60_000_000),dict(self.r,release_ns=1)); self.assertFalse(rows[0]['eligible_action'])
    def test_repeat_focus(self):
        _,rows=self.audit(self.p,dict(self.r,repeat_events=2,focus_at_release=False)); self.assertIn('repeat_events',rows[0]['quality_flags']); self.assertFalse(rows[0]['eligible_action'])
    def test_path(self):
        with self.assertRaises(ValueError): safe(self.root,'../outside')
        _,rows=self.audit(dict(self.p,frame='../outside'),self.r); self.assertFalse(rows[0]['eligible_action'])
    def test_corrupt(self):
        (self.root/self.frame).write_bytes(b'bad'); _,rows=self.audit(self.p,self.r); self.assertIn('corrupt_frame',rows[0]['quality_flags'])
    def test_overlap(self):
        _,rows=self.audit(self.p,self.r,dict(self.p,action_id=2,press_ns=60_000_000),dict(self.r,action_id=2)); self.assertTrue(all('overlapping_action' in r['quality_flags'] for r in rows))
    def test_duplicate_frame(self):
        _,rows=self.audit(self.p,self.r,dict(self.p,action_id=2,press_ns=200_000_000),dict(self.r,action_id=2,release_ns=300_000_000)); self.assertIn('exact_duplicate_frame',rows[1]['quality_flags'])
    def test_symlink(self):
        (self.root/'frames/link.png').symlink_to(self.root/self.frame)
        with self.assertRaises(ValueError): safe(self.root,'frames/link.png')
    def test_output_guard(self):
        with self.assertRaises(ValueError): run(self.root.parent,self.root/'out')
    def test_cross_session(self):
        seen={}; (self.root/'actions.jsonl').write_text(json.dumps(self.p)+'\n'+json.dumps(self.r))
        audit_session(self.root,seen)
        _,rows=audit_session(self.root,seen)
        self.assertIn('cross_session_exact_duplicate',rows[0]['quality_flags'])
    def test_os_repeat(self):
        _,rows=self.audit(self.p,self.r,dict(self.p,action_id=2,press_ns=151_000_000),dict(self.r,action_id=2,release_ns=251_000_000))
        self.assertTrue(all('suspected_os_repeat' in r['quality_flags'] for r in rows))
    def test_bad_types(self):
        _,rows=self.audit(dict(self.p,frame_ns={},key=[],held_keys=7),dict(self.r,repeat_events={},focus_at_release=[]))
        from shadow.schema import validate_rows
        validate_rows(rows); self.assertFalse(rows[0]['eligible_action'])
    def test_validation_exit(self):
        from shadow.cli import main
        (self.root/'actions.jsonl').write_text('{bad')
        out=Path(self.tmp.name).parent/'shadow-test-output'
        self.assertEqual(main(['audit','--sessions',self.tmp.name,'--out',str(out)]),3)
        import shutil
        shutil.rmtree(out)

    def test_duplicate_json_key(self):
        summary,_=self.audit('{"event":"press","action_id":1,"action_id":2}')
        self.assertEqual(summary['issues']['malformed_record'],1)

    def test_repeat_chain_unique_flags(self):
        events=[]
        for i in range(3):
            t=50_000_000+i*101_000_000
            events.extend([dict(self.p,action_id=i+1,press_ns=t,frame_ns=t),dict(self.r,action_id=i+1,release_ns=t+100_000_000)])
        _,rows=self.audit(*events)
        self.assertTrue(all(r['quality_flags'].count('suspected_os_repeat')==1 for r in rows))
