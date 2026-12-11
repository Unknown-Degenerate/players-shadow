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

class Segmentation(unittest.TestCase):
    def test_boundaries(self):
        from shadow.align import segment
        rows=[]; states=[]
        for i, screen in enumerate(['GAMEPLAY','GAMEPLAY','INVENTORY','GAMEPLAY','GAMEPLAY','GAMEPLAY','GAMEPLAY',None],1):
            t=i*1_000_000_000 + (6_000_000_000 if i>=7 else 0)
            rows.append(dict(sample_id=f's:{i}',session_id='s',action_id=i,frame=str(i),frame_sha256=str(i),press_ns=t,focus_at_release=i!=5,quality_flags=[],eligible_action=True,eligible_duration=True))
            if screen: states.append({'evidence':dict(session_id='s',frame=str(i),frame_sha256=str(i),screen_type=screen)})
        result=segment(rows,states)
        self.assertEqual([r['segment_id'] for r in result],['s:1','s:1',None,'s:4',None,'s:6','s:7',None])
        self.assertEqual(result[-1]['boundary_reason'],'missing_state')
        self.assertNotIn('segment_id',rows[0])
        with self.assertRaises(ValueError): segment(rows,states+states[:1])
        with self.assertRaises(ValueError): segment(rows+rows[:1],states)

class ActionMapping(unittest.TestCase):
    def test_gameplay(self):
        from shadow.align import map_action
        row = dict(sample_id='s:1', eligible_action=True, focus_at_release=True)
        for key, expected in [('up','MOVE_N'),('h','MOVE_W'),('u','MOVE_NE'),('g','PICKUP'),('i','INVENTORY')]:
            result = map_action(dict(row, raw_key=key), 'GAMEPLAY')
            self.assertEqual(result['canonical_action'], expected)
            self.assertIsNone(result['adapter_action_id'])
    def test_ambiguity(self):
        from shadow.align import map_action
        row = dict(sample_id='s:1', eligible_action=True, focus_at_release=True)
        for key in ('space','t','p','o','escape','7','U'):
            self.assertIsNone(map_action(dict(row,raw_key=key),'GAMEPLAY')['canonical_action'])
        for screen in ('INVENTORY','UNKNOWN',None):
            self.assertIsNone(map_action(dict(row,raw_key='u'),screen)['canonical_action'])
        self.assertIsNone(map_action(dict(row,raw_key='h',focus_at_release=False),'GAMEPLAY')['canonical_action'])

class Association(unittest.TestCase):
    def test_exact_join_and_missing(self):
        from shadow.align import associate_states, map_action
        rows=[dict(sample_id=str(i),session_id='s',frame=str(i),frame_sha256='hash',raw_key='up',eligible_action=True,focus_at_release=True) for i in range(2)]
        states=[dict(evidence=dict(session_id='s',frame='0',frame_sha256='hash',screen_type='GAMEPLAY'),state=dict(content_hash=None))]
        maps=[map_action(rows[0],'GAMEPLAY'),map_action(rows[1],None)]
        result=associate_states(rows,states,maps)
        self.assertEqual(result[0]['state_ref'],'states.jsonl#0')
        self.assertEqual(result[0]['canonical_action'],'MOVE_N')
        self.assertIsNone(result[1]['state_ref'])
        self.assertFalse(result[0]['eligible_transition'])
        self.assertNotIn('state_ref',rows[0])
        with self.assertRaises(ValueError): associate_states(rows,states+states,maps)
        with self.assertRaises(ValueError): associate_states(rows,states,maps[:1])
