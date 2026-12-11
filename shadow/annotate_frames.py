#!/usr/bin/env python3
"""Player's Shadow S3 review queue GUI. Run from the existing worktree."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk

SCREENS = ('GAMEPLAY','INVENTORY','MODAL','YES_NO_PROMPT','DEATH','PRESS_ANY_KEY','UNKNOWN')
IDENTITY = ('sample_id','session_id','frame','frame_sha256')

def load_frame(root, row):
    root = root.resolve()
    path = (root / row['session_id'] / row['frame']).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Frame outside sessions directory')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != row['frame_sha256']:
        raise ValueError('Frame SHA256 mismatch')
    with Image.open(io.BytesIO(data)) as im:
        return im.convert('RGB')

def save_records(path, records):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.annotations-')
    try:
        with os.fdopen(fd, 'w') as f:
            for row in records.values():
                f.write(json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n')
            f.flush(); os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('dataset','sessions','out'): p.add_argument('--'+arg, type=Path, required=True)
    p.add_argument('--reviewer', required=True)
    a = p.parse_args()
    if not a.reviewer.strip() or a.reviewer.strip()!=a.reviewer: p.error('Invalid reviewer')
    a.out = a.out.resolve()
    if any(a.out.is_relative_to(x.resolve()) for x in (a.dataset,a.sessions)): p.error('Output must be outside inputs')
    from shadow.dataset import verify_dataset, review_annotations
    manifest, samples, _ = verify_dataset(a.dataset)
    queue = review_annotations(a.dataset)['queue']
    if not queue: p.error('Empty queue')
    expected = {r['sample_id']:r for r in queue}
    by_id = {r['sample_id']:r for r in samples}
    records = {}
    if a.out.exists():
        for line in a.out.read_text().splitlines():
            r=json.loads(line); q=expected.get(r['sample_id']); key=(r['sample_id'],r['reviewer'])
            if q is None or any(r[k]!=q[k] for k in IDENTITY) or key in records or not isinstance(r['labels'],dict) or not r['labels']:
                p.error('Invalid existing annotations; refusing overwrite')
            records[key]=r
    root=tk.Tk(); root.title('Player’s Shadow — Frame annotation'); root.geometry('1250x800')
    root.columnconfigure(0,weight=1); root.rowconfigure(0,weight=1)
    left=ttk.Frame(root); left.grid(row=0,column=0,sticky='nsew'); left.columnconfigure(0,weight=1); left.rowconfigure(0,weight=1)
    canvas=tk.Canvas(left,background='#171717',highlightthickness=0); canvas.grid(sticky='nsew')
    right=ttk.Frame(root,padding=12); right.grid(row=0,column=1,sticky='ns')
    status=tk.StringVar(); detail=tk.StringVar(); screen=tk.StringVar(); action=tk.StringVar(); intent=tk.StringVar(); confidence=tk.StringVar(value='0.5'); reveal=tk.BooleanVar()
    ttk.Label(right,textvariable=status,wraplength=300).pack(anchor='w',pady=6)
    ttk.Label(right,text='Screen classification').pack(anchor='w')
    for i,s in enumerate(SCREENS,1): ttk.Radiobutton(right,text=f'{i}. {s}',variable=screen,value=s).pack(anchor='w')
    ttk.Radiobutton(right,text='0. Not reviewed',variable=screen,value='').pack(anchor='w')
    ttk.Checkbutton(right,text='Show parser prediction / action',variable=reveal,command=lambda: update_detail()).pack(anchor='w',pady=8)
    ttk.Label(right,textvariable=detail,wraplength=300).pack(anchor='w')
    ttk.Label(right,text='Recorded action candidate').pack(anchor='w')
    for label,value in [('Not reviewed',''),('Accept candidate','accept'),('Reject candidate','reject')]: ttk.Radiobutton(right,text=label,variable=action,value=value).pack(anchor='w')
    ttk.Label(right,text='Optional intent (only if supported)').pack(anchor='w',pady=(8,0))
    ttk.Combobox(right,textvariable=intent,values=['','EXPLORE','DESCEND','LOOT','GEAR','RECOVER','ALTAR','UNKNOWN'],state='readonly',width=25).pack(anchor='w')
    ttk.Label(right,text='Intent confidence (0–1)').pack(anchor='w'); ttk.Entry(right,textvariable=confidence,width=10).pack(anchor='w')
    index=next((i for i,r in enumerate(queue) if (r['sample_id'],a.reviewer) not in records),0)
    image=None; photo=None
    def update_detail():
        r=by_id[queue[index]['sample_id']]
        detail.set(f"Parser: {r['screen_type']}\nRaw key: {r['raw_key']}\nCandidate: {r['canonical_action']}" if reveal.get() else 'Prediction hidden')
    def redraw(event=None):
        nonlocal photo
        canvas.delete('all')
        if image is None: return
        im=image.copy(); im.thumbnail((max(1,canvas.winfo_width()),max(1,canvas.winfo_height())),Image.Resampling.LANCZOS)
        photo=ImageTk.PhotoImage(im); canvas.create_image(canvas.winfo_width()//2,canvas.winfo_height()//2,image=photo)
    def show():
        nonlocal image
        q=queue[index]; labels=records.get((q['sample_id'],a.reviewer),{}).get('labels',{})
        screen.set(labels.get('screen_type') or ''); action.set('' if 'canonical_action' not in labels else 'reject' if labels['canonical_action'] is None else 'accept')
        intent.set(labels.get('intent',{}).get('value','')); confidence.set(str(labels.get('intent',{}).get('confidence',0.5)))
        reveal.set(False); update_detail(); image=None
        try: image=load_frame(a.sessions,q)
        except (OSError,ValueError) as e: messagebox.showerror('Frame unavailable',str(e))
        count=sum((r['sample_id'],a.reviewer) in records for r in queue)
        status.set(f'{index+1}/{len(queue)} • Saved {count}\n{q["frame"]}\nReviewer: {a.reviewer}')
        redraw()
    def move(delta):
        nonlocal index
        index=max(0,min(len(queue)-1,index+delta)); show()
    def save():
        if image is None: return messagebox.showerror('Cannot save','Frame not verified')
        q=queue[index]; labels={}
        if screen.get(): labels['screen_type']=screen.get()
        if action.get():
            candidate=by_id[q['sample_id']]['canonical_action']
            if action.get()=='accept' and candidate is None: return messagebox.showerror('No candidate','Cannot accept an absent candidate')
            labels['canonical_action']=candidate if action.get()=='accept' else None
        if intent.get():
            try:
                c=float(confidence.get()); assert 0<=c<=1
            except (ValueError,AssertionError): return messagebox.showerror('Invalid confidence','Enter a number from 0 to 1')
            labels['intent']={'value':intent.get(),'confidence':c,'evidence_ids':[q['sample_id']],'alternatives':[]}
        if not labels: return messagebox.showerror('No labels','Select a label or skip')
        key=(q['sample_id'],a.reviewer); updated=dict(records); updated[key]={**{k:q[k] for k in IDENTITY},'reviewer':a.reviewer,'labels':labels}
        try: save_records(a.out,updated)
        except OSError as e: return messagebox.showerror('Save failed',str(e))
        records.update(updated); move(1)
    ttk.Button(right,text='Save & next',command=save).pack(fill='x',pady=8)
    ttk.Button(right,text='Skip / next (no save)',command=lambda:move(1)).pack(fill='x')
    ttk.Button(right,text='Previous (no save)',command=lambda:move(-1)).pack(fill='x',pady=4)
    ttk.Label(right,text='Saved after each explicit Save.\nUse one GUI process per output file.',wraplength=300).pack(anchor='w')
    def keyboard(event):
        # Do not intercept numbers while editing confidence or selecting intent.
        if event.widget.winfo_class() in ('Entry', 'TEntry', 'TCombobox', 'Text', 'Spinbox', 'TSpinbox'):
            return
        key = event.char
        if key in tuple('01234567'):
            screen.set(SCREENS[int(key)-1] if key != '0' else '')
            return 'break'
        if event.keysym in ('Return', 'KP_Enter'):
            save()
            return 'break'
    root.bind('<KeyPress>', keyboard)
    ttk.Label(right,text='Keyboard: 1–7 select screen, 0 clears, Enter saves.',wraplength=300).pack(anchor='w',pady=6)
    canvas.bind('<Configure>',redraw); show(); canvas.focus_set(); root.mainloop()

if __name__=='__main__': main()
