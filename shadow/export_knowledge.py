"""Explicit export through the trusted upstream canonical exporter/importer.
Never guesses canonical fields from legacy tileset data.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from .ingest import digest
from .knowledge import load, glyphs
from .publish import publish


def run(source, out):
    source, out = Path(source).resolve(), Path(out).resolve()
    if out.is_relative_to(source) or out.exists():
        raise ValueError('choose a fresh destination outside the source repository')
    for name in ('export_knowledge.py', 'import_knowledge.py'):
        if not (source/'tools'/name).is_file():
            raise ValueError(f'canonical upstream tools missing: {name}; legacy JSON alone is insufficient')
    # The upstream API is documented by adapter/tests/test_export.py.
    code = '''import sys
sys.path[:0] = [sys.argv[1] + '/tools', sys.argv[1]]
import export_knowledge as E
import import_knowledge as I
E.export(sys.argv[2], with_images=False, make_zip=False)
I.verify(sys.argv[2])
'''
    with tempfile.TemporaryDirectory(prefix='shadow-knowledge-') as tmp:
        bundle = Path(tmp)/'bundle'
        subprocess.run([sys.executable, '-c', code, str(source), str(bundle)], cwd=source, check=True)
        names = ('knowledge.json','glyphs.json','briefing.md','MANIFEST.json')
        if set(p.name for p in bundle.iterdir()) != set(names):
            raise ValueError('unexpected upstream export layout; refusing partial copy')
        for n in names:
            if (bundle/n).is_symlink() or not (bundle/n).is_file():
                raise ValueError('unsafe upstream output')
        if load(bundle/'knowledge.json').get('schema') != 'monster-lily-knowledge/1':
            raise ValueError('upstream output is not canonical')
        glyphs(bundle/'glyphs.json')
        # Preserve exact bytes, including the upstream manifest, via UTF-8 round trip.
        files = [(n,(bundle/n).read_bytes().decode('utf-8')) for n in names]
        publish(out,files)
    return {'status':'upstream_verified','manifest_sha256':digest(out/'MANIFEST.json')}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-repo',required=True,help='trusted original repository with exporter, importer and authoritative inputs')
    p.add_argument('--out',required=True)
    a=p.parse_args(argv)
    try: print(json.dumps(run(a.source_repo,a.out))); return 0
    except (ValueError,OSError,subprocess.CalledProcessError) as e:
        print(str(e),file=sys.stderr); return 2

if __name__=='__main__': raise SystemExit(main())
