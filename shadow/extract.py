import json,hashlib,sqlite3,time,sys,fcntl
from contextlib import closing
from pathlib import Path
from PIL import Image
from .ingest import discover,safe,frame_info,digest
from .knowledge import inspect
from .perception import parser,bridge
from .publish import publish

def run(sessions,knowledge=None,adapter=None,out=None,limit=30,resume=False):
    import cv2,numpy as np
    from collections import Counter
    if limit is not None and (type(limit) is not int or limit<1): raise ValueError('limit must be positive')
    root=Path(sessions).resolve(); dest=Path(out).resolve(); adapter=Path(adapter).resolve(); knowledge=Path(knowledge).resolve() if knowledge is not None else None
    if any(dest.is_relative_to(p) for p in (root,adapter,knowledge) if p is not None): raise ValueError('output inside input')
    seed=adapter/'roguebot/adapters/glyph_seed.json'; provenance=inspect(knowledge,seed) if knowledge is not None else None; p=parser(adapter)
    from roguebot.adapters.glyph_reader import normalise,game_rect
    all_frames=[(session,safe(session,str(path.relative_to(session))))
                for session in discover(root)
                for path in sorted(safe(session,'frames').glob('*.png'))]
    frames=all_frames if limit is None else all_frames[:limit]
    if not frames: raise ValueError('no frames discovered')
    def fingerprint():
        sources=[Path(__file__),Path(__file__).with_name('perception.py')]
        sources += sorted(x for x in (adapter/'roguebot').rglob('*') if x.is_file() and x.suffix in ('.py','.json'))
        if knowledge is not None:
            sources += sorted(x for x in knowledge.rglob('*') if x.is_file())
        return hashlib.sha256(json.dumps([(str(x),digest(x)) for x in sources],sort_keys=True).encode()).hexdigest()
    manifest=[(session.name,str(path.relative_to(session)),digest(path)) for session,path in frames]
    signature=json.dumps([str(root),str(adapter),limit,fingerprint(),manifest])
    if dest.exists() or dest.is_symlink(): raise ValueError('output already exists')
    checkpoint=dest.with_name(dest.name+'.sqlite3')
    if checkpoint.is_symlink(): raise ValueError('unsafe checkpoint')
    if checkpoint.exists() and not resume: raise ValueError('checkpoint exists; use --resume')
    def process(session,path,info,ordinal):
        with Image.open(path) as im: frame=cv2.cvtColor(np.array(im.convert('RGB')),cv2.COLOR_RGB2BGR)
        rect=game_rect(frame) if frame.shape[:2]!=(1080,1920) else (0,0,1920,1080)
        p.frame=normalise(frame); p.last_frame_hash=None; p.glyphs._off_cache.clear(); p.glyphs._searched.clear()
        raw,_=p.process_frame()
        hud_reader = getattr(p, '_hud_text', None)
        hud = None
        if raw.get('screen_type') == 'GAMEPLAY' and callable(hud_reader):
            hud = hud_reader(p.frame)
        state=bridge(raw,ordinal,hud); raw.pop('timestamp',None)
        return ({'state':state,'evidence':{'session_id':session.name,'frame':str(path.relative_to(session)),'frame_sha256':info['sha256'],'screen_type':raw['screen_type'],'source_size':info['size'],'crop':list(rect),'calibration':'adapter heuristic; not independently verified','hud_text':hud,'legacy_parser_output':raw}})
    rows=[]; counts=Counter(); errors=[]; reused=0; start=time.monotonic()
    # A single writer owns the journal; SQLite commits each completed frame.
    with checkpoint.open('a+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with closing(sqlite3.connect(checkpoint)) as db:
            db.execute('CREATE TABLE IF NOT EXISTS meta (signature TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS frames (ordinal INTEGER PRIMARY KEY, payload TEXT NOT NULL, sha TEXT NOT NULL)')
            prior=db.execute('SELECT signature FROM meta').fetchall()
            if prior and prior != [(signature,)]: raise ValueError('checkpoint provenance mismatch')
            if not prior:
                db.execute('INSERT INTO meta VALUES (?)',(signature,)); db.commit()
            for ordinal,((session,path),identity) in enumerate(zip(frames,manifest),1):
                cached=db.execute('SELECT payload,sha FROM frames WHERE ordinal=?',(ordinal,)).fetchone()
                if cached:
                    payload,sha=cached
                    if hashlib.sha256(payload.encode()).hexdigest()!=sha: raise ValueError('checkpoint payload checksum mismatch')
                    item=json.loads(payload); e=item['evidence']
                    if (e['session_id'],e['frame'],e['frame_sha256'])!=identity: raise ValueError('checkpoint frame mismatch')
                    reused+=1
                else:
                    info=frame_info(path)
                    if info['error']:
                        errors.append({'session_id':session.name,'frame':identity[1],'error':info['error']}); continue
                    if info['sha256']!=identity[2]: raise ValueError('frame changed during extraction')
                    item=process(session,path,info,ordinal)
                    payload=json.dumps(item,ensure_ascii=False,allow_nan=False)
                    db.execute('INSERT INTO frames VALUES (?,?,?)',(ordinal,payload,hashlib.sha256(payload.encode()).hexdigest())); db.commit()
                rows.append(item); counts[item['evidence']['screen_type']]+=1
                if ordinal%10==0 or ordinal==len(frames):
                    elapsed=max(time.monotonic()-start,0.001)
                    print(f'Extraction {ordinal}/{len(frames)}; reused={reused}; rate={ordinal/elapsed:.2f}/s; ETA={(len(frames)-ordinal)*elapsed/ordinal:.0f}s',file=sys.stderr,flush=True)
            if signature!=json.dumps([str(root),str(adapter),limit,fingerprint(),[(session.name,str(path.relative_to(session)),digest(path)) for session,path in frames]]): raise ValueError('input changed during extraction')
            if errors: return {'rows':len(rows),'errors':errors,'reused':reused,'complete':False}
            if not rows: raise ValueError('no decodable frames')
            data=''.join(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n' for r in rows)
            report={'rows':len(rows),'screen_counts':dict(counts),'errors':errors,'knowledge_available':knowledge is not None,'knowledge_enrichment_enabled':False,'knowledge':provenance,'adapter_glyph_seed_sha256':digest(seed),'parser_sha256':digest(adapter/'roguebot/adapters/screen_parser.py'),'states_sha256':hashlib.sha256(data.encode()).hexdigest(),'reviewed_accuracy':None,'pilot_only':limit is not None,'discovered':len(all_frames),'selected':len(frames),'reused':reused,'complete':not errors and len(rows)==len(all_frames)}
            publish(dest,[('states.jsonl',data),('extraction.json',json.dumps(report,indent=2))]); return report
