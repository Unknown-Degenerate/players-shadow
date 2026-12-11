import json,hashlib
from pathlib import Path
from PIL import Image
from .ingest import discover,safe,frame_info,digest
from .knowledge import inspect
from .perception import parser,bridge
from .publish import publish

def run(sessions,knowledge=None,adapter=None,out=None,limit=30):
    import cv2,numpy as np
    from collections import Counter
    if not 1<=limit<=110: raise ValueError('pilot limit must be 1..110')
    root=Path(sessions).resolve(); dest=Path(out).resolve(); adapter=Path(adapter).resolve(); knowledge=Path(knowledge).resolve() if knowledge is not None else None
    if any(dest.is_relative_to(p) for p in (root,adapter,knowledge) if p is not None): raise ValueError('output inside input')
    seed=adapter/'roguebot/adapters/glyph_seed.json'; provenance=inspect(knowledge,seed) if knowledge is not None else None; p=parser(adapter)
    from roguebot.adapters.glyph_reader import normalise,game_rect
    rows=[]; counts=Counter(); errors=[]
    for session in discover(root):
        for path in sorted(safe(session,'frames').glob('*.png')):
            if len(rows)>=limit: break
            info=frame_info(safe(session,str(path.relative_to(session))))
            if info['error']: errors.append({'frame':path.name,'error':info['error']}); continue
            with Image.open(path) as im: frame=cv2.cvtColor(np.array(im.convert('RGB')),cv2.COLOR_RGB2BGR)
            rect=game_rect(frame) if frame.shape[:2]!=(1080,1920) else (0,0,1920,1080)
            p.frame=normalise(frame); p.last_frame_hash=None; p.glyphs._off_cache.clear(); p.glyphs._searched.clear()
            raw,_=p.process_frame()
            hud_reader = getattr(p, '_hud_text', None)
            hud = None
            if raw.get('screen_type') == 'GAMEPLAY' and callable(hud_reader):
                hud = hud_reader(p.frame)
            state=bridge(raw,len(rows)+1,hud); raw.pop('timestamp',None)
            rows.append({'state':state,'evidence':{'session_id':session.name,'frame':str(path.relative_to(session)),'frame_sha256':info['sha256'],'screen_type':raw['screen_type'],'source_size':info['size'],'crop':list(rect),'calibration':'adapter heuristic; not independently verified','hud_text':hud,'legacy_parser_output':raw}}); counts[raw['screen_type']]+=1
        if len(rows)>=limit: break
    if not rows: raise ValueError('no decodable pilot frames')
    data=''.join(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n' for r in rows)
    report={'rows':len(rows),'screen_counts':dict(counts),'errors':errors,'knowledge_available':knowledge is not None,'knowledge_enrichment_enabled':False,'knowledge':provenance,'adapter_glyph_seed_sha256':digest(seed),'parser_sha256':digest(adapter/'roguebot/adapters/screen_parser.py'),'states_sha256':hashlib.sha256(data.encode()).hexdigest(),'reviewed_accuracy':None,'pilot_only':True}
    publish(dest,[('states.jsonl',data),('extraction.json',json.dumps(report,indent=2))]); return report
