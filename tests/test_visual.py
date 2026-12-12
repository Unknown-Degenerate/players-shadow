import json
import runpy
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from PIL import Image
from shadow import bot
from shadow.frames import queue, IDENTITY
from shadow.annotate_frames import save_records


class VisualPipeline(unittest.TestCase):
    def test_record_review_fit_and_control(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'sessions'
            image=Image.new('RGB',(128,72),'red')
            shot=SimpleNamespace(size=image.size,rgb=image.tobytes())
            screen=MagicMock()
            screen.mss.return_value.__enter__.return_value.grab.return_value=shot
            class Listener:
                def __init__(self,on_press,on_release):
                    self.press,self.release=on_press,on_release
                def __enter__(self): return self
                def __exit__(self,*args): pass
                def join(self):
                    for key,color in [('h','red'),('j','green'),('enter','blue')]:
                        shot.rgb=Image.new('RGB',image.size,color).tobytes()
                        time.sleep(.10)
                        k=SimpleNamespace(char=key)
                        self.press(k)
                        self.release(k)
            kb=SimpleNamespace(Listener=Listener,Key=SimpleNamespace(f12=object()))
            calls=[]
            def cmd(args,**kw):
                calls.append(args)
                return 'X=0\nY=0\nWIDTH=128\nHEIGHT=72' if args[1]=='getwindowgeometry' else '7'
            script=Path(__file__).resolve().parents[1]/'scripts/record_shadow.py'
            with patch.dict(sys.modules,{'pynput':SimpleNamespace(keyboard=kb),'mss':screen}), \
                 patch('subprocess.check_output',side_effect=cmd), \
                 patch.object(sys,'argv',[str(script),'--window','7','--output',str(root)]):
                runpy.run_path(str(script))
                rows=list(queue(root))
                self.assertEqual(len(rows),3)
                annotations=Path(tmp)/'labels.jsonl'
                records={}
                for row in rows:
                    lab={'screen_type':'GAMEPLAY','canonical_action':row['canonical_action']} if row['canonical_action'] else {'screen_type':'MODAL'}
                    records[row['sample_id']]=dict(**{k:row[k] for k in IDENTITY},labels=lab,reviewer='test')
                save_records(annotations,records)
                out=Path(tmp)/'model.npz'
                self.assertEqual(bot.fit(root,annotations,out)['train'],3)
                model=bot.load(out)
                with self.assertRaises(FileExistsError): bot.fit(root,annotations,out)
                self.assertEqual(bot.predict(model,bot.features(image))['action'],'MOVE_W')
                delay=patch('time.sleep')
                delay.start()
                self.addCleanup(delay.stop)
                self.assertEqual(bot.play(model,7,1,True,False,0)['stop'],'abstained')
                shot.rgb=image.tobytes()
                bot.play(model,7,1,False,False,0)
                self.assertFalse(any(a[1]=='key' for a in calls))
                bot.play(model,7,1,True,False,0)
                self.assertEqual([a[-1] for a in calls if a[1]=='key'],['Left'])
                with patch('subprocess.check_output',return_value='8'):
                    self.assertEqual(bot.play(model,7,1,True,False,0)['stop'],'window inactive')
                (root/rows[0]['session_id']/rows[0]['frame']).write_bytes(b'invalid')
                with self.assertRaisesRegex(ValueError,'hash mismatch'): bot.fit(root,annotations,out)
