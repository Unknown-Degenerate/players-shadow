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
