"""Offline conformance check. The sink has no OS input capability."""
from hashlib import sha256
from pathlib import Path

from . import adapter
from .align import map_action
from .dataset import adapter_mapping, CANDIDATE_NAMES, SCREENS


class _Sink:
    def __init__(self):
        self.keys = []

    def send_key(self, key):
        self.keys.append(key)


def probe_adapter():
    source = Path(adapter.__file__)
    fingerprint = sha256(source.read_bytes()).hexdigest()
    mapping = adapter_mapping(source)
    if (mapping != dict(adapter.ACTION_MAP) or len(mapping) != 17
            or adapter.NUM_ACTIONS != 17 or adapter.WORKER_VECTOR_SIZE != 52):
        raise ValueError('static/runtime contract mismatch')
    expected = {0: ('Up', (0,-1)), 1: ('Down', (0,1)),
                2: ('Left', (-1,0)), 3: ('Right', (1,0)),
                13: ('y', (-1,-1)), 14: ('u', (1,-1)),
                15: ('b', (-1,1)), 16: ('n', (1,1))}
    for action, (key, _) in expected.items():
        row = dict(sample_id='probe', eligible_action=True, focus_at_release=True, raw_key=key)
        canonical = map_action(row, 'GAMEPLAY')['canonical_action']
        if CANDIDATE_NAMES.get(canonical) != mapping[action]:
            raise ValueError(f'key mapping mismatch for {action}')
    cases = emitted = 0
    for screen in [*sorted(SCREENS), None, 'MENU', 'SETTINGS']:
        for verified in (False, True):
            options = {'diagonal_profile_verified': verified}
            mask = adapter.movement_mask(screen, **options)
            if len(mask) != 17:
                raise ValueError('invalid mask width')
            for action in mapping:
                sink = _Sink()
                want = expected.get(action) if screen == 'GAMEPLAY' and (verified or action < 13) else None
                sent = adapter.dispatch_movement(sink, action, screen, **options)
                if (mask[action] is not bool(want) or sent is not bool(want)
                        or sink.keys != ([want[0]] if want else [])
                        or adapter.movement_command(action, screen, **options) != want):
                    raise ValueError(f'dispatch mismatch at {screen}/{action}/{verified}')
                cases += 1
                emitted += int(sent)
    if sha256(source.read_bytes()).hexdigest() != fingerprint:
        raise ValueError('adapter changed during probe')
    return dict(schema='shadow/adapter-probe/1', adapter_sha256=fingerprint,
                action_count=len(mapping), declared_vector_size=adapter.WORKER_VECTOR_SIZE,
                cases=cases, simulated_keys=emitted, offline_passed=True,
                live_verified=False, historical_profile_verified=False,
                legal_mask_verified=False, promotion_ready=False)
