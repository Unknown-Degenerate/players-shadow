import unittest
from shadow.dataset import partition, label_rows, review_sample


def rows(n=400):
    return [dict(sample_id=f's:{i}',session_id='s',action_id=i,quality_flags=[],
                 eligible_action=True,eligible_duration=True,focus_at_release=True,
                 state_ref=f'states.jsonl#{i}',screen_type='GAMEPLAY',raw_key='h',
                 canonical_action='MOVE_W',duration_ms=100,frame='f',frame_sha256='h')
            for i in range(n)]


class Dataset(unittest.TestCase):
    def test_embargo(self):
        p=partition(rows())
        self.assertEqual(sum(v=='embargo' for v in p.values()),64)
        self.assertEqual(p['s:279'],'train')
        self.assertEqual(p['s:312'],'validation')
        self.assertEqual(p['s:372'],'test')
        with self.assertRaises(ValueError): partition(rows(),embargo=31)

    def test_groups(self):
        r=rows(10)
        for i,x in enumerate(r): x['session_id']=str(i%3)
        p=partition(r)
        for g in ('0','1','2'):
            self.assertEqual(len({p[x['sample_id']] for x in r if x['session_id']==g}),1)
        self.assertEqual(set(p.values()),{'train','validation','test'})

    def test_quarantine(self):
        r=rows(); r[0]['quality_flags']=['near_duplicate_frame']; r[1]['focus_at_release']=False
        s=[dict(sample_id=x['sample_id'],segment_id=None) for x in r]
        s[279]['segment_id']=s[280]['segment_id']='boundary'
        result=label_rows(r,s)
        self.assertEqual(result[0]['exclusion'],'duplicate_quarantine')
        self.assertEqual(result[1]['exclusion'],'ambiguous_recording')
        self.assertEqual(result[279]['exclusion'],'boundary_segment')
        self.assertIsNone(result[0]['raw_target'])
        self.assertIsNone(result[2]['adapter_target'])
        self.assertEqual(result[2]['duration_ms'],100)
        self.assertEqual(result[2]['intent'],'UNKNOWN')

    def test_review(self):
        r=rows(); r[-1]['raw_key']='rare'
        q=review_sample(r)
        self.assertEqual(q,review_sample(r))
        self.assertIn('s:399',{x['sample_id'] for x in q})
        self.assertTrue(all(x['labels'] is None for x in q))

    def test_frozen_dataset(self):
        import tempfile, json, hashlib
        from pathlib import Path
        from collections import Counter
        from shadow.dataset import canonical, jsonl, verify_dataset, baseline, PARTS
        r=rows()
        for i,x in enumerate(r): x['frame_sha256']=str(i)
        s=[dict(sample_id=x['sample_id'],segment_id=None) for x in r]
        labels=label_rows(r,s)
        support={p:dict(Counter(canonical(x['raw_target']) for x in labels if x['split']==p)) for p in PARTS}
        files={'samples.jsonl':jsonl(r),'labels.jsonl':jsonl(labels),'review_queue.jsonl':jsonl(review_sample(r))}
        m=dict(schema='shadow/dataset/1',seed=42,output_hashes={k:hashlib.sha256(v.encode()).hexdigest() for k,v in files.items()},counts=dict(Counter(x['split'] for x in labels)),split_ids={p:[x['sample_id'] for x in labels if x['split']==p] for p in (*PARTS,'excluded')},class_support=support,train_vocabulary=sorted(support['train']))
        m['dataset_id']=hashlib.sha256(canonical(m).encode()).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for k,v in files.items(): (p/k).write_text(v)
            (p/'manifest.json').write_text(json.dumps(m))
            self.assertEqual(verify_dataset(p)[0],m)
            b=baseline(p); self.assertEqual(b['accuracy']['majority'],1); self.assertFalse(b['test_evaluated']); self.assertEqual(b['previous_action_covered'],0)
            (p/'labels.jsonl').write_text('tampered')
            with self.assertRaises(ValueError): verify_dataset(p)
