"""Shadow-owned observation assembly; no live game or upstream imports."""
import numpy as np
from .adapter import NUM_ACTIONS, WORKER_VECTOR_SIZE


def observation(planes, scalars, valid, previous=None, goal=None, age=None):
    """Assemble normalized inputs with explicit validity; unknowns are zero masked."""
    m = np.asarray(planes, dtype=np.float32)
    s = np.asarray(scalars, dtype=np.float32)
    v = np.asarray(valid)
    if m.shape != (16,12,27) or not np.isfinite(m).all() or not np.isin(m,[0,1]).all():
        raise ValueError('invalid map planes')
    if s.shape != (28,) or v.shape != (28,) or v.dtype != np.bool_ or not np.isfinite(s[v]).all():
        raise ValueError('invalid scalar inputs')
    vec = np.zeros(WORKER_VECTOR_SIZE, np.float32)
    mask = np.zeros(WORKER_VECTOR_SIZE, bool)
    vec[:28] = np.where(v, np.clip(s,-1,1),0)
    mask[:28] = v
    for value, count, start in ((previous,NUM_ACTIONS,28),(goal,6,45)):
        if value is not None:
            if type(value) is not int or not 0 <= value < count:
                raise ValueError('invalid categorical input')
            vec[start+value] = 1
            mask[start:start+count] = True
    if age is not None:
        if goal is None or not np.isfinite(age) or not 0 <= age <= 1:
            raise ValueError('invalid goal age')
        vec[-1] = age
        mask[-1] = True
    return {'map':m.copy(),'vec':vec,'valid':mask}


def historical_observation(record):
    """Conservative glyph-only reconstruction; no future or action inputs.

    Plane order follows the pinned reference, but ambiguous identities and
    unavailable color tags are not inferred. All-zero map means unavailable.
    """
    state, evidence = record['state'], record['evidence']
    planes = np.zeros((16,12,27), np.float32)
    scalars = np.zeros(28, np.float32)
    valid = np.zeros(28, bool)
    screen = evidence['screen_type']
    def put(i, value):
        scalars[i], valid[i] = value, True
    if screen != 'UNKNOWN':
        put(8, float(screen == 'INVENTORY'))
    if screen == 'GAMEPLAY':
        v = state['vitals']
        hp, mx, lv = (v.get(k) for k in ('hp','hp_max','level'))
        def number(x):
            return type(x) in (int,float) and np.isfinite(x)
        if number(mx) and mx > 0:
            put(1,mx/100)
            if number(hp) and 0 <= hp <= mx:
                put(0,hp/mx)
        if number(lv) and lv >= 1:
            put(2,lv/20)
        grid = state['grid']
        if grid is not None:
            if (grid['w'],grid['h']) != (27,12) or len(grid['cells']) != 324:
                raise ValueError('invalid historical grid')
            player = state.get('player') or {}
            lookup = {' ':0,'#':1,'.':2,'>':4,'_':5,'\\':5,'f':6,'{':6,'%':7,'+':9,'\ue000':15}
            for i, cell in enumerate(grid['cells']):
                ch = cell['ch']; y,x = divmod(i,27)
                if not isinstance(ch,str) or len(ch)!=1:
                    raise ValueError('invalid historical glyph')
                p = lookup.get(ch,10)
                if ch in '!*$=': p=8
                if ch=='@' and (x,y)==(player.get('x'),player.get('y')): p=3
                planes[p,y,x]=1
                # '?' is ambiguous, not a confirmed item.
            for idx, ps in ((15,(4,)),(16,(7,8)),(17,(5,))):
                if any(planes[p].any() for p in ps): put(idx,1)
    result = observation(planes,scalars,valid)
    result['map_available'] = bool(planes.any())
    return result
