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

    def test_annotation_agreement(self):
        import tempfile, json
        from pathlib import Path
        from unittest.mock import patch
        from shadow.dataset import review_annotations, jsonl
        r=rows(); q=review_sample(r)[0]
        a=dict(q,reviewer='one',labels={'screen_type':'GAMEPLAY'})
        b=dict(q,reviewer='two',labels={'screen_type':'UNKNOWN'})
        with tempfile.TemporaryDirectory() as d, patch('shadow.dataset.verify_dataset',return_value=({'dataset_id':'fixture','seed':42},r,[])):
            p=Path(d); f=p/'annotations.jsonl'; f.write_text(jsonl([a,b]))
            report=review_annotations(p/'dataset',f,p/'review')
            self.assertEqual(report['fields']['screen_type']['pairwise_agreement'],0)
            self.assertEqual(len(report['conflicts']),1)
            f.write_text(jsonl([a,a]))
            with self.assertRaises(ValueError): review_annotations(p/'dataset',f,p/'bad')
            f.write_text(jsonl([dict(a,frame_sha256='wrong')]))
            with self.assertRaises(ValueError): review_annotations(p/'dataset',f,p/'bad')

    def test_resume(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from shadow.dataset import build
        r=rows()
        for i,x in enumerate(r): x['frame_sha256']=str(i)
        segments=[dict(sample_id=x['sample_id'],segment_id=None) for x in r]
        inputs=(r,segments,{'sessions':[]},{'parser_sha256':'p','adapter_glyph_seed_sha256':'g'},{'source':'h'})
        with tempfile.TemporaryDirectory() as d, patch('shadow.dataset.load_inputs',return_value=inputs):
            out=Path(d)/'dataset'
            first=build('a','e',out,resume=True)
            self.assertEqual(first,build('a','e',out,resume=True))
            with self.assertRaises(ValueError): build('a','e',out,seed=43,resume=True)
            (out/'labels.jsonl').write_text('tampered')
            with self.assertRaises(ValueError): build('a','e',out,resume=True)

    def test_review_layer(self):
        import tempfile, json
        from pathlib import Path
        from unittest.mock import patch
        from shadow.dataset import reviewed_layer, jsonl
        r=rows(3)
        labels=label_rows(r,[dict(sample_id=x['sample_id'],segment_id='seg') for x in r])
        for x in labels: x.update(split='train',raw_target=['GAMEPLAY','h'],duration_ms=100)
        record=dict(sample_id='s:0',labels={'screen_type':'MODAL'})
        def review(directory, annotations, out):
            out.mkdir(); (out/'annotations.jsonl').write_text(jsonl([record]))
            return {'annotations_sha256':'hash'}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            with patch('shadow.dataset.verify_dataset',return_value=({'dataset_id':'id'},r,labels)), patch('shadow.dataset.review_annotations',side_effect=review):
                report=reviewed_layer(p/'dataset',p/'annotations',p/'out')
            self.assertEqual(report['quarantined'],3)
            self.assertEqual(report['confusion_human_by_parser']['MODAL']['GAMEPLAY'],1)
            result=[json.loads(x) for x in (p/'out'/'reviewed_labels.jsonl').read_text().splitlines()]
            self.assertTrue(all(x['raw_target'] is None and x['duration_ms'] is None and x['split']=='train' for x in result))
            self.assertEqual(labels[0]['raw_target'],['GAMEPLAY','h'])

class DuplicateGroups(unittest.TestCase):
    def test_transitive_groups(self):
        from shadow.duplicates import groups
        self.assertEqual(groups([('a','0'),('b','7'),('c','3f'),('d','ffff'),('a','ffff0000')]), [0,0,0,3,0])

class RecoveryTests(unittest.TestCase):
    def test_adapter_literal(self):
        import tempfile
        from pathlib import Path
        from shadow.dataset import adapter_mapping
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'adapter.py'
            p.write_text('self.action_map = {0: "UP", 1: "DOWN"}')
            self.assertEqual(adapter_mapping(p),{0:'UP',1:'DOWN'})
            p.write_text('self.action_map = dict()')
            with self.assertRaises(ValueError): adapter_mapping(p)

class AcceptanceTests(unittest.TestCase):
    def test_actual_gate_and_tamper(self):
        import tempfile, shutil, json
        from pathlib import Path
        from shadow.dataset import acceptance
        root=next((p for p in Path(__file__).resolve().parents if (p/"reports").is_dir() and (p/"evidence").is_dir()),Path(__file__).resolve().parents[1])
        r=root/'reports'; a=root/'evidence'/'adapter-s03-v7'
        if not (r/'shadow-recovered-s03').exists() or not a.exists():
            self.skipTest('cumulative integration fixtures unavailable')
        args=(r/'shadow-dataset-s03',r/'shadow-recovered-s03',r/'shadow-reviewed-s03',a/'monster_lily_env.py',a/'features.py')
        missing=[str(p) for p in args if not p.exists()]
        if missing: self.skipTest('missing integration fixtures: '+', '.join(missing))
        result=acceptance(*args)
        self.assertEqual(result['static_map_shape'],[16,12,27])
        self.assertEqual(result['overlap_groups']['validation_test'],1)
        self.assertFalse(result['promotion_ready'])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'recovery'; shutil.copytree(args[1],p)
            with (p/'recovered_labels.jsonl').open('a') as f: f.write('\n')
            with self.assertRaises(ValueError): acceptance(args[0],p,*args[2:])


class EvaluationRevision(unittest.TestCase):
    def test_overlap(self):
        from shadow.dataset import remove_evaluation_overlap
        def row(split, group):
            return dict(split=split,duplicate_group=group,raw_target='x',duration_ms=1,
                        adapter_target=None,intent_target=None,adapter_candidate_id=0,quarantine_reasons=[])
        rows=[row('train','a'),row('validation','b'),row('test','b')]
        original=rows[2].copy()
        self.assertEqual(remove_evaluation_overlap(rows),1)
        self.assertIsNone(rows[1]['raw_target'])
        self.assertEqual(rows[2],original)
        with self.assertRaises(ValueError):
            remove_evaluation_overlap([row('train','b'),row('test','b')])

class RevisionAcceptanceTests(unittest.TestCase):
    def test_revision_and_runtime_provenance(self):
        import tempfile
        from pathlib import Path
        from shadow.dataset import acceptance
        root=next((p for p in Path(__file__).resolve().parents if (p/"reports").is_dir() and (p/"evidence").is_dir()),Path(__file__).resolve().parents[1])
        r=root/'reports'; a=root/'evidence'/'adapter-s03-v7'
        if not (r/'shadow-runtime-v9.txt').exists():
            self.skipTest('cumulative runtime evidence unavailable')
        args=(r/'shadow-dataset-s03',r/'shadow-recovered-s03',r/'shadow-reviewed-s03',a/'monster_lily_env.py',a/'features.py',r/'shadow-evaluation-s03-v8',r/'shadow-runtime-v9.txt',a/'gym_wrapper.py',a/'policy.py',a/'hierarchy.py')
        missing=[str(p) for p in args if not p.exists()]
        if missing: self.skipTest('missing integration fixtures: '+', '.join(missing))
        result=acceptance(*args)
        self.assertTrue(result['exploratory_raw_training_eligible'])
        self.assertFalse(result['promotion_ready'])
        self.assertEqual(sum(result['overlap_groups'].values()),0)
        self.assertEqual(result['target_masks']['test']['raw'],30)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'report.txt'
            p.write_text(args[6].read_text().replace('Map finite: True','Map finite: False'))
            with self.assertRaises(ValueError): acceptance(*args[:6],p,*args[7:])
            p.write_text(args[7].read_text()+'\n')
            with self.assertRaises(ValueError): acceptance(*args[:7],p,*args[8:])
            import shutil
            e=Path(d)/'evaluation'; shutil.copytree(args[5],e)
            with (e/'evaluation_labels.jsonl').open('a') as f: f.write('\n')
            with self.assertRaises(ValueError): acceptance(*args[:5],e,*args[6:])
