"""The one preprocessing step: a 16:9 view without the black border.

No resizing and no change to stored frames. A pixel brighter than BLACK is
never cut off; if a window cannot be cropped safely it is padded to 16:9.
"""
from PIL import Image

BLACK=16

def _outside_is_black(rgb,box):
    w,h=rgb.size; l,t,r,b=box
    strips=((0,0,w,t),(0,b,w,h),(0,t,l,b),(r,t,w,b))
    return all(max(hi for _,hi in rgb.crop(s).getextrema())<=BLACK
               for s in strips if s[2]>s[0] and s[3]>s[1])

def game_view(image):
    rgb=image.convert('RGB'); w,h=rgb.size
    unit=min(w//16,h//9)
    # The game's own 2560x1440 picture first, then the largest 16:9 area.
    for bw,bh in ((2560,1440),(16*unit,9*unit)):
        if bw and bw<=w and bh<=h:
            box=((w-bw)//2,(h-bh)//2,(w-bw)//2+bw,(h-bh)//2+bh)
            if _outside_is_black(rgb,box): return rgb.crop(box)
    unit=max(-(-w//16),-(-h//9))
    out=Image.new('RGB',(16*unit,9*unit))
    out.paste(rgb,((16*unit-w)//2,(9*unit-h)//2))
    return out
