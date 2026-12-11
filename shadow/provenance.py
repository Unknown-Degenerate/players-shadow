"""Read-only verification of the four-file canonical export (v1)."""
import argparse, hashlib, json, re
from pathlib import Path
from .ingest import safe, digest, unique_object
REQUIRED = ('briefing.md','knowledge.json','glyphs.json','MANIFEST.json')
SCHEMA='monster-lily-knowledge/1'

def load(path):
    if path.stat().st_size > 32*1024*1024: raise ValueError('oversize JSON')
    return json.loads(path.read_text(encoding='utf-8'),object_pairs_hook=unique_object,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON')))

def aggregate(k,g):
    return hashlib.sha256(json.dumps({'knowledge':k,'glyphs':g},sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()

def inspect_knowledge(root):
    root=Path(root); r={'missing':[], 'hashes':{}, 'canonical_schema':False,'verified':False,'errors':[]}
    try:
        for n in REQUIRED:
            p=safe(root,n)
            if not p.is_file(): r['missing'].append(n)
            else: r['hashes'][n]=digest(p)
        if r['missing']: raise ValueError('missing required files')
        k,g,m=(load(safe(root,n)) for n in ('knowledge.json','glyphs.json','MANIFEST.json'))
        r['canonical_schema']=k.get('schema')==m.get('schema')==SCHEMA
        if not r['canonical_schema']: raise ValueError('canonical schema mismatch')
        if set(m['files'])!=set(REQUIRED)-{'MANIFEST.json'}: raise ValueError('unsupported manifest payload set')
        if set(p.name for p in root.iterdir())!=set(REQUIRED): raise ValueError('unexpected bundle entries')
        for n,v in m['files'].items():
            if v['sha256']!=r['hashes'][n] or type(v['bytes']) is not int or v['bytes']!=safe(root,n).stat().st_size: r['errors'].append('payload mismatch: '+n)
        r['computed_content_hash']=aggregate(k,g); r['declared_content_hash']=m['content_hash']
        if r['computed_content_hash']!=m['content_hash']: r['errors'].append('aggregate hash mismatch')
        masks=g['glyphs']
        if not isinstance(masks,dict) or any(not re.fullmatch('[0-9a-f]{30}',a) or not isinstance(b,str) or len(b)!=1 for a,b in masks.items()): raise ValueError('invalid glyph dictionary')
        counts={'monsters':len(k['monsters']),'monsters_with_stats':sum('hp' in x.get('stats',{}) for x in k['monsters']),'glyphs':len(masks),'item_groups':len(k['items']),'open_questions':len(k['rules']['open_questions']),'legacy_conflicts':len(k['legacy']['conflicts'])}
        r['computed_counts']=counts
        if counts!=m['counts']: r['errors'].append('manifest count mismatch')
        gc=g['counts']
        if any(type(gc[x]) is not int or gc[x]<0 for x in ('seed','learned_only','total')) or gc['total']!=len(masks) or gc['seed']+gc['learned_only']!=len(masks): r['errors'].append('glyph count mismatch')
        r['scrub_declared']=m.get('scrub'); r['scrub_independently_verified']=False
        r['verified']=not r['errors']
    except (ValueError,OSError,KeyError,TypeError,AttributeError) as e: r['errors'].append(str(e))
    return r

def main():
    p=argparse.ArgumentParser(); p.add_argument('knowledge'); a=p.parse_args(); r=inspect_knowledge(a.knowledge); print(json.dumps(r,indent=2)); return 0 if r['verified'] else 3
if __name__=='__main__': raise SystemExit(main())
