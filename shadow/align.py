import math


def integer(v):
    return type(v) is int and 0 <= v <= 2**63-1


def align(session, aid, events, frames):
    p = events.get('press', [])
    r = events.get('release', [])
    flags = ['legacy_timing_unverified']
    if len(p)!=1: flags.append('missing_press' if not p else 'duplicate_press')
    if len(r)!=1: flags.append('missing_release' if not r else 'duplicate_release')
    if events.get('incomplete'): flags.append('incomplete')
    p = p[0] if len(p)==1 else {}
    r = r[0] if len(r)==1 else {}
    frame = p.get('frame')
    info = frames.get(frame, {}) if isinstance(frame,str) else {}
    if not info or info.get('error'): flags.append(info.get('error') or 'missing_or_unsafe_frame')
    f,t,u = p.get('frame_ns'),p.get('press_ns'),r.get('release_ns')
    age = (t-f)/1e6 if integer(f) and integer(t) else None
    duration = (u-t)/1e6 if integer(u) and integer(t) else None
    if age is None or not 0<=age<=250: flags.append('invalid_frame_timing')
    elif age>100: flags.append('weak_frame_timing')
    if r:
        logged = r.get('duration_ms')
        if duration is None or duration<0: flags.append('invalid_duration')
        elif type(logged) not in (int,float) or not abs(logged)<=1e15 or abs(logged-duration)>1: flags.append('duration_mismatch')
        if duration is not None and duration>60000: flags.append('implausible_duration')
        if r.get('focus_at_release') is not True: flags.append('focus_failure_or_unknown')
    repeat = r.get('repeat_events')
    if r and not integer(repeat): flags.append('invalid_repeat_count')
    elif repeat: flags.append('repeat_events')
    if p.get('held_keys') != []: flags.append('held_keys_or_unknown')
    if not isinstance(p.get('key'),str) or not p.get('key'): flags.append('invalid_key')
    # Invalid source values remain in raw logs; normalized fields are null.
    f,t,u = (v if integer(v) else None for v in (f,t,u))
    frame = frame if isinstance(frame,str) else None
    repeat = repeat if integer(repeat) else None
    key = p.get('key') if isinstance(p.get('key'),str) else None
    held = p.get('held_keys')
    held = held if isinstance(held,list) and all(isinstance(k,str) for k in held) else None
    focus = r.get('focus_at_release')
    focus = focus if type(focus) is bool else None
    row = dict(schema_version='shadow/2', sample_id=f'{session}:{aid}',session_id=session,action_id=aid,frame=frame,frame_sha256=info.get('sha256'),frame_ns=f,press_ns=t,release_ns=u,age_ms=age,duration_ms=duration,repeat_events=repeat,raw_key=key,held_keys=held,focus_at_release=focus,quality_flags=flags,eligible_transition=False)
    row.update(dict.fromkeys(['state_ref','screen_type','canonical_action','adapter_action_id','action_context','intent','intent_source','successor_id','reward','terminated','content_hash']))
    eligibility(row)
    return row


def eligibility(row):
    allowed={'legacy_timing_unverified','weak_frame_timing','missing_release','exact_duplicate_frame','near_duplicate_frame','gap_before','cross_session_exact_duplicate','cross_session_near_duplicate'}
    row['eligible_action']=not (set(row['quality_flags'])-allowed)
    row['eligible_duration']=row['eligible_action'] and row['duration_ms'] is not None and 'missing_release' not in row['quality_flags']
