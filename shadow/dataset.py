"""S3: hash-bound exploratory dataset, without modifying recordings or S2 reports."""
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from .align import segment, map_action, associate_states
from .ingest import digest
from .publish import publish
from .verify_report import verify

DUPLICATES = {'exact_duplicate_frame', 'near_duplicate_frame',
              'cross_session_exact_duplicate', 'cross_session_near_duplicate'}
PARTS = ('train', 'validation', 'test')


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(',', ':'))


def jsonl(rows):
    return ''.join(canonical(row) + '\n' for row in rows)


def load_inputs(audit, extraction):
    a, e = Path(audit), Path(extraction)
    paths = [a/'audit.json', a/'aligned.jsonl', e/'extraction.json',
             e/'states.jsonl', e/'segments.json', e/'actions.json', e/'associated.json']
    hashes = {p.name: digest(p) for p in paths}
    check = verify(a)
    if check['errors'] or not check['revision2_field_present']:
        raise ValueError('audit consistency failure')
    report = json.loads(paths[0].read_text())
    if report['validation_failed']:
        raise ValueError('audit validation failed')
    rows = [json.loads(line) for line in paths[1].read_text().splitlines()]
    meta = json.loads(paths[2].read_text())
    states = [json.loads(line) for line in paths[3].read_text().splitlines()]
    if (not meta.get('complete') or meta.get('pilot_only') or meta['errors'] or
            meta['states_sha256'] != hashes['states.jsonl'] or
            len(states) != meta['rows'] or len(states) != meta['discovered']):
        raise ValueError('incomplete or inconsistent extraction')
    segments = segment(rows, states)
    by_id = {r['sample_id']: r for r in rows}
    mappings = [dict(s, **{k:v for k,v in map_action(by_id[s['sample_id']], s['screen_type']).items() if k not in s}) for s in segments]
    associated = associate_states(rows, states, mappings)
    for path, expected, schema in zip(paths[4:], (segments, mappings, associated),
                                      ('segments', 'actions', 'associated')):
        side = json.loads(path.read_text())
        if (side['schema'] != f'shadow/{schema}/1' or side['rows'] != expected or
                side['aligned_sha256'] != hashes['aligned.jsonl'] or
                side['states_sha256'] != hashes['states.jsonl']):
            raise ValueError(f'inconsistent {schema} report')
    if any(digest(p) != hashes[p.name] for p in paths):
        raise ValueError('input changed during validation')
    return associated, segments, report, meta, hashes


def partition(rows, seed=42, embargo=32):
    """Quarantine later duplicate occurrences: audit flags, not independent dHash proof."""
    if embargo < 32:
        raise ValueError('embargo must be at least 32 actions')
    groups = defaultdict(list)
    for r in rows:
        groups[r['session_id']].append(r)
    assignments = {}
    if len(groups) == 1:
        ordered = sorted(rows, key=lambda r:r['action_id'])
        n = len(ordered); a, b = int(n*.70), int(n*.85)
        for i,r in enumerate(ordered):
            part = 'train' if i < a else 'validation' if i < b else 'test'
            if a <= i < a+embargo or b <= i < b+embargo:
                part = 'embargo'
            assignments[r['sample_id']] = part
    else:
        keys = sorted(groups); random.Random(seed).shuffle(keys)
        n = len(keys); a = max(1,int(n*.70)); b = max(a+1,int(n*.85))
        if n >= 3: a = min(a,n-2); b = min(max(a+1,b),n-1)
        for i,key in enumerate(keys):
            for r in groups[key]:
                assignments[r['sample_id']] = 'train' if i<a else 'validation' if i<b else 'test'
    return assignments


def label_rows(rows, segments, seed=42):
    assignments = partition(rows, seed)
    segment_ids = {s['sample_id']:s['segment_id'] for s in segments}
    # A segment spanning a chronological boundary is excluded in its entirety.
    memberships = defaultdict(set)
    for sid, part in assignments.items():
        seg = segment_ids[sid]
        if seg is not None: memberships[seg].add(part)
    result = []
    for r in rows:
        sid = r['sample_id']; part = assignments[sid]; seg = segment_ids[sid]
        reason = None
        if part == 'embargo': reason = 'embargo'
        elif seg is not None and len(memberships[seg]) > 1: reason = 'boundary_segment'
        elif DUPLICATES.intersection(r['quality_flags']): reason = 'duplicate_quarantine'
        elif not r['eligible_action'] or r['focus_at_release'] is not True: reason = 'ambiguous_recording'
        elif not r['state_ref'] or r['screen_type'] in (None,'UNKNOWN'): reason = 'unknown_state'
        raw = [r['screen_type'],r['raw_key']] if reason is None and r['raw_key'] else None
        movement = bool(r['canonical_action'] and r['canonical_action'].startswith('MOVE_'))
        result.append({'sample_id':sid, 'split':part if reason is None else 'excluded',
                       'exclusion':reason, 'segment_id':seg, 'raw_target':raw,
                       'canonical_candidate':r['canonical_action'], 'adapter_target':None,
                       'duration_ms':r['duration_ms'] if raw and movement and r['eligible_duration'] else None,
                       'intent':'UNKNOWN', 'intent_source':None, 'confidence':None,
                       'evidence_ids':[sid], 'alternatives':[], 'annotation_source':'recorded_key_and_parser_candidate'})
    return result


