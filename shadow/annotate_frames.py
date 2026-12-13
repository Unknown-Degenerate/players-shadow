#!/usr/bin/env python3
"""Label recordings directly or review a legacy S3 queue. Run from the existing worktree."""
import argparse
import hashlib
import io
import json
import time
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk
from shadow.view import game_view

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
        return game_view(im)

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

def newest_pending(root, records, reviewer, mode='screen'):
    from shadow.labeler import target,eligible
    from shadow.ingest import discover
    from shadow.frames import session_rows
    if not root.is_dir():
        return []
    folders = [d for d in discover(root) if (d/'actions.jsonl').is_file()
               and not (d/'.recording').exists()]
    folders.sort(key=lambda d: ((d/'actions.jsonl').stat().st_mtime_ns,d.name), reverse=True)
    for folder in folders:
        rows = list(session_rows(folder))
        for r in rows:
            k=(r['sample_id'],reviewer)
            if k in records and any(records[k][field]!=r[field] for field in IDENTITY):
                raise ValueError(f"Frame changed: {r['sample_id']}")
        if mode=='actions':
            if any((r['sample_id'],reviewer) not in records for r in rows): return rows
            continue
        def saved(r):
            return records.get((r['sample_id'],reviewer),{}).get('labels',{})
        rows=[r for r in rows if eligible(saved(r),mode)]
        if any(target(saved(r),mode) is None for r in rows):
            return rows
    return []


def choose(sessions, ask=input):
    """Pick a recording, then a frame to start at. Returns None to quit."""
    from shadow.frames import session_rows
    folders=[d for d in Path(sessions).iterdir()
             if (d/'actions.jsonl').is_file() and not (d/'.recording').exists()] if Path(sessions).is_dir() else []
    folders.sort(key=lambda d:(d/'actions.jsonl').stat().st_mtime,reverse=True)
    if not folders:
        print('No finished recordings found'); return None
    while True:
        print('\nRecordings, newest first:')
        for i,d in enumerate(folders,1):
            when=time.strftime('%Y-%m-%d %H:%M',time.localtime((d/'actions.jsonl').stat().st_mtime))
            count=len(list((d/'frames').glob('*.png')))
            print(f'{i:3}) {when}  {count:6} frames  {d.name[:24]}')
        pick=ask('Recording number (q quits): ').strip().lower()
        if pick in ('q','0'): return None
        if not (pick.isdecimal() and 1<=int(pick)<=len(folders)):
            print('Not in the list'); continue
        folder=folders[int(pick)-1]
        numbers=[r['action_id'] for r in session_rows(folder)]
        if not numbers:
            print('That recording has no usable frames'); continue
        top=numbers[-1]//100*100
        while True:
            text=ask(f'Start at frame, in hundreds (0-{top}, Enter = 0, b goes back): ').strip().lower()
            if text=='b': break
            if text=='' or (text.isdecimal() and int(text)<=numbers[-1]):
                return folder.name,int(text or 0)//100*100
            print('Out of range')


