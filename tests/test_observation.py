import unittest
import numpy as np
from shadow.observation import observation

class ObservationTests(unittest.TestCase):
    def test_contract(self):
        for a in range(17):
            o=observation(np.zeros((16,12,27)),np.full(28,np.nan),np.zeros(28,bool),a,5,.5)
            self.assertEqual(o['vec'].shape,(52,))
            self.assertEqual(o['vec'][28+a],1)
            self.assertEqual(o['vec'][50],1)
            self.assertEqual(o['vec'][51],.5)
            self.assertFalse(o['valid'][:28].any())
            self.assertTrue(np.isfinite(o['vec']).all())
    def test_invalid(self):
        args=(np.zeros((16,12,27)),np.zeros(28),np.ones(28,bool))
        for kw in ({'previous':17},{'goal':6},{'age':.5}):
            with self.assertRaises(ValueError): observation(*args,**kw)
    def test_extractor(self):
        try: import torch
        except ImportError: self.skipTest('optional torch unavailable')
        from shadow.model import ShadowExtractor
        torch.set_num_threads(1)
        model=ShadowExtractor().eval()
        o=observation(np.zeros((16,12,27)),np.zeros(28),np.ones(28,bool),16)
        with torch.no_grad():
            for n in (1,4,16):
                x={k:torch.from_numpy(np.stack([v]*n)) for k,v in o.items()}
                y=model(x)
                self.assertEqual(tuple(y.shape),(n,192))
                self.assertTrue(torch.isfinite(y).all())


class HistoricalTests(__import__('unittest').TestCase):
    def test_missing_and_ambiguous(self):
        from shadow.observation import historical_observation
        r={'state':{'vitals':{'hp':None,'hp_max':30,'level':1},'grid':None},'evidence':{'screen_type':'GAMEPLAY'}}
        o=historical_observation(r)
        self.assertFalse(o['map_available']); self.assertFalse(o['valid'][0]); self.assertTrue(o['valid'][1]); self.assertFalse(o['valid'][28:].any())
        r['state']['grid']={'w':27,'h':12,'cells':[{'ch':'?'}]*324}
        o=historical_observation(r)
        self.assertTrue(o['map_available']); self.assertTrue(o['map'][10].all()); self.assertFalse(o['valid'][16])
    def test_candidate_only(self):
        from shadow.adapter import historical_candidate
        s={'screen_type':'GAMEPLAY','canonical_action':'MOVE_NW'}
        l={'split':'train','raw_target':['GAMEPLAY','y']}
        self.assertEqual(historical_candidate(s,l),13)
        self.assertIsNone(historical_candidate(s,dict(l,split='test')))
        self.assertIsNone(historical_candidate(s,dict(l,annotations=[{'labels':{'canonical_action':None}}])))
        self.assertIsNone(historical_candidate(dict(s,screen_type='MODAL'),l))

class TrainingInputTests(unittest.TestCase):
    def test_batches(self):
        from shadow.dataset import batch_indices
        a=batch_indices(107,64,42)
        self.assertEqual(a,batch_indices(107,64,42))
        self.assertNotEqual(a,batch_indices(107,64,42,1))
        self.assertEqual(sorted(sum(a,[])),list(range(107)))
    def test_actual_layer(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from shadow.dataset import training_inputs, verify_historical
        import shutil
        r=Path(__file__).resolve().parents[4]/'reports'
        args=[r/n for n in ('shadow-dataset-s03','shadow-recovered-s03','shadow-evaluation-s03-v8','shadow-extract-full/states.jsonl','shadow-historical-s03-v13')]
        if not all(p.exists() for p in args): self.skipTest('historical integration fixtures unavailable')
        d=training_inputs(*args)
        self.assertEqual(set(d['parts']),{'train','validation'})
        self.assertEqual(len(d['vocab']),36)
        self.assertEqual(int((d['parts']['validation']['target']<0).sum()),3)
        for part in d['parts'].values(): self.assertTrue((part['vec'][~part['valid']]==0).all())
        with TemporaryDirectory() as tmp:
            dest=Path(tmp)/'layer'; shutil.copytree(args[-1],dest)
            with (dest/'features.jsonl').open('a') as f: f.write('\n')
            with self.assertRaises(ValueError): verify_historical(*args[:-1],dest)

class BaselineTrainingTests(unittest.TestCase):
    def test_resume_and_masks(self):
        import tempfile
        from pathlib import Path
        import torch
        from shadow.train import prepare, fit
        r=Path(__file__).resolve().parents[4]/'reports'
        args=[r/n for n in ('shadow-dataset-s03','shadow-recovered-s03','shadow-evaluation-s03-v8','shadow-extract-full/states.jsonl','shadow-historical-s03-v13')]
        e=r.parent/'evidence/adapter-s03-v7'
        if not all(p.exists() for p in args+[e,r/'shadow-reviewed-s03',r/'shadow-runtime-v9.txt']): self.skipTest('training integration fixtures unavailable')
        d=prepare(args,r/'shadow-reviewed-s03',e,r/'shadow-runtime-v9.txt')
        self.assertEqual(int(d['parts']['train']['duration_mask'].sum()),27)
        self.assertEqual(int(d['parts']['validation']['duration_mask'].sum()),5)
        self.assertTrue((d['weights']<=5).all())
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'a',Path(tmp)/'b'
            full=fit(d,a,42,epochs=3)
            fit(d,b,42,epochs=3,stop_after=1)
            resumed=fit(d,b,42,epochs=3,resume=True)
            self.assertEqual(full,resumed)
            ca,cb=[torch.load(p/'checkpoint.pt',weights_only=True) for p in (a,b)]
            for k in ca['model']: self.assertTrue(torch.equal(ca['model'][k],cb['model'][k]))
            d['binding']['changed']=True
            with self.assertRaises(ValueError): fit(d,b,42,epochs=3,resume=True)