def review_sample(rows, seed=42):
    strata = defaultdict(list)
    for r in rows:
        strata[(r['screen_type'],r['raw_key'],r['eligible_action'], 'weak_frame_timing' in r['quality_flags'])].append(r)
    rng = random.Random(seed)
    groups = [sorted(v,key=lambda r:r['sample_id']) for _,v in sorted(strata.items(),key=lambda x:str(x[0]))]
    for g in groups: rng.shuffle(g)
    chosen = []
    while groups and len(chosen) < max(200,len(strata)):
        for g in groups:
            if g: chosen.append(g.pop())
        groups = [g for g in groups if g]
    return [{'sample_id':r['sample_id'],'session_id':r['session_id'],'frame':r['frame'],
             'frame_sha256':r['frame_sha256'],'reviewer':None,'labels':None} for r in chosen]


def build(audit, extraction, out, seed=42, resume=False):
    rows, segments, audit_meta, meta, hashes = load_inputs(audit, extraction)
    if any(Path(out).resolve().is_relative_to(Path(p).resolve()) for p in (audit, extraction)):
        raise ValueError('output inside input')
    # Cache only deterministic labels, bound to validated inputs and source code.
    journal = Path(str(out)+'.journal.json')
    if journal.is_symlink():
        raise ValueError('unsafe stage journal')
    key = hashlib.sha256(canonical({'inputs':hashes,'seed':seed,
        'implementation':digest(Path(__file__))}).encode()).hexdigest()
    if resume and journal.exists() and not Path(out).exists():
        saved = json.loads(journal.read_text())
        if saved['key'] != key or saved['sha256'] != hashlib.sha256(canonical(saved['labels']).encode()).hexdigest():
            raise ValueError('stage journal mismatch')
        labels = saved['labels']
        if [r['sample_id'] for r in labels] != [r['sample_id'] for r in rows]:
            raise ValueError('stage journal sample mismatch')
    else:
        labels = label_rows(rows, segments, seed)
        if resume and not Path(out).exists():
            import os, tempfile
            journal.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w',dir=journal.parent,delete=False) as f:
                tmp = Path(f.name)
                f.write(canonical({'key':key,'labels':labels,'sha256':hashlib.sha256(canonical(labels).encode()).hexdigest()}))
                f.flush(); os.fsync(f.fileno())
            os.replace(tmp,journal)
    counts = Counter(r['split'] for r in labels)
    support = {p:dict(Counter(canonical(r['raw_target']) for r in labels if r['split']==p and r['raw_target'])) for p in PARTS}
    vocabulary = sorted(support['train'])
    files = {'samples.jsonl':jsonl(rows), 'labels.jsonl':jsonl(labels),
             'review_queue.jsonl':jsonl(review_sample(rows,seed))}
    split_ids = {p:[r['sample_id'] for r in labels if r['split']==p] for p in (*PARTS,'excluded')}
    manifest = {'schema':'shadow/dataset/1','seed':seed,'label_revision':1,
                'input_hashes':hashes,'raw_manifests':{s['session_id']:s['manifest'] for s in audit_meta['sessions']},
                'parser_sha256':meta['parser_sha256'],'parser_commit':None,'settings_evidence':None,
                'glyph_sha256':meta['adapter_glyph_seed_sha256'],'split_ids':split_ids,
                'counts':dict(counts),'class_support':support,'train_vocabulary':vocabulary,
                'missing_train_classes':{p:sorted(set(support[p])-set(vocabulary)) for p in PARTS},
                'sessions':len({r['session_id'] for r in rows}), 'embargo_actions':32,
                'duplicate_policy':'exclude all later audit-flagged duplicates; raw dHash not independently verified',
                'exploratory':True,'promotion_ready':False,'human_review_verified':False,
                'timing_quality':dict(Counter(f for r in rows for f in r['quality_flags'])),
                'output_hashes':{k:hashlib.sha256(v.encode()).hexdigest() for k,v in files.items()}}
    manifest['dataset_id']=hashlib.sha256(canonical(manifest).encode()).hexdigest()
    files['manifest.json']=canonical(manifest)+'\n'
    if resume and Path(out).exists():
        existing, _, _ = verify_dataset(out)
        if existing != manifest:
            raise ValueError('resume inputs or configuration differ')
    else:
        publish(out,files.items())
    return {'dataset_id':manifest['dataset_id'],'counts':dict(counts),'exploratory':True,
            'promotion_ready':False}


