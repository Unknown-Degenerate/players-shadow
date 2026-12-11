"""Exact legacy recorder event contract; malformed events remain audit evidence."""
import math
import re
from .align import integer

FIELDS = {
    'press': {'event','action_id','key','held_keys','frame','frame_ns','press_ns','repeat_events'},
    'release': {'event','action_id','release_ns','duration_ms','repeat_events','focus_at_release'},
    'incomplete': {'event','action_id'},
}

def errors(obj):
    event = obj.get('event')
    if not isinstance(event,str) or event not in FIELDS:
        return ['event']
    bad = set(FIELDS[event]) ^ set(obj)
    if not integer(obj.get('action_id')) or not obj['action_id']:
        bad.add('action_id')
    for field in FIELDS[event] & {'frame_ns','press_ns','release_ns','repeat_events'}:
        if not integer(obj.get(field)): bad.add(field)
    if event == 'press':
        key = obj.get('key'); held = obj.get('held_keys'); frame = obj.get('frame')
        if not isinstance(key,str) or not key: bad.add('key')
        if not isinstance(held,list) or not all(isinstance(k,str) and k for k in held): bad.add('held_keys')
        if not isinstance(frame,str) or not re.fullmatch(r'frames/[0-9]{8,19}\.png',frame): bad.add('frame')
        if obj.get('repeat_events') != 0: bad.add('repeat_events')
    if event == 'release':
        d = obj.get('duration_ms')
        if type(d) not in (int,float) or not 0 <= d <= 1e15: bad.add('duration_ms')
        if type(obj.get('focus_at_release')) is not bool: bad.add('focus_at_release')
    return sorted(bad)
