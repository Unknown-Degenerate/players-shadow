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