def pass_window(a, records, rows, predictions):
    from shadow.labeler import CLASSES, merge, target
    root=tk.Tk()
    root.title('Player’s Shadow • '+a.mode.title())
    root.geometry('1200x760')
    canvas=tk.Canvas(root,background='#16181c',highlightthickness=0)
    canvas.pack(side='left',fill='both',expand=True)
    side=ttk.Frame(root,padding=15)
    side.pack(side='right',fill='y')
    status=tk.StringVar()
    hint=tk.StringVar()
    ttk.Label(side,textvariable=status,wraplength=275).pack(anchor='w')
    ttk.Label(side,textvariable=hint,wraplength=275).pack(anchor='w',pady=12)
    choices=ttk.Frame(side)
    choices.pack(fill='x')
    pos=0
    image=photo=None
    def current():
        row=rows[pos]
        key=row['sample_id'],a.reviewer
        lab=records.get(key,{}).get('labels',{})
        return row,key,lab,row.get('task',a.mode)
    def pending(i):
        r=rows[i]
        lab=records.get((r['sample_id'],a.reviewer),{}).get('labels',{})
        return target(lab,r.get('task',a.mode)) is None
    def redraw(event=None):
        nonlocal photo
        canvas.delete('all')
        if image is None: return
        w,h=canvas.winfo_width(),canvas.winfo_height()
        im=image.copy()
        im.thumbnail((max(1,w),max(1,h)),Image.Resampling.LANCZOS)
        photo=ImageTk.PhotoImage(im)
        canvas.create_image(w//2,h//2,image=photo)
    def show(i):
        nonlocal pos,image
        pos=max(0,min(i,len(rows)-1))
        r,key,lab,task=current()
        image=None
        try: image=load_frame(a.sessions,r)
        except (OSError,ValueError) as exc: messagebox.showerror('Frame unavailable',str(exc))
        redraw()
        status.set(f"{task.upper()}    {pos+1}/{len(rows)}    Pending {sum(pending(j) for j in range(len(rows)))}\n{r['session_id']}\n{r['frame']}\nSaved: {target(lab,task) or '—'}")
        suggestion=predictions.get((key[0],task))
        text=f"Recorded key: {r.get('raw_key','—')}" if task=='intent' else ''
        if suggestion:
            text+=f"\nRust suggests {suggestion['suggestion']}\nMargin {suggestion['margin']:.3f}"
            if suggestion['review_required']: text+='\nReview • '+', '.join(suggestion['reasons'])
        hint.set(text.strip())
        for child in choices.winfo_children(): child.destroy()
        for j,value in enumerate(CLASSES[task],1):
            ttk.Button(choices,text=f'{j}   {value}',command=lambda v=value:save(v)).pack(fill='x',pady=2)
    def save(value):
        if image is None: return
        r,key,lab,task=current()
        updated=merge(lab,task,value,key[0])
        if ('intent' in lab and 'intent' not in updated) or ('canonical_action' in lab and 'canonical_action' not in updated):
            if not messagebox.askyesno('Change screen','Remove incompatible gameplay labels from this frame?'): return
        obj={**{k:r[k] for k in IDENTITY},'reviewer':a.reviewer,'labels':updated}
        try: save_records(a.out,{**records,key:obj})
        except OSError as exc: return messagebox.showerror('Save failed',str(exc))
        records[key]=obj
        if a.all: return show(pos+1)
        for step in range(1,len(rows)+1):
            i=(pos+step)%len(rows)
            if pending(i): return show(i)
        messagebox.showinfo('Complete','No pending frames remain in this queue.')
        root.destroy()
    def press(event):
        key=event.keysym.removeprefix('KP_')
        if key in ('Left','Right'): show(pos+(-1 if key=='Left' else 1))
        if key in tuple('123456789'):
            values=CLASSES[current()[3]]
            if int(key)<=len(values): save(values[int(key)-1])
        return 'break'
    ttk.Label(side,text='Number saves and advances.\n← Previous    → Skip',padding=6).pack()
    ttk.Button(side,text='Previous',command=lambda:show(pos-1)).pack(fill='x')
    ttk.Button(side,text='Skip without saving',command=lambda:show(pos+1)).pack(fill='x')
    canvas.bind('<Configure>',redraw)
    root.bind('<KeyPress>',press)
    show(next((i for i,r in enumerate(rows) if r['action_id']>=getattr(a,'start',0)),0) if a.all else next((i for i in range(len(rows)) if pending(i)),0))
    canvas.focus_set()
    root.mainloop()


def pass_rows(a,records):
    from shadow import labeler
    from shadow.frames import queue
    predictions={}
    if a.mode=='review':
        if not any(labeler.model_path(m).exists() for m in labeler.CLASSES):
            print('Train a Rust model first with bash shadow.sh train')
            return [],{}
        results=labeler.run(argparse.Namespace(command='suggest',mode='both',sessions=a.sessions,
                            labels=a.out,reviewer=a.reviewer,threshold=a.threshold))
        flagged=sorted((r for r in results if r['review_required']),key=lambda r:r['margin'])
        index={r['sample_id']:r for r in queue(a.sessions)}
        rows=[dict(index[r['sample_id']],task=r['task']) for r in flagged]
    else:
        if getattr(a,'session',None):
            from shadow.frames import session_rows
            rows=list(session_rows(a.sessions/a.session))
        elif a.all:
            rows=[r for r in queue(a.sessions) if labeler.eligible(records.get((r['sample_id'],a.reviewer),{}).get('labels',{}),a.mode)]
        else:
            rows=newest_pending(a.sessions,records,a.reviewer,a.mode)
        path=labeler.BASE/'suggestions.jsonl'
        results=[json.loads(s) for s in path.read_text().splitlines()] if path.exists() else []
    fingerprints={m:labeler.digest(labeler.model_path(m)) for m in labeler.CLASSES if labeler.model_path(m).exists()}
    hashes={r['sample_id']:r['frame_sha256'] for r in rows}
    for item in results:
        if (item['reviewer']==a.reviewer and hashes.get(item['sample_id'])==item['frame_sha256']
                and item['model_sha256']==fingerprints.get(item['task'])):
            predictions[item['sample_id'],item['task']]=item
    return rows,predictions


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset',type=Path,help='Legacy S3 queue. Omit for recording labels.')
    base=Path(__file__).resolve().parents[1]
    p.add_argument('--sessions',type=Path,default=base/'sessions')
    p.add_argument('--out',type=Path)
    p.add_argument('--all',action='store_true',help='Browse all recordings including completed ones')
    p.add_argument('--reviewer', default='player')
    p.add_argument('--mode',choices=['screen','intent','review','actions'],default='screen')
    p.add_argument('--threshold',type=float,default=.25)
    p.add_argument('--choose',action='store_true',help='Ask which recording and frame to start at')
    a = p.parse_args()
    a.session,a.start=None,0
    if a.choose:
        picked=choose(a.sessions)
        if not picked: return
        a.session,a.start=picked
        a.all=True
    if a.mode=='review' and a.all: p.error('review selects pending frames only')
    if a.mode=='actions': a.all=True
    if not a.reviewer.strip() or a.reviewer.strip()!=a.reviewer: p.error('Invalid reviewer')
    if a.dataset and not a.out: p.error('Legacy dataset review requires --out')
    a.out = (a.out or a.sessions.resolve().parent/'labels.jsonl').resolve()
    if any(a.out.is_relative_to(x.resolve()) for x in (a.dataset,a.sessions) if x): p.error('Output must be outside inputs')
    from shadow.frames import queue as frame_queue, ACTIONS
    direct = a.dataset is None
    auto = direct and not a.all
    a.out.parent.mkdir(parents=True,exist_ok=True)
    import fcntl
    guard = a.out.with_suffix(a.out.suffix+'.lock').open('a')
    try:
        fcntl.flock(guard,fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        p.error('Another labeler is using this file')
    records = {}
    if a.out.exists():
        for line in a.out.read_text().splitlines():
            r=json.loads(line); key=(r['sample_id'],r['reviewer'])
            if key in records or not isinstance(r['labels'],dict) or not r['labels']:
                p.error('Invalid existing annotations; refusing overwrite')
            records[key]=r
    if direct and a.mode!='actions':
        if not a.sessions.is_dir(): print('No recordings in',a.sessions); return
        import subprocess
        try: rows,predictions=pass_rows(a,records)
        except (OSError,ValueError,subprocess.CalledProcessError) as exc: p.error(str(exc))
        if not rows: print('No pending frames for',a.mode); return
        for row in rows:
            old=records.get((row['sample_id'],a.reviewer))
            if old and any(old[k]!=row[k] for k in IDENTITY): p.error('Frame changed')
        return pass_window(a,records,rows,predictions)
    if auto:
        samples = queue = newest_pending(a.sessions,records,a.reviewer)
        if not queue:
            print('No unfinished recordings found in',a.sessions)
            return
        print('Resuming',queue[0]['session_id'],flush=True)
    elif direct:
        samples = queue = list(frame_queue(a.sessions))
    else:
        from shadow.dataset import verify_dataset, review_annotations
        manifest, samples, _ = verify_dataset(a.dataset)
        queue = review_annotations(a.dataset)['queue']
    if not queue: p.error('Empty queue')
    expected = {r['sample_id']:r for r in queue}
    by_id = {r['sample_id']:r for r in samples}
    for r in records.values():
        q=expected.get(r['sample_id'])
        if auto and q is None: continue
        if q is None or any(r[k]!=q[k] for k in IDENTITY):
            p.error('Invalid existing annotations; refusing overwrite')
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
    if direct:
        ttk.Label(right,text='Correct movement (gameplay only)').pack(anchor='w')
        ttk.Combobox(right,textvariable=action,values=['','accept','reject',*ACTIONS],state='readonly').pack(anchor='w')
        ttk.Label(right,text='A accepts recorded movement and saves.\nh j k l / y u b n set movement and gameplay').pack(anchor='w')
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
        if direct and labels.get('screen_type') in ('MENU','MAP'):
            screen.set(labels['screen_type'])
        if direct and labels.get('canonical_action') in ACTIONS:
            action.set(labels['canonical_action'])
        reveal.set(direct); update_detail(); image=None
        try: image=load_frame(a.sessions,q)
        except (OSError,ValueError) as e: messagebox.showerror('Frame unavailable',str(e))
        count=sum((r['sample_id'],a.reviewer) in records for r in queue)
        status.set(f'{q["session_id"]}\n{index+1}/{len(queue)} • Saved {count}\n{q["frame"]}\nReviewer: {a.reviewer}')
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
            if direct and action.get() in ACTIONS:
                if screen.get()!='GAMEPLAY': return messagebox.showerror('Screen','Select GAMEPLAY for movement')
                labels['canonical_action']=action.get()
            else:
                labels['canonical_action']=candidate if action.get()=='accept' else None
        if direct and screen.get()!='GAMEPLAY':
            labels.pop('canonical_action',None)
        if intent.get() and (not direct or screen.get()=='GAMEPLAY'):
            try:
                c=float(confidence.get()); assert 0<=c<=1
            except (ValueError,AssertionError): return messagebox.showerror('Invalid confidence','Enter a number from 0 to 1')
            labels['intent']={'value':intent.get(),'confidence':c,'evidence_ids':[q['sample_id']],'alternatives':[]}
        if not labels: return messagebox.showerror('No labels','Select a label or skip')
        key=(q['sample_id'],a.reviewer); updated=dict(records); updated[key]={**{k:q[k] for k in IDENTITY},'reviewer':a.reviewer,'labels':labels}
        try: save_records(a.out,updated)
        except OSError as e: return messagebox.showerror('Save failed',str(e))
        records.update(updated)
        if auto:
            for step in range(1,len(queue)+1):
                pos=(index+step)%len(queue)
                if (queue[pos]['sample_id'],a.reviewer) not in records:
                    move(pos-index)
                    return
            messagebox.showinfo('Complete','All frames in this recording have been reviewed.')
            root.destroy()
        else:
            move(1)
    ttk.Button(right,text='Save & next',command=save).pack(fill='x',pady=8)
    ttk.Button(right,text='Skip / next (no save)',command=lambda:move(1)).pack(fill='x')
    ttk.Button(right,text='Previous (no save)',command=lambda:move(-1)).pack(fill='x',pady=4)
    ttk.Label(right,text='Saved after each explicit Save.\nUse one GUI process per output file.',wraplength=300).pack(anchor='w')
    def keyboard(event):
        # Do not intercept numbers while editing confidence or selecting intent.
        if event.widget.winfo_class() in ('Entry', 'TEntry', 'TCombobox', 'Text', 'Spinbox', 'TSpinbox'):
            return
        key = event.char
        if direct and key=='a' and queue[index]['canonical_action'] in ACTIONS:
            screen.set('GAMEPLAY'); action.set('accept'); save()
            return 'break'
        if direct and key and key in 'kjhlyubn':
            screen.set('GAMEPLAY'); action.set(ACTIONS['kjhlyubn'.index(key)])
            return 'break'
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