def verify_dataset(directory):
    """Verify a frozen revision-1 dataset and reproduce its labels without training."""
    root = Path(directory)
    manifest = json.loads((root/'manifest.json').read_text())
    body = dict(manifest)
    identity = body.pop('dataset_id')
    if body['schema'] != 'shadow/dataset/1' or hashlib.sha256(canonical(body).encode()).hexdigest() != identity:
        raise ValueError('dataset manifest identity mismatch')
    names = {'samples.jsonl', 'labels.jsonl', 'review_queue.jsonl'}
    if set(body['output_hashes']) != names:
        raise ValueError('unexpected dataset file inventory')
    for name in names:
        if digest(root/name) != body['output_hashes'][name]:
            raise ValueError('dataset payload mismatch: '+name)
    rows, labels, queue = ([json.loads(line) for line in (root/name).read_text().splitlines()]
                           for name in ('samples.jsonl','labels.jsonl','review_queue.jsonl'))
    ids = [r['sample_id'] for r in rows]
    if len(ids) != len(set(ids)) or ids != [r['sample_id'] for r in labels]:
        raise ValueError('sample identity mismatch')
    if any(r['split'] not in (*PARTS,'excluded') for r in labels):
        raise ValueError('invalid split')
    splits = {p:[r['sample_id'] for r in labels if r['split']==p] for p in (*PARTS,'excluded')}
    if splits != body['split_ids'] or dict(Counter(r['split'] for r in labels)) != body['counts']:
        raise ValueError('split membership mismatch')
    segments = [{'sample_id':r['sample_id'],'segment_id':r['segment_id']} for r in labels]
    if label_rows(rows, segments, body['seed']) != labels or review_sample(rows,body['seed']) != queue:
        raise ValueError('derived labels or review queue mismatch')
    support = {p:dict(Counter(canonical(r['raw_target']) for r in labels if r['split']==p and r['raw_target'])) for p in PARTS}
    if support != body['class_support'] or sorted(support['train']) != body['train_vocabulary']:
        raise ValueError('class support mismatch')
    hashes = defaultdict(set)
    for row,label in zip(rows,labels):
        if label['split'] in PARTS and row['frame_sha256']:
            hashes[row['frame_sha256']].add(label['split'])
    if any(len(parts)>1 for parts in hashes.values()):
        raise ValueError('exact duplicate crosses partitions')
    return manifest, rows, labels


def baseline(directory):
    """Validation only; previous action uses prior retained sample in same segment."""
    manifest, rows, labels = verify_dataset(directory)
    counts = Counter(canonical(r['raw_target']) for r in labels if r['split']=='train' and r['raw_target'])
    if not counts:
        raise ValueError('empty training targets')
    majority = min(counts, key=lambda k:(-counts[k],k))
    previous = {}
    scores = {'majority':0,'previous_action':0}
    support = 0; covered = 0
    pairs = sorted(zip(rows,labels),key=lambda pair:(pair[0]['session_id'],pair[0]['action_id']))
    for row,label in pairs:
        if label['split'] != 'validation' or not label['raw_target']:
            continue
        target = canonical(label['raw_target']); support += 1
        scores['majority'] += target == majority
        key = (row['session_id'],label['segment_id'])
        prior = previous.get(key) if label['segment_id'] is not None else None
        if prior is not None and prior[0]+1 == row['action_id']:
            covered += 1; scores['previous_action'] += target == prior[1]
        previous[key] = (row['action_id'],target)
    return {'dataset_id':manifest['dataset_id'],'partition':'validation','support':support,
            'majority_target':json.loads(majority),'correct':scores,'previous_action_covered':covered,
            'accuracy':{k:v/support if support else None for k,v in scores.items()},
            'previous_action_policy':'adjacent retained validation action in same non-null segment; otherwise abstain counted incorrect',
            'test_evaluated':False,'descriptive_only':True}


INTENTS = {'EXPLORE','DESCEND','LOOT','GEAR','RECOVER','ALTAR','UNKNOWN'}
SCREENS = {'GAMEPLAY','UNKNOWN','INVENTORY','MODAL','YES_NO_PROMPT','DEATH','PRESS_ANY_KEY'}


