"""Offline bridge to supplied parser; no capture, controller or learned writes."""
import hashlib,json,re,sys,types,os
from pathlib import Path
from .ingest import digest

def parser(adapter):
    # The supplied parser imports mss at module scope; offline subclass never uses it.
    sys.path.insert(0,str(Path(adapter).resolve()))
    try: import mss
    except ImportError:
        stub=types.ModuleType('mss')
        def unavailable(*a,**k): raise RuntimeError('capture forbidden offline')
        stub.mss=unavailable; sys.modules['mss']=stub
    from roguebot.adapters.screen_parser import MonsterLilyScreenParser
    from roguebot.adapters.glyph_reader import GlyphReader,GlyphDictionary
    from roguebot.adapters.screen_labels import ScreenLabels
    from roguebot.adapters.ocr_backend import CachedOCR,TesseractOCR
    class Offline(MonsterLilyScreenParser):
        def __init__(self):
            self.last_frame_hash=None; self.last_state=None; self.last_extra={}; self._frame_cache={}
            self.R_HUD_RIGHT=(1440,36,480,468); self.R_LEFT_HUD=(0,108,420,396); self.R_MESSAGES=(120,756,1380,108); self.R_DEATH=(360,756,1260,324)
            self.glyphs=GlyphReader(GlyphDictionary(seed_path=str(Path(adapter).resolve()/'roguebot/adapters/glyph_seed.json'),learned_path=os.devnull))
            self.glyphs.dict.vote=lambda *a,**k: None
            self.ROI_INVENTORY={"top":150,"left":980,"width":780,"height":380}; self.use_glyphs=True; self.ocr=CachedOCR(TesseractOCR()); self.labels=types.SimpleNamespace(match=lambda frame: None)
        def capture(self): return self.frame
    return Offline()

def bridge(raw,frame_id,hud=None):
    grid=player=None; vitals={k:None for k in ('hp','hp_max','level','xp','hunger')}; floor={'depth':None,'branch':None}
    if raw.get('screen_type')=='GAMEPLAY':
        m=raw.get('map'); hud=hud or ''
        if isinstance(m,list) and len(m)==12 and all(isinstance(r,list) and len(r)==27 and all(isinstance(c,str) and c for c in r) for r in m):
            cells=[]; players=[]
            for y,row in enumerate(m):
                for x,token in enumerate(row):
                    ch=token; suffix=''
                    for ending in ('_alerted','_lusted'):
                        if token.endswith(ending): ch=token[:-len(ending)]; suffix=ending[1:]; break
                    flags=[suffix] if suffix in ('alerted','lusted') else []
                    if ch=='@': flags.append('player'); players.append({'x':x,'y':y,'symbol':ch,'glyph':None})
                    cells.append({'ch':ch if len(ch)==1 else None,'glyph':None,'fg':None,'bg':None,'flags':flags})
            grid={'w':27,'h':12,'cells':cells}; player=players[0] if len(players)==1 else None
        hp=re.search(r'HP:\s*(\d+)/(\d+)',hud); lv=re.search(r'LV:\s*(\d+)',hud)
        if hp and raw.get('ui',{}).get('valid'): vitals.update(hp=int(hp[1]),hp_max=int(hp[2]))
        if lv: vitals['level']=int(lv[1])
        f=None
        if hud:
            f=re.search(r"\b(Hall|Labs)\s*(\d+)\b", hud)
        if f: floor={'depth':int(f[2]),'branch':f[1]}
    state={'frame_id':frame_id,'game_id':'monster_lily','content_hash':None,'tick':None,'grid':grid,'player':player,'vitals':vitals,'messages':raw.get('message_log'),'overlays':{'menu':None,'targeting':None,'dialog':raw.get('modal_text',raw.get('prompt_text'))},'floor_context':floor,'examine_cache':None,'ts':None}
    payload=json.dumps([state[k] for k in ('grid','overlays','vitals','messages')],sort_keys=True,ensure_ascii=False).encode(); state['screen_hash']='sha256:'+hashlib.sha256(payload).hexdigest()
    return state
