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


def segment(rows, states):
    """Conservative segmentation sidecar; never modify audited rows or labels."""
    index = {}
    for item in states:
        e = item['evidence']
        key = (e['session_id'], e['frame'], e['frame_sha256'])
        if key in index:
            raise ValueError('duplicate extracted frame identity')
        index[key] = e['screen_type']
    result = []
    seen = set()
    previous = None
    active = None
    for row in sorted(rows, key=lambda r: (r['session_id'], r['action_id'])):
        sid = row['sample_id']
        if sid in seen:
            raise ValueError('duplicate sample identity')
        seen.add(sid)
        key = (row['session_id'], row['frame'], row['frame_sha256'])
        screen = index.get(key) if row['frame_sha256'] else None
        t = row['press_ns']
        flags = set(row['quality_flags'])
        reason = None
        if screen != 'GAMEPLAY':
            reason = 'missing_state' if screen is None else 'non_gameplay'
        elif row['focus_at_release'] is not True:
            reason = 'focus_unverified'
        elif not integer(t) or not row['eligible_action'] or not row['eligible_duration']:
            reason = 'ambiguous_action'
        if reason:
            active = None
        else:
            if previous is None or previous['session_id'] != row['session_id']:
                active = None
                reason = 'session_start'
            elif (not integer(previous['press_ns']) or t <= previous['press_ns']
                  or t - previous['press_ns'] > 5_000_000_000
                  or row['action_id'] != previous['action_id'] + 1
                  or 'gap_before' in flags):
                active = None
                reason = 'recording_discontinuity'
            if active is None:
                active = sid
                reason = reason or 'after_interruption'
        result.append({'sample_id': sid, 'segment_id': active,
                       'screen_type': screen, 'boundary_reason': reason})
        previous = row
    return result


def segment_reports(audit, extraction, out, *, actions=False, associate=False):
    """Write a new sidecar in an existing report directory, without overwrites."""
    import json
    import os
    import tempfile
    from pathlib import Path
    from .ingest import digest
    a = Path(audit) / 'aligned.jsonl'
    e = Path(extraction) / 'states.jsonl'
    dest = Path(out)
    if dest.exists() or dest.is_symlink():
        raise ValueError('segmentation output already exists')
    hashes = [digest(a), digest(e)]
    rows = [json.loads(line) for line in a.read_text().splitlines()]
    states = [json.loads(line) for line in e.read_text().splitlines()]
    result = segment(rows, states)
    if actions:
        by_id = {r['sample_id']: r for r in rows}
        result = [dict(r, **{k: v for k, v in map_action(by_id[r['sample_id']], r['screen_type']).items() if k not in r}) for r in result]
    segmentation = result
    if associate:
        result = associate_states(rows, states, result)
    if hashes != [digest(a), digest(e)]:
        raise ValueError('input changed during segmentation')
    report = {'schema': 'shadow/associated/1' if associate else 'shadow/actions/1' if actions else 'shadow/segments/1', 'aligned_sha256': hashes[0],
              'states_sha256': hashes[1], 'rows': result,
              'segment_count': len({r['segment_id'] for r in segmentation if r['segment_id'] is not None}),
              'missing_states': sum(r['screen_type'] is None for r in result)}
    if actions:
        report['mapped_actions'] = sum(r['canonical_action'] is not None for r in result)
        report['adapter_ids_verified'] = False
    fd, name = tempfile.mkstemp(dir=dest.parent, prefix='.segments-')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(report, f, indent=2, allow_nan=False)
            f.flush(); os.fsync(f.fileno())
        os.link(name, dest)
    finally:
        os.unlink(name)
    return {k: v for k, v in report.items() if k != 'rows'}


# Canonical reference §3 and Player's Shadow §4: raw keys, not macro outcomes.
_GAMEPLAY_KEYS = {
    'up': 'MOVE_N', 'k': 'MOVE_N', 'down': 'MOVE_S', 'j': 'MOVE_S',
    'left': 'MOVE_W', 'h': 'MOVE_W', 'right': 'MOVE_E', 'l': 'MOVE_E',
    'y': 'MOVE_NW', 'u': 'MOVE_NE', 'b': 'MOVE_SW', 'n': 'MOVE_SE',
    'g': 'PICKUP', 'i': 'INVENTORY',
}


def map_action(row, screen):
    """Return a candidate canonical action, never a verified game outcome."""
    key = row.get('raw_key')
    context = 'gameplay' if screen == 'GAMEPLAY' else (
        'menu' if screen in ('INVENTORY', 'MENU', 'SETTINGS') else None)
    action = None
    reason = 'unsupported_or_contextual_key'
    if not row.get('eligible_action') or row.get('focus_at_release') is not True:
        reason = 'ambiguous_recording'
    elif context != 'gameplay':
        reason = 'non_gameplay_or_unknown'
    elif isinstance(key, str):
        action = _GAMEPLAY_KEYS.get(key)
        if action is None and key in ('Up', 'Down', 'Left', 'Right'):
            action = _GAMEPLAY_KEYS[key.lower()]
        if action is not None:
            reason = 'canonical_key_candidate'
    return dict(sample_id=row['sample_id'], raw_key=key, screen_type=screen,
                canonical_action=action, adapter_action_id=None,
                action_context=context, mapping_reason=reason)


def associate_states(rows, states, mappings):
    """References are zero-based JSONL line indices, bound by states_sha256."""
    index = {}
    for i, item in enumerate(states):
        e = item['evidence']
        key = (e['session_id'], e['frame'], e['frame_sha256'])
        if key in index:
            raise ValueError('duplicate state identity')
        index[key] = (i, item)
    by_id = {r['sample_id']: r for r in mappings}
    if len(by_id) != len(mappings) or set(by_id) != {r['sample_id'] for r in rows}:
        raise ValueError('mapping identity mismatch')
    result = []
    for row in rows:
        m = by_id[row['sample_id']]
        match = index.get((row['session_id'], row['frame'], row['frame_sha256'])) if row['frame_sha256'] else None
        ref = content = None
        if match is not None:
            i, item = match
            if m['screen_type'] != item['evidence']['screen_type']:
                raise ValueError('screen mismatch')
            ref = f'states.jsonl#{i}'
            content = item['state'].get('content_hash')
        elif m['screen_type'] is not None:
            raise ValueError('missing mapped state')
        result.append(dict(row, state_ref=ref, content_hash=content,
                           screen_type=m['screen_type'], canonical_action=m['canonical_action'],
                           adapter_action_id=m['adapter_action_id'], action_context=m['action_context'],
                           eligible_transition=False))
    return result