def review_annotations(directory, annotations=None, out=None):
    """Validate human judgments against frozen queue; never modify training labels."""
    manifest, rows, labels = verify_dataset(directory)
    queue = review_sample(rows, manifest['seed'])
    if annotations is None:
        return {'dataset_id':manifest['dataset_id'], 'queue':queue}
    if out is None:
        raise ValueError('review output required')
    root = Path(directory).resolve()
    if Path(out).resolve().is_relative_to(root):
        raise ValueError('review output must be outside frozen dataset')
    expected = {r['sample_id']:r for r in queue}
    by_id = {r['sample_id']:r for r in rows}
    records = []; seen = set(); votes = defaultdict(list)
    source_hash = digest(Path(annotations))
    for line in Path(annotations).read_text().splitlines():
        r = json.loads(line)
        if not isinstance(r,dict) or set(r) != {'sample_id','session_id','frame','frame_sha256','reviewer','labels'}:
            raise ValueError('invalid annotation fields')
        sid = r['sample_id']; q = expected.get(sid)
        if q is None or any(r[k]!=q[k] for k in ('session_id','frame','frame_sha256')):
            raise ValueError('annotation identity mismatch')
        reviewer = r['reviewer']
        if not isinstance(reviewer,str) or not reviewer.strip() or reviewer != reviewer.strip():
            raise ValueError('invalid reviewer')
        key = (sid,reviewer)
        if key in seen: raise ValueError('duplicate reviewer judgment')
        seen.add(key)
        fields = r['labels']
        if not isinstance(fields,dict) or not fields or not set(fields)<= {'screen_type','canonical_action','intent'}:
            raise ValueError('invalid label fields')
        for field,value in fields.items():
            if field=='screen_type' and value not in SCREENS | {None}:
                raise ValueError('invalid screen type')
            if field=='canonical_action' and value not in (None,by_id[sid]['canonical_action']):
                raise ValueError('only accept or reject recorded action candidate')
            if field=='intent':
                if not isinstance(value,dict) or set(value)!= {'value','confidence','evidence_ids','alternatives'}:
                    raise ValueError('invalid intent evidence')
                if value['value'] not in INTENTS or type(value['confidence']) not in (int,float) or not 0<=value['confidence']<=1:
                    raise ValueError('invalid intent or confidence')
                if value['evidence_ids'] != [sid] or not isinstance(value['alternatives'],list) or any(x not in INTENTS for x in value['alternatives']):
                    raise ValueError('intent evidence must reference reviewed sample')
                value = value['value']
            votes[(sid,field)].append(value)
        records.append(r)
    if digest(Path(annotations)) != source_hash: raise ValueError('annotations changed')
    stats = {}; conflicts = []
    for (sid,field), values in sorted(votes.items()):
        stat = stats.setdefault(field,dict(reviewed=0,double_labelled=0,unanimous=0,pairs=0,agreeing_pairs=0,parser_compared=0,parser_errors=0))
        stat['reviewed'] += 1
        if len(values)>1:
            stat['double_labelled'] += 1
            stat['unanimous'] += len(set(values))==1
            stat['pairs'] += len(values)*(len(values)-1)//2
            stat['agreeing_pairs'] += sum(n*(n-1)//2 for n in Counter(values).values())
            if len(set(values))>1: conflicts.append({'sample_id':sid,'field':field,'votes':values})
        if field in ('screen_type','canonical_action') and len(set(values))==1:
            stat['parser_compared'] += 1
            stat['parser_errors'] += values[0]!=by_id[sid][field]
    for stat in stats.values():
        stat['pairwise_agreement'] = stat['agreeing_pairs']/stat['pairs'] if stat['pairs'] else None
    report = {'schema':'shadow/review/1','dataset_id':manifest['dataset_id'],'annotations_sha256':source_hash,
              'queue_size':len(queue),'judgments':len(records),'reviewed_samples':len({r['sample_id'] for r in records}),
              'fields':stats,'conflicts':conflicts,'training_labels_modified':False,'certified':False}
    publish(out,[('annotations.jsonl',jsonl(records)),('review.json',canonical(report)+'\n')])
    return report


def reviewed_layer(directory, annotations, out):
    """Publish conservative human evidence; never change frozen split membership."""
    import tempfile
    manifest, rows, labels = verify_dataset(directory)
    root = Path(directory).resolve()
    if Path(out).resolve().is_relative_to(root):
        raise ValueError('output inside frozen dataset')
    with tempfile.TemporaryDirectory() as tmp:
        checked = Path(tmp)/'review'
        report = review_annotations(directory, annotations, checked)
        records = [json.loads(line) for line in (checked/'annotations.jsonl').read_text().splitlines()]
    votes = defaultdict(list)
    for record in records:
        votes[record['sample_id']].append(record)
    by_id = {r['sample_id']:r for r in rows}
    confusion = defaultdict(Counter)
    unsafe_segments = set()
    unsafe = set()
    for sid, records in votes.items():
        screens = {r['labels']['screen_type'] for r in records if 'screen_type' in r['labels']}
        predicted = by_id[sid]['screen_type']
        if len(screens)==1:
            confusion[str(next(iter(screens)))][str(predicted)] += 1
        if screens and screens != {predicted}:
            unsafe.add(sid)
    for label in labels:
        if label['sample_id'] in unsafe and label['segment_id'] is not None:
            unsafe_segments.add(label['segment_id'])
    result = []
    for label in labels:
        sid = label['sample_id']; records = votes.get(sid, [])
        screens = {r['labels']['screen_type'] for r in records if 'screen_type' in r['labels']}
        reasons = []
        if sid in unsafe: reasons.append('screen_disagreement_or_conflict')
        if label['segment_id'] in unsafe_segments: reasons.append('affected_segment')
        if any('canonical_action' in r['labels'] and r['labels']['canonical_action'] is None for r in records):
            reasons.append('action_rejected')
        # Reviewed test evidence is retained for audit only, never a training target.
        result.append({'sample_id':sid,'split':label['split'],
                       'human_screen':next(iter(screens)) if len(screens)==1 else None,
                       'screen_conflict':len(screens)>1,'annotations':records,
                       'quarantine_reasons':reasons,
                       'raw_target':None if reasons else label['raw_target'],
                       'duration_ms':None if reasons else label['duration_ms'],
                       'adapter_target':None,'intent_target':None,
                       'segment_id':None if reasons else label['segment_id']})
    data = jsonl(result)
    summary = {'schema':'shadow/review-layer/1','dataset_id':manifest['dataset_id'],
               'annotations_sha256':report['annotations_sha256'], 'review':report,
               'confusion_human_by_parser':dict(confusion), 'rows':len(result),
               'screen_disagreements_or_conflicts':len(unsafe),
               'affected_segments':len(unsafe_segments),
               'quarantined':sum(bool(r['quarantine_reasons']) for r in result),
               'retained_raw_targets':dict(Counter(r['split'] for r in result if r['raw_target'] is not None)),
               'labels_sha256':hashlib.sha256(data.encode()).hexdigest(),
               'test_evaluated':False,'intent_policy':'evidence only; no automatic target'}
    publish(out,[('reviewed_labels.jsonl',data),('manifest.json',canonical(summary)+'\n')])
    return summary


def adapter_mapping(source):
    """Read literal adapter declarations without importing or executing game code."""
    import ast
    path = Path(source)
    tree = ast.parse(path.read_text())
    maps = [n.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Attribute) and t.attr == 'action_map' for t in n.targets)]
    if len(maps) != 1:
        raise ValueError('expected one literal adapter action_map')
    mapping = ast.literal_eval(maps[0])
    if not isinstance(mapping, dict) or set(mapping) != set(range(len(mapping))) or any(type(v) is not str for v in mapping.values()) or len(set(mapping.values())) != len(mapping):
        raise ValueError('invalid adapter action map')
    return mapping


