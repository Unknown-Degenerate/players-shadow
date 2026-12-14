"""One progress line that replaces itself; all other output appears above it."""
import sys,time

EVERY=10
_active=False

class _Above:
    def __init__(self,stream,owner): self.stream,self.owner=stream,owner
    def write(self,text):
        if not text: return 0
        bar=self.owner
        # Clear the progress line only at the start of a message, not between its parts.
        if bar.line and not bar.midline: bar.err.write('\r\033[K'); bar.err.flush()
        self.stream.write(text); self.stream.flush()
        bar.midline=not text.endswith('\n')
        if bar.line and not bar.midline: bar.err.write(bar.line); bar.err.flush()
        return len(text)
    def __getattr__(self,name): return getattr(self.stream,name)

class _Bar:
    def __init__(self): self.line=''; self.midline=False; self.out,self.err=sys.stdout,sys.stderr
    def show(self,text):
        if self.err.isatty():
            self.line=text
            if not self.midline: self.err.write('\r\033[K'+text)
        else: self.err.write(text+'\n')
        self.err.flush()

def track(items,label,total=None):
    """Yield items, reporting at the start and then every 10 seconds."""
    global _active
    if total is None: total=len(items)
    if _active or not total:
        yield from items; return
    _active=True; bar=_Bar(); start=shown=time.monotonic()
    if bar.err.isatty():
        sys.stdout,sys.stderr=_Above(bar.out,bar),_Above(bar.err,bar)
    try:
        bar.show(f'{label}: 0/{total}')
        for done,item in enumerate(items,1):
            yield item
            now=time.monotonic()
            if now-shown>=EVERY:
                shown=now; left=(now-start)/done*max(total-done,0)
                bar.show(f'{label}: {done}/{total} ({min(done*100//total,100)}%), '
                         f'{int(now-start)}s elapsed, about {int(left)}s left')
    finally:
        if bar.line: bar.err.write('\r\033[K'); bar.err.flush()
        sys.stdout,sys.stderr=bar.out,bar.err
        _active=False
