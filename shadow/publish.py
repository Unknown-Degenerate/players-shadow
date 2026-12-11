"""Publish a complete immutable report directory with one atomic rename.
Existing destinations are refused: use a fresh output path for each audit.
"""
import os
import tempfile
import shutil
from pathlib import Path

def publish(out, files):
    out = Path(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists() or out.is_symlink(): raise ValueError('output already exists; choose a fresh directory')
    stage = Path(tempfile.mkdtemp(prefix='.shadow-stage-',dir=out.parent))
    try:
        for name, content in files:
            with (stage/name).open('x',encoding='utf-8') as f:
                f.write(content); f.flush(); os.fsync(f.fileno())
        fd = os.open(stage,os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
        os.rename(stage,out)
        fd = os.open(out.parent,os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        if stage.exists(): shutil.rmtree(stage)
