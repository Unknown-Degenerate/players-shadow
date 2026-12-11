from collections import Counter, defaultdict
import json
from pathlib import Path
from .ingest import discover, safe, digest, records, frame_info
from .align import align, integer, eligibility
from .raw_schema import errors as raw_errors
from .duplicates import DuplicateIndex
from .publish import publish


def audit_session(root, global_seen=None):
    if global_seen is None: global_seen = {}
    issues=Counter(); invalid_ids=set(); raw_findings=[]; events=defaultdict(lambda: defaultdict(list)); frames={}; manifest={}
    try:
        log=safe(root,'actions.jsonl'); manifest['actions.jsonl']=digest(log)
        for n,obj,error in records(log):
            if error: issues[error]+=1; continue
            aid=obj.get('action_id'); event=obj.get('event')
            bad=raw_errors(obj)
            if bad:
                issues['invalid_raw_event']+=1; raw_findings.append({'line':n,'fields':bad})
                if integer(aid) and aid: invalid_ids.add(aid)
            if not integer(aid) or aid==0: issues['invalid_action_id']+=1; continue
            if event not in ('press','release','incomplete'): issues['unknown_event']+=1; continue
            events[aid][event].append(obj)
    except (OSError,ValueError): issues['missing_or_unsafe_log']+=1
    try:
        for path in sorted(safe(root,'frames').iterdir()):
            if path.suffix.lower()!='.png': continue
            rel=path.relative_to(root).as_posix()
            try: frames[rel]=frame_info(safe(root,rel))
            except ValueError: frames[rel]={'error':'unsafe_path'}
            if frames[rel].get('sha256'): manifest[rel]=frames[rel]['sha256']
            if frames[rel].get('error'): issues[frames[rel]['error']]+=1
    except (OSError,ValueError): issues['missing_or_unsafe_frames_directory']+=1
    rows=[align(root.name,aid,e,frames) for aid,e in sorted(events.items())]
    for row in rows:
        if row['action_id'] in invalid_ids: row['quality_flags'].append('invalid_raw_event')
    referenced=set()
    for e in events.values():
        for p in e.get('press',[]):
            f=p.get('frame')
            if isinstance(f,str):
                referenced.add(f)
                try: safe(root,f)
                except ValueError: issues['unsafe_frame_reference']+=1
    issues['orphan_frames']=len(set(frames)-referenced)
    issues['id_gaps']=sum(max(0,b-a-1) for a,b in zip(sorted(events),sorted(events)[1:]))
    seen={}; local_index=DuplicateIndex(); global_index=global_seen if isinstance(global_seen,DuplicateIndex) else DuplicateIndex(global_seen.items()); previous=None; active=[]; last_key={}
    for row in sorted(rows,key=lambda r:r['press_ns'] if integer(r['press_ns']) else -1):
        t=row['press_ns']; u=row['release_ns']; flags=row['quality_flags']
        if integer(t):
            active=[a for a in active if a['release_ns']>t]
            if active:
                flags.append('overlapping_action')
                for a in active:
                    if 'overlapping_action' not in a['quality_flags']: a['quality_flags'].append('overlapping_action')
            if integer(u) and u>=t: active.append(row)
            if previous is not None and t-previous>5e9: flags.append('gap_before')
            if previous is not None and t == previous: flags.append('equal_press_timestamp')
            previous=t
            key=row['raw_key']; prior=last_key.get(key)
            if key and prior and integer(prior['release_ns']) and 0 <= t-prior['release_ns'] <= 5_000_000:
                if 'suspected_os_repeat' not in flags: flags.append('suspected_os_repeat')
                if 'suspected_os_repeat' not in prior['quality_flags']: prior['quality_flags'].append('suspected_os_repeat')
            if key: last_key[key]=row
        h=row['frame_sha256']; info=frames.get(row['frame'],{}) if isinstance(row['frame'],str) else {}; dh=info.get('dhash')
        if h and h in seen: flags.append('exact_duplicate_frame')
        elif dh and local_index.near(dh): flags.append('near_duplicate_frame')
        if h and h in global_index.exact: flags.append('cross_session_exact_duplicate')
        elif dh and global_index.near(dh): flags.append('cross_session_near_duplicate')
        if h: seen[h]=dh; local_index.add(h,dh)
    if isinstance(global_seen,DuplicateIndex):
        for h,dh in seen.items(): global_seen.add(h,dh)
    else: global_seen.update(seen)
    for row in rows: eligibility(row)
    return {'session_id':root.name,'png_count':len(frames),'press_records':sum(len(e.get('press',[])) for e in events.values()),'release_records':sum(len(e.get('release',[])) for e in events.values()),'issues':dict(issues),'raw_schema_findings':raw_findings,'flags':dict(Counter(f for r in rows for f in r['quality_flags'])),'keys':dict(Counter(r['raw_key'] if isinstance(r['raw_key'],str) else '<unknown>' for r in rows)),'screens':{'unknown':len(rows)},'eligible_action':sum(r['eligible_action'] for r in rows),'eligible_duration':sum(r['eligible_duration'] for r in rows),'manifest':manifest},rows


def run(root,out):
    root=Path(root).resolve(); out=Path(out).resolve()
    if out.is_relative_to(root): raise ValueError('output must be outside recordings')
    sessions=discover(root)
    if not sessions: raise ValueError('no sessions discovered')
    if out.exists(): raise ValueError("output already exists; choose a fresh directory")
    summaries=[]; rows=[]; global_seen=DuplicateIndex()
    for session in sessions:
        s,r=audit_session(session, global_seen); summaries.append(s); rows.extend(r)
    from .schema import validate_rows
    validate_rows(rows)
    report={'schema_version':'shadow/audit/1','sessions':summaries,'rows':len(rows),'screen_classification':'not implemented until S2', 'validation_failed':any(s['issues'].get(k,0) for s in summaries for k in ('invalid_raw_event','malformed_record','unsafe_frame_reference','missing_or_unsafe_log','missing_or_unsafe_frames_directory','invalid_action_id','unknown_event','unsafe_path','corrupt_frame','oversize_frame','invalid_frame_format_or_size')) or any(set(r['quality_flags']) & {'duplicate_press','duplicate_release','missing_press','missing_or_unsafe_frame','invalid_frame_timing','invalid_duration','duration_mismatch','invalid_key','invalid_repeat_count','corrupt_frame','unsafe_path','oversize_frame','invalid_frame_format_or_size'} for r in rows)}
    publish(out, [('audit.json',json.dumps(report,indent=2,sort_keys=True)),('aligned.jsonl',''.join(json.dumps(r,allow_nan=False)+'\n' for r in rows)),('audit.md','# Recording audit\n\n'+ '\n'.join(f"- {s['session_id']}: {s['png_count']} PNGs, {s['press_records']} presses, {s['release_records']} releases; {s['eligible_action']} raw action candidates, {s['eligible_duration']} duration candidates.\n  Flags: {s['flags']}\n  Issues: {s['issues']}" for s in summaries)+'\n\nScreen types unknown; no training labels generated.\n')])
    return report