def recover(directory, annotations, duplicates, adapter, out):
    """Publish a training-only recovery layer; never rewrite frozen evaluation labels."""
    import tempfile
    from .duplicates import groups
    manifest, rows, labels = verify_dataset(directory)
    inputs = [Path(directory), Path(annotations), Path(duplicates), Path(adapter)]
    dest = Path(out).resolve()
    if any(dest.is_relative_to(p.resolve()) for p in inputs):
        raise ValueError('output inside input')
    hashes = {str(i):digest(p) for i,p in enumerate(inputs) if i}
    report = json.loads(inputs[2].read_text())
    dr = report['rows']
    ids = [r['sample_id'] for r in rows]
    if report['dataset_id'] != manifest['dataset_id'] or report['frames'] != len(rows) or [r['sample_id'] for r in dr] != ids:
        raise ValueError('duplicate report identity mismatch')
    if any(not isinstance(r['dhash'],str) or len(r['dhash'])!=16 or any(c not in '0123456789abcdef' for c in r['dhash']) for r in dr):
        raise ValueError('invalid dHash')
    components = groups([(r['frame_sha256'],d['dhash']) for r,d in zip(rows,dr)])
    assignments = partition(rows,manifest['seed'])
    memberships = defaultdict(set)
    for sid,g in zip(ids,components): memberships[g].add(assignments[sid])
    candidates = []
    for r,l,d,g in zip(rows,labels,dr,components):
        parts = sorted(memberships[g]); candidate = l['exclusion']=='duplicate_quarantine' and len(parts)==1
        if (d['group'],d['partitions'],d['cross_boundary'],d['recovery_candidate']) != (ids[g],parts,len(parts)>1,candidate):
            raise ValueError('duplicate group mismatch')
        candidates.append(candidate)
    if (report['groups'],report['cross_boundary_groups'],report['recovery_candidates']) != (len(memberships),sum(len(p)>1 for p in memberships.values()),sum(candidates)):
        raise ValueError('duplicate summary mismatch')
    mapping = adapter_mapping(adapter)
    reverse = {v:k for k,v in mapping.items()}
    names = {'MOVE_N':'UP','MOVE_S':'DOWN','MOVE_W':'LEFT','MOVE_E':'RIGHT','PICKUP':'PICKUP','INVENTORY':'OPEN_INV'}
    with tempfile.TemporaryDirectory() as tmp:
        reviewed_layer(directory,annotations,Path(tmp)/'review')
        reviewed = [json.loads(s) for s in (Path(tmp)/'review'/'reviewed_labels.jsonl').read_text().splitlines()]
    clean = [dict(r,quality_flags=[f for f in r['quality_flags'] if f not in DUPLICATES]) for r in rows]
    potential = label_rows(clean,labels,manifest['seed'])
    result=[]; recovered=removed=0
    for r,l,h,p,g,candidate in zip(rows,labels,reviewed,potential,components,candidates):
        item=dict(h,duplicate_group=ids[g],recovered=False,adapter_candidate_id=None)
        if l['split']=='train' and memberships[g]!={'train'}:
            item.update(raw_target=None,duration_ms=None)
            item['quarantine_reasons']=h['quarantine_reasons']+['cross_partition_duplicate']; removed+=bool(h['raw_target'])
        if candidate and p['split']=='train' and p['raw_target'] and not h['quarantine_reasons']:
            item.update(split='train',raw_target=p['raw_target'],duration_ms=p['duration_ms'],recovered=True); recovered+=1
        if item['split']=='train' and item['raw_target']:
            item['adapter_candidate_id']=reverse.get(names.get(r['canonical_action']))
        result.append(item)
    if any(digest(p)!=hashes[str(i)] for i,p in enumerate(inputs) if i):
        raise ValueError('input changed during recovery')
    data=jsonl(result)
    summary={'schema':'shadow/recovery-layer/1','dataset_id':manifest['dataset_id'],'input_hashes':hashes,'adapter_map':mapping,'adapter_commit':None,'adapter_policy':'source literal verified; historical profile and runtime semantics unverified; candidates only', 'recovered':recovered,'removed_cross_partition_train':removed,'retained_raw_targets':dict(Counter(r['split'] for r in result if r['raw_target'])), 'adapter_candidates':sum(r['adapter_candidate_id'] is not None for r in result),'labels_sha256':hashlib.sha256(data.encode()).hexdigest(),'test_evaluated':False,'promotion_ready':False,'duplicate_evidence':'operator report; group recomputed, raw images not independently checked'}
    publish(dest,[('recovered_labels.jsonl',data),('manifest.json',canonical(summary)+'\n')]); return summary


