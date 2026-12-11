import unittest,tempfile,json
from pathlib import Path
from shadow.knowledge import inspect,glyphs
from shadow.perception import bridge
class S02(unittest.TestCase):
    def test_legacy_and_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); k=p/'knowledge.json'; k.write_text(json.dumps({'tileset_map':['a'],'entities':{},'item_effects':{}})); original=k.read_bytes()
            seed=p/'seed.json'; seed.write_text(json.dumps({'glyphs':{'0'*30:'a','1'*30:'b'}})); (p/'glyphs.json').write_text(json.dumps({'0'*30:'z','1'*30:'b','2'*30:'c'}))
            r=inspect(p,seed); self.assertEqual(r['schema'],'shadow-legacy-tileset/1'); self.assertEqual(r['matching_masks'],1); self.assertEqual(r['conflicts'],['0'*30]); self.assertEqual(r['unverified_new_masks'],1); self.assertFalse(r['canonical_verified']); self.assertEqual(k.read_bytes(),original)
    def test_invalid_mask(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'g'; p.write_text('{"bad":"x"}'); self.assertRaises(ValueError,glyphs,p)
    def test_unknown(self):
        s=bridge({'screen_type':'UNKNOWN'},1); self.assertIsNone(s['grid']); self.assertIsNone(s['tick']); self.assertIsNone(s['vitals']['hp']); self.assertIsNone(s['content_hash'])
    def test_grid_and_defaults(self):
        m=[[' ']*27 for _ in range(12)]; m[6][13]='@'; m[0][0]='_'; m[0][1]='s_alerted'; s=bridge({'screen_type':'GAMEPLAY','map':m,'ui':{'hp':30,'valid':False}},2)
        self.assertEqual(s['player']['x'],13); self.assertEqual(s['grid']['cells'][0]['ch'],'_'); self.assertEqual(s['grid']['cells'][1]['flags'],['alerted']); self.assertIsNone(s['vitals']['hp']); self.assertEqual(len(s['grid']['cells']),324)
    def test_hash_excludes_id(self):
        self.assertEqual(bridge({},1)['screen_hash'],bridge({},2)['screen_hash']); self.assertNotEqual(bridge({},1)['screen_hash'],bridge({'modal_text':'x'},1)['screen_hash'])
