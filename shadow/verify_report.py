"""Read-only verification of an exported audit (not raw recording verification)."""
import argparse
import json
from pathlib import Path
from collections import Counter
from .schema import validate_rows
from .align import eligibility


def verify(directory):
    directory = Path(directory)
    report = json.loads((directory/'audit.json').read_text())
    rows = [json.loads(line) for line in (directory/'aligned.jsonl').read_text().splitlines()]
    validate_rows(rows)
    errors = []
    if len(rows) != report['rows'] or len({r['sample_id'] for r in rows}) != len(rows):
        errors.append('row_count_or_duplicate_id')
    for session in report['sessions']:
        subset = [r for r in rows if r['session_id']==session['session_id']]
        if Counter(f for r in subset for f in r['quality_flags']) != session['flags']:
            errors.append('flag_counts')
        for r in subset:
            if r['frame_sha256'] != session['manifest'].get(r['frame']): errors.append('manifest_mismatch')
            for end,start,field in [('press_ns','frame_ns','age_ms'),('release_ns','press_ns','duration_ms')]:
                if r[end] is not None and r[start] is not None and r[field] != (r[end]-r[start])/1e6: errors.append('timing_mismatch')
            copy = dict(r); eligibility(copy)
            if any(copy[k]!=r[k] for k in ('eligible_action','eligible_duration')): errors.append('eligibility_mismatch')
    return {'rows':len(rows),'errors':dict(Counter(errors)), 'revision2_field_present':'validation_failed' in report,'raw_files_verified':False}


def main():
    p=argparse.ArgumentParser(); p.add_argument('directory'); a=p.parse_args()
    result=verify(a.directory); print(json.dumps(result,indent=2)); return 3 if result['errors'] or not result['revision2_field_present'] else 0

if __name__=='__main__': raise SystemExit(main())
