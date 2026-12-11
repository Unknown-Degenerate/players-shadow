import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from shadow.duplicates import DuplicateIndex
from shadow.publish import publish
from shadow.raw_schema import errors

class Hardening(unittest.TestCase):
    def test_index_matches_brute_force(self):
        rng=random.Random(42); index=DuplicateIndex(); seen=[]
        for i in range(1500):
            x=rng.getrandbits(64) if not seen or i%2 else rng.choice(seen) ^ (1 << rng.randrange(64))
            self.assertEqual(index.near(f'{x:016x}'),any((x^y).bit_count()<=3 for y in seen))
            index.add(str(i),f'{x:016x}'); seen.append(x)
    def test_raw_schema(self):
        p=dict(event='press',action_id=1,key='h',held_keys=[],frame='frames/00000001.png',frame_ns=0,press_ns=1,repeat_events=0)
        self.assertEqual(errors(p),[])
        for k in p:
            q=dict(p); del q[k]; self.assertTrue(errors(q))
        for q in [dict(p,repeat_events=1),dict(p,action_id=True),dict(p,frame='../x.png'),dict(p,extra=1)]: self.assertTrue(errors(q))
        self.assertEqual(errors(dict(event='incomplete',action_id=1)),[])
        self.assertTrue(errors(dict(event='release',action_id=1)))
    def test_publish_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'report'
            with patch('shadow.publish.os.rename',side_effect=OSError('injected')):
                with self.assertRaises(OSError): publish(out,[('a','x'),('b','y')])
            self.assertFalse(out.exists()); self.assertEqual(list(Path(tmp).iterdir()),[])
            publish(out,[('a','x'),('b','y')]); self.assertEqual((out/'b').read_text(),'y')
            with self.assertRaises(ValueError): publish(out,[('a','z')])
            self.assertEqual((out/'a').read_text(),'x')
