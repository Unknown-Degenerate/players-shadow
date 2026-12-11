"""Versioned, read-only compatibility inspection. No semantic promotion."""
import json,re
from pathlib import Path
from .ingest import safe,digest,unique_object

def load(path):
    if path.stat().st_size > 32*1024*1024: raise ValueError('oversize knowledge file')
    return json.loads(path.read_text(encoding='utf-8'),object_pairs_hook=unique_object)

def glyphs(path):
    obj=load(path); obj=obj.get('glyphs',obj) if isinstance(obj,dict) else None
    if not isinstance(obj,dict) or any(not re.fullmatch('[0-9a-f]{30}',k) or not isinstance(v,str) or len(v)!=1 for k,v in obj.items()):
        raise ValueError('unsupported glyph dictionary')
    return obj

def inspect(root,seed):
    root=Path(root); seed=Path(seed); obj=load(safe(root,'knowledge.json'))
    if not isinstance(obj,dict): raise ValueError('knowledge must be object')
    legacy=all(k in obj for k in ('tileset_map','entities','item_effects')) and 'schema' not in obj
    if legacy and (not isinstance(obj['tileset_map'],list) or not all(isinstance(x,str) for x in obj['tileset_map']) or not isinstance(obj['entities'],dict) or not isinstance(obj['item_effects'],dict)): raise ValueError('invalid legacy structure')
    schema='shadow-legacy-tileset/1' if legacy else obj.get('schema','unknown')
    files={n:digest(safe(root,n)) for n in ('knowledge.json','briefing.md','glyphs.json','MANIFEST.json') if safe(root,n).is_file()}
    base=glyphs(seed); supplied=glyphs(safe(root,'glyphs.json')) if 'glyphs.json' in files else {}
    common=base.keys() & supplied.keys()
    from .provenance import inspect_knowledge
    verification=inspect_knowledge(root) if schema=='monster-lily-knowledge/1' else None
    if verification is not None and not verification['verified']: raise ValueError('canonical bundle verification failed: '+str(verification['errors']))
    return {'verification':verification,'missing_seed_masks':sorted(base.keys()-supplied.keys()),'new_masks':{k:supplied[k] for k in sorted(supplied.keys()-base.keys())},'reader_version':2,'schema':schema,'source_hashes':files,'seed_sha256':digest(seed),'seed_count':len(base),'supplied_count':len(supplied),'matching_masks':sum(base[k]==supplied[k] for k in common),'conflicts':sorted(k for k in common if base[k]!=supplied[k]),'unverified_new_masks':len(supplied.keys()-base.keys()),'legacy_sections':sorted(obj) if legacy else [],'canonical_verified':bool(verification and verification['verified']),'conversion':'not performed; source preserved','glyph_policy':'adapter seed only; supplied glyphs never merged'}
