"""Read the area header ("Hall 8") at the top right by matching its pixel-font glyphs."""
import json,sys
from pathlib import Path
import numpy as np
from PIL import Image
from .view import game_view

GLYPHS=Path(__file__).with_name('depth_glyphs.json')

def spans(on):
    edges=np.flatnonzero(np.diff(np.r_[0,on.astype(np.int8),0]))
    return list(zip(edges[::2],edges[1::2]))

def glyphs(image):
    """Bitmaps of the first brown text row in the top right, or []."""
    image=game_view(image)
    w,h=image.size
    a=np.asarray(image.crop((int(w*.68),0,w,int(h*.2))),np.int16)
    on=(a[...,0]>70)&(a[...,0]-a[...,2]>15)&(a[...,1]>55)
    for top,bottom in spans(on.any(1)):
        if bottom-top<10: continue
        row=on[top:bottom]
        return [np.asarray(Image.fromarray(np.uint8(row[:,l:r])*255).resize((8,12),Image.Resampling.BOX))>127
                for l,r in spans(row.any(0))]
    return []

def templates():
    return json.loads(GLYPHS.read_text()) if GLYPHS.exists() else {}

def read(image,known):
    """Return (area, level), or None when any glyph is unfamiliar."""
    text=''
    for g in glyphs(image):
        bits=''.join('1' if v else '0' for v in g.ravel())
        score,char=min(((sum(x!=y for x,y in zip(bits,t)),c) for c,ts in known.items() for t in ts),default=(99,''))
        if score>7: return None
        text+=char
    area=text.rstrip('0123456789'); level=text[len(area):]
    return (area,int(level)) if area.isalpha() and level else None

def teach(frame,text):
    known=templates(); chars=text.replace(' ','')
    with Image.open(frame) as im: found=glyphs(im)
    if len(found)!=len(chars): raise SystemExit(f'saw {len(found)} characters, you typed {len(chars)}')
    for c,g in zip(chars,found):
        bits=''.join('1' if v else '0' for v in g.ravel())
        if bits not in known.setdefault(c,[]): known[c].append(bits)
    GLYPHS.write_text(json.dumps(known))

if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='teach': teach(sys.argv[2],sys.argv[3])
    elif len(sys.argv)==2:
        with Image.open(sys.argv[1]) as im: print(read(im,templates()))
    else: raise SystemExit('usage: python -m shadow.depth FRAME | teach FRAME "Hall 9"')