def acceptance(directory, recovery, review, adapter, features, evaluation=None, runtime=None, wrapper=None, policy=None, hierarchy=None):
    """Read-only S3 gate; never evaluate model predictions on the frozen test set."""
    import ast
    manifest, rows, labels = verify_dataset(directory)
    recovery, review = Path(recovery), Path(review)
    rm = json.loads((recovery/'manifest.json').read_text())
    hm = json.loads((review/'manifest.json').read_text())
    for m, p in ((rm,recovery/'recovered_labels.jsonl'),(hm,review/'reviewed_labels.jsonl')):
        if m['dataset_id'] != manifest['dataset_id'] or digest(p) != m['labels_sha256']:
            raise ValueError('layer identity or hash mismatch')
    rr = [json.loads(x) for x in (recovery/'recovered_labels.jsonl').read_text().splitlines()]
    hr = [json.loads(x) for x in (review/'reviewed_labels.jsonl').read_text().splitlines()]
    ids = [r['sample_id'] for r in rows]
    if any([r['sample_id'] for r in layer] != ids for layer in (rr,hr)):
        raise ValueError('layer sample identity mismatch')
    mapping = adapter_mapping(adapter)
    if digest(Path(adapter)) != rm['input_hashes']['3'] or {str(k):v for k,v in mapping.items()} != rm['adapter_map']:
        raise ValueError('adapter source mismatch')
    constants = {}
    for node in ast.parse(Path(features).read_text()).body:
        if isinstance(node,ast.Assign):
            for target in node.targets:
                if isinstance(target,ast.Name) and target.id == 'PLANES':
                    constants['PLANES'] = ast.literal_eval(node.value)
            if [getattr(t,'id',None) for t in node.targets] == [None] and isinstance(node.targets[0],ast.Tuple):
                names = [getattr(t,'id',None) for t in node.targets[0].elts]
                if names == ['MAP_H','MAP_W']:
                    constants.update(zip(names,ast.literal_eval(node.value)))
    planes = constants['PLANES']
    shape = [len(planes),constants['MAP_H'],constants['MAP_W']]
    revision_id = None
    if evaluation is not None:
        ep = Path(evaluation)
        em = json.loads((ep/'manifest.json').read_text())
        removed = remove_evaluation_overlap(rr)
        data = jsonl(rr)
        expected = {'schema':'shadow/evaluation-revision/1','dataset_id':manifest['dataset_id'],
                    'recovery_sha256':rm['labels_sha256'],'labels_sha256':hashlib.sha256(data.encode()).hexdigest(),
                    'removed_validation':removed,'retained':dict(Counter(x['split'] for x in rr if x['raw_target'] is not None)),
                    'promotion_ready':False,'test_evaluated':False}
        expected['revision_id'] = hashlib.sha256(canonical(expected).encode()).hexdigest()
        if em != expected or (ep/'evaluation_labels.jsonl').read_bytes() != data.encode():
            raise ValueError('evaluation revision mismatch')
        revision_id = em['revision_id']
    evidence = None
    if any(x is not None for x in (runtime,wrapper,policy,hierarchy)):
        if not all(x is not None for x in (runtime,wrapper,policy,hierarchy)):
            raise ValueError('runtime evidence requires all three additional source files')
        evidence = runtime_evidence(runtime, adapter, features, wrapper, policy, hierarchy)
    support = {p:Counter() for p in PARTS}; groups_by = {p:set() for p in PARTS}
    masks = {p:Counter() for p in PARTS}; timing = {p:Counter() for p in PARTS}
    for row, item, human in zip(rows,rr,hr):
        p = item['split']
        if human['split'] in ('validation','test') and not (evaluation is not None and human['split']=='validation' and 'validation_test_duplicate' in item['quarantine_reasons']) and any(item[k]!=human[k] for k in ('split','raw_target','duration_ms','adapter_target','intent_target')):
            raise ValueError('frozen evaluation target changed')
        if p not in PARTS or item['raw_target'] is None: continue
        if item['quarantine_reasons']: raise ValueError('quarantined target retained')
        support[p][canonical(item['raw_target'])]+=1
        groups_by[p].add(item['duplicate_group'])
        masks[p]['raw']+=1
        for k in ('duration_ms','adapter_target','intent_target','adapter_candidate_id'):
            masks[p][k]+=item[k] is not None
        timing[p]['weak' if 'weak_frame_timing' in row['quality_flags'] else 'preferred']+=1
    overlaps = {a+'_'+b:len(groups_by[a]&groups_by[b]) for i,a in enumerate(PARTS) for b in PARTS[i+1:]}
    screen = hm['review']['fields']['screen_type']; n=screen['parser_compared']; accuracy=(n-screen['parser_errors'])/n if n else None
    sessions=len({r['session_id'] for r in rows})
    blockers=['runtime feature/action compatibility unverified','historical control profile unverified','reviewed action mapping accuracy unavailable']
    if sessions<3: blockers.append('insufficient independent sessions')
    if any(overlaps.values()): blockers.append('cross-partition duplicate groups')
    if accuracy is None or accuracy<.95: blockers.append('screen accuracy below proposed gate or unavailable')
    if evidence: blockers.remove('runtime feature/action compatibility unverified')
    blockers.extend(['live adapter behavior unverified','legal-action mask unavailable','historical scalar reconstruction unverified'])
    exploratory = bool(revision_id and evidence and not any(overlaps.values()) and masks['train']['raw'] and masks['validation']['raw'])
    return {'evaluation_revision_id':revision_id,'runtime_evidence':evidence,'exploratory_raw_training_eligible':exploratory,'dataset_id':manifest['dataset_id'],'adapter_map':mapping,'static_map_shape':shape,'feature_source_sha256':digest(Path(features)), 'runtime_shape_verified':bool(evidence),'scalar_shape':[48] if evidence else None,'sessions':sessions,'screen_accuracy':accuracy,'support':support,'target_masks':masks,'timing':timing,'independent_groups':{p:len(g) for p,g in groups_by.items()},'overlap_groups':overlaps,'blockers':blockers,'promotion_ready':False,'test_evaluated':False}


