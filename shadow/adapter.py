"""Shadow-owned primitive action contract; no game process or upstream imports.

IDs 0–12 copied from pinned Yuri-a-matic source; diagonal IDs are provisional.
Dispatch only movement here; inventory macros require a separate live executor.
"""
from types import MappingProxyType

UPSTREAM_REVISION = '7be9cf4da5e947a3c740301cecd2d65d3df95c19871cb8b28bf4aaee1840820d'
UPSTREAM_SHA256 = 'ae9c3b31fdfdee87744a9aa1fd5df53e2eb35bd34fbc6c0b528f6ce4f6f14564'
ACTION_MAP = MappingProxyType(dict(enumerate((
    'UP','DOWN','LEFT','RIGHT','WAIT','DESCEND','PICKUP','PEE','OPEN_INV',
    'CANCEL','USE_ITEM','EQUIP_BEST','DROP_WORST_ARMOR',
    'UP_LEFT','UP_RIGHT','DOWN_LEFT','DOWN_RIGHT'))))
MOVES = MappingProxyType({0:(0,-1),1:(0,1),2:(-1,0),3:(1,0),
                          13:(-1,-1),14:(1,-1),15:(-1,1),16:(1,1)})
KEYS = MappingProxyType({0:'Up',1:'Down',2:'Left',3:'Right',13:'y',14:'u',15:'b',16:'n'})
NUM_ACTIONS = len(ACTION_MAP)
WORKER_VECTOR_SIZE = 28 + NUM_ACTIONS + 6 + 1


def movement_command(action, screen_type, *, diagonal_profile_verified=False):
    """Return key and proposed displacement, or None; never claim movement occurred."""
    if type(action) is not int or action not in ACTION_MAP:
        raise ValueError('invalid action ID')
    if screen_type != 'GAMEPLAY' or action not in MOVES:
        return None
    if action >= 13 and diagonal_profile_verified is not True:
        return None
    return KEYS[action], MOVES[action]


def dispatch_movement(controller, action, screen_type, *, diagonal_profile_verified=False):
    command = movement_command(action, screen_type, diagonal_profile_verified=diagonal_profile_verified)
    if command is None:
        return False
    controller.send_key(command[0])
    return True


def historical_candidate(sample, label):
    """Training-only candidate, never a certified target or legal-action mask."""
    if (label['split'] != 'train' or not label['raw_target'] or
        sample['screen_type'] != 'GAMEPLAY' or label.get('screen_conflict') or
        any(a['labels'].get('canonical_action', True) is None for a in label.get('annotations',[]))):
        return None
    return {'MOVE_N':0,'MOVE_S':1,'MOVE_W':2,'MOVE_E':3,'MOVE_NW':13,
            'MOVE_NE':14,'MOVE_SW':15,'MOVE_SE':16,'PICKUP':6,'INVENTORY':8}.get(sample['canonical_action'])
