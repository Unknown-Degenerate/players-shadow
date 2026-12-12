"""Shadow-owned primitive action contract; no game process or upstream imports.

IDs 0–12 copied from pinned Yuri-a-matic source; diagonal IDs are provisional.
Dispatch only movement here; inventory macros require a separate live executor.
"""
from types import MappingProxyType

UPSTREAM_REVISION = '7be9cf4da5e947a3c740301cecd2d65d3df95c19871cb8b28bf4aaee1840820d'
UPSTREAM_SHA256 = 'ae9c3b31fdfdee87744a9aa1fd5df53e2eb35bd34fbc6c0b528f6ce4f6f14564'
ACTION_MAP = MappingProxyType({
    0: 'UP',
    1: 'DOWN',
    2: 'LEFT',
    3: 'RIGHT',
    4: 'WAIT',
    5: 'DESCEND',
    6: 'PICKUP',
    7: 'PEE',
    8: 'OPEN_INV',
    9: 'CANCEL',
    10: 'USE_ITEM',
    11: 'EQUIP_BEST',
    12: 'DROP_WORST_ARMOR',
    13: 'UP_LEFT',
    14: 'UP_RIGHT',
    15: 'DOWN_LEFT',
    16: 'DOWN_RIGHT',
})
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


def movement_mask(screen_type, *, diagonal_profile_verified=False):
    """Dispatch eligibility only. Terrain and live legality remain unknown."""
    return tuple(movement_command(i, screen_type,
                 diagonal_profile_verified=diagonal_profile_verified) is not None
                 for i in range(NUM_ACTIONS))