def evaluation_revision(directory, recovery, out):
    """Preserve test targets; remove validation targets sharing a test group."""
    manifest, rows, _ = verify_dataset(directory)
    recovery = Path(recovery)
    m = json.loads((recovery/'manifest.json').read_text())
    p = recovery/'recovered_labels.jsonl'
    if m['dataset_id'] != manifest['dataset_id'] or digest(p) != m['labels_sha256']:
        raise ValueError('recovery identity or hash mismatch')
    labels = [json.loads(line) for line in p.read_text().splitlines()]
    if [x['sample_id'] for x in labels] != [x['sample_id'] for x in rows]:
        raise ValueError('recovery sample mismatch')
    removed = remove_evaluation_overlap(labels)
    data = jsonl(labels)
    report = {'schema':'shadow/evaluation-revision/1','dataset_id':manifest['dataset_id'],
              'recovery_sha256':m['labels_sha256'],'labels_sha256':hashlib.sha256(data.encode()).hexdigest(),
              'removed_validation':removed,'retained':dict(Counter(x['split'] for x in labels if x['raw_target'] is not None)),
              'promotion_ready':False,'test_evaluated':False}
    report['revision_id'] = hashlib.sha256(canonical(report).encode()).hexdigest()
    publish(out,[('evaluation_labels.jsonl',data),('manifest.json',canonical(report))])
    return report


def remove_evaluation_overlap(labels):
    groups = {p:{x['duplicate_group'] for x in labels if x['split']==p and x['raw_target'] is not None} for p in PARTS}
    if None in set.union(*groups.values()) or groups['train'] & (groups['validation'] | groups['test']):
        raise ValueError('missing group or training leakage')
    removed = 0
    for x in labels:
        if x['split']=='validation' and x['raw_target'] is not None and x['duplicate_group'] in groups['test']:
            for key in ('raw_target','duration_ms','adapter_target','intent_target','adapter_candidate_id'):
                x[key] = None
            x['quarantine_reasons'].append('validation_test_duplicate')
            removed += 1
    return removed


def probe_map(features, adapter):
    """Execute only the trusted pure feature module, never the game environment."""
    import importlib.util
    import numpy as np
    path = Path(features)
    before = digest(path)
    spec = importlib.util.spec_from_file_location('shadow_probe_features', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    grid = [['.']*27 for _ in range(12)]
    grid[6][13] = '@'
    grid[0][0] = '?'
    result = module.map_planes(grid)
    if (result.shape != (16,12,27) or result.dtype != np.float32 or
        not np.isin(result,[0,1]).all() or result[module.PLANES.index('player'),6,13]!=1 or
        result[module.PLANES.index('unknown'),0,0]!=1 or digest(path)!=before):
        raise ValueError('map runtime contract mismatch')
    return {'map_runtime_verified':True,'map_shape':list(result.shape),'dtype':str(result.dtype),
            'planes':module.PLANES,'feature_sha256':before,'adapter_sha256':digest(Path(adapter)),
            'static_action_count':len(adapter_mapping(adapter)), 'action_runtime_verified':False,
            'scalar_runtime_verified':False,'extractor_runtime_verified':False,'legal_mask_verified':False,
            'game_launched':False,'promotion_ready':False}


def runtime_evidence(report, adapter, features, wrapper, policy, hierarchy):
    """Bind the operator's synthetic probe report to the exact supplied source bytes."""
    import re
    lines = Path(report).read_text().splitlines()
    revision = lines[lines.index('===== SOURCE REVISION =====')+1] if '===== SOURCE REVISION =====' in lines else ''
    if not re.fullmatch(r'[0-9a-f]{64}', revision):
        raise ValueError('missing SHA256 Git revision')
    paths = {'gym_wrapper.py':wrapper,'roguebot/core/features.py':features,
             'roguebot/core/policy.py':policy,'roguebot/core/hierarchy.py':hierarchy,
             'roguebot/adapters/monster_lily_env.py':adapter}
    hashes = {name:digest(Path(path)) for name,path in paths.items()}
    for name, value in hashes.items():
        if [line for line in lines if line.startswith(name+' ')] != [name+' '+value]:
            raise ValueError('runtime source hash mismatch: '+name)
    required = ['Action space: Discrete(13)','Map shape: (16, 12, 27)','Map dtype: float32',
                'Vector shape: (48,)','Vector dtype: float32','Map finite: True','Vector finite: True',
                'Observation valid: True','All 13 action encodings passed','Manager observation: (23,)',
                'Manager goals: 6','Map retention: PASS','Callable action_masks: False',
                'SYNTHETIC RUNTIME COMPATIBILITY: PASS']
    required += [f'Batch: {n} Output: ({n}, 192) Finite: True' for n in (1,4,16)]
    required += [name+' '+str([float(i==j) for i in range(6)]) for j,name in enumerate(('EXPLORE','DESCEND','LOOT','GEAR','RECOVER','ALTAR'))]
    if any(lines.count(line)!=1 for line in required) or lines[-1]!='SYNTHETIC RUNTIME COMPATIBILITY: PASS':
        raise ValueError('incomplete or inconsistent synthetic runtime report')
    return {'kind':'operator_report_source_bound','revision':revision,'source_sha256':hashes,
            'report_sha256':digest(Path(report)),'worker_vector':48,'manager_vector':23,
            'extractor_output':192,'synthetic_actions':13,'live_verified':False,'legal_mask_verified':False}


def historical_layer(directory, recovery, evaluation, states, out):
    """Publish train/validation features only, with immutable source bindings."""
    import tempfile
    from .observation import historical_observation
    from .adapter import historical_candidate
    manifest, samples, _ = verify_dataset(directory)
    evaluation, states = Path(evaluation), Path(states)
    with tempfile.TemporaryDirectory() as tmp:
        expected = Path(tmp)/'revision'
        revision = evaluation_revision(directory,recovery,expected)
        for name in ('manifest.json','evaluation_labels.jsonl'):
            if (expected/name).read_bytes() != (evaluation/name).read_bytes():
                raise ValueError('evaluation revision mismatch')
    if digest(states)!=manifest['input_hashes']['states.jsonl']:
        raise ValueError('states hash mismatch')
    records = [json.loads(s) for s in states.read_text().splitlines()]
    labels = [json.loads(s) for s in (evaluation/'evaluation_labels.jsonl').read_text().splitlines()]
    result=[]
    for sample,label in zip(samples,labels):
        if label['split'] not in ('train','validation') or not label['raw_target']:
            continue
        ref=sample['state_ref']
        if not isinstance(ref,str) or not ref.startswith('states.jsonl#'):
            raise ValueError('missing state reference')
        index=int(ref.split('#')[1])
        if not 0<=index<len(records): raise ValueError('invalid state reference')
        record=records[index]; e=record['evidence']
        if any(e[k]!=sample[k] for k in ('session_id','frame','frame_sha256','screen_type')):
            raise ValueError('state identity mismatch')
        obs=historical_observation(record)
        result.append({'sample_id':sample['sample_id'],'split':label['split'],
            'map_available':obs['map_available'],'map':obs['map'].astype('uint8').tolist(),
            'vec':obs['vec'].tolist(),'valid':obs['valid'].tolist(),
            'adapter_candidate_id':historical_candidate(sample,label),'adapter_target':None})
    data=jsonl(result)
    report={'schema':'shadow/historical/1','dataset_id':manifest['dataset_id'],
        'revision_id':revision['revision_id'],'states_sha256':digest(states),
        'source_hashes':{n:digest(Path(__file__).parent/n) for n in ('dataset.py','observation.py','adapter.py')},
        'features_sha256':hashlib.sha256(data.encode()).hexdigest(),
        'counts':dict(Counter(r['split'] for r in result)),
        'map_available':dict(Counter(r['split'] for r in result if r['map_available'])),
        'candidate_support':dict(Counter(str(r['adapter_candidate_id']) for r in result if r['adapter_candidate_id'] is not None)),
        'test_evaluated':False,'promotion_ready':False}
    publish(out,[('features.jsonl',data),('manifest.json',canonical(report)+'\n')])
    return report


def verify_historical(directory, recovery, evaluation, states, historical):
    """Rebuild from pinned inputs; reject any difference, including source drift."""
    import tempfile
    historical = Path(historical)
    with tempfile.TemporaryDirectory() as tmp:
        expected = Path(tmp)/'historical'
        report = historical_layer(directory, recovery, evaluation, states, expected)
        for name in ('manifest.json', 'features.jsonl'):
            if (historical/name).read_bytes() != (expected/name).read_bytes():
                raise ValueError('historical layer mismatch: '+name)
    return dict(report, historical_verified=True, promotion_ready=False)


def training_inputs(directory, recovery, evaluation, states, historical):
    """Verified train/validation arrays; fit vocabulary and scaling on train only."""
    import numpy as np
    report = verify_historical(directory,recovery,evaluation,states,historical)
    rows = [json.loads(s) for s in (Path(historical)/'features.jsonl').read_text().splitlines()]
    labels = {r['sample_id']:r for r in map(json.loads,(Path(evaluation)/'evaluation_labels.jsonl').read_text().splitlines()) if r['split'] in ('train','validation') and r['raw_target']}
    if len(rows)!=len(labels) or len({r['sample_id'] for r in rows})!=len(rows):
        raise ValueError('historical label cardinality mismatch')
    train = [r for r in rows if r['split']=='train']
    vocab = sorted({tuple(labels[r['sample_id']]['raw_target']) for r in train})
    x=np.asarray([r['vec'] for r in train],dtype=np.float64)
    mask=np.asarray([r['valid'] for r in train],dtype=bool)
    count=mask.sum(0); mean=np.divide((x*mask).sum(0),count,out=np.zeros(52),where=count>0)
    std=np.sqrt(np.divide((((x-mean)*mask)**2).sum(0),count,out=np.zeros(52),where=count>0))
    std[std<1e-8]=1
    parts={}
    for part in ('train','validation'):
        selected=[r for r in rows if r['split']==part]
        v=np.asarray([r['vec'] for r in selected],dtype=np.float32)
        m=np.asarray([r['valid'] for r in selected],dtype=bool)
        targets=[tuple(labels[r['sample_id']]['raw_target']) for r in selected]
        parts[part]={'ids':[r['sample_id'] for r in selected], 'vec':np.where(m,(v-mean)/std,0).astype('float32'), 'valid':m, 'map':np.asarray([r['map'] for r in selected],dtype=np.uint8), 'map_available':np.asarray([r['map_available'] for r in selected],dtype=bool), 'target':np.asarray([vocab.index(t) if t in vocab else -1 for t in targets],dtype=np.int64)}
    return {'report':report,'vocab':vocab,'mean':mean,'std':std,'count':count,'parts':parts}


def batch_indices(size, batch_size, seed, epoch=0):
    if size<0 or batch_size<1 or epoch<0: raise ValueError('invalid batch configuration')
    indices=list(range(size)); random.Random(f'{seed}:{epoch}').shuffle(indices)
    return [indices[i:i+batch_size] for i in range(0,size,batch_size)]
