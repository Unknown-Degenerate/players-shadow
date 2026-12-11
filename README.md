# Player's Shadow S0/S1
From this directory on Linux:
```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
python -m unittest discover -s tests -v
python -m shadow audit --sessions /srv/monsterlily/lab/data/shadow/sessions --out /srv/monsterlily/lab/reports/shadow-audit
```
The sessions path must contain session directories with actions.jsonl and frames/. Output must be outside the recordings. Audit exit 0 means report produced, not clean data. Exit 2 invalid input, 4 unavailable dependency or unimplemented command. Reports include raw hashes, flags and aligned metadata; no images are copied. Candidate eligibility is raw-only, not training approval. No GPU needed.

Revision 2: exit 3 indicates validation findings; pilot subset intentionally returns 3. See HANDOFF.md for acceptance blockers.

Verify exported audit consistency: `python -m shadow.verify_report PATH`. Exit 3 indicates inconsistency or missing revision-2 validation field; this does not rehash original frames.

Revision 4: use a **new output directory** for each audit; existing destinations are refused. Reports are published together by atomic directory rename on Linux. `python -m shadow.provenance PATH` inventories a knowledge bundle without importing it; returns 3 until canonical verification is available. See HANDOFF.md for evidence limits.

## S2 offline pilot
Install optional perception dependencies and system Tesseract, then run with trusted adapter checkout (directory containing roguebot):
```sh
pip install -e '.[perception]'
python -m shadow extract --sessions /srv/monsterlily/lab/data/shadow/sessions --adapter /path/to/adapter --out /tmp/shadow-pilot --limit 30
```
Legacy knowledge accepted without promotion. Output is pilot states and evidence, not a training dataset. See latest HANDOFF section for limitations.

## Revision 0.2.1 — optional knowledge
The operator confirmed no canonical bundle has ever existed. Omit `--knowledge` for adapter-only extraction. Manifest records knowledge_available=false, knowledge=null and knowledge_enrichment_enabled=false. Explicit supplied knowledge is inspected only; invalid explicit paths still fail. Real 3-frame pilot: 2 GAMEPLAY, 1 UNKNOWN, zero extraction errors. 30 unit tests passed. See reports/pilot_no_knowledge and reports/tests_optional_knowledge.txt.

Optional canonical export: `python -m shadow.export_knowledge --source-repo /path/to/trusted/original/repo --out /path/to/new/bundle`. Requires original tools/export_knowledge.py and tools/import_knowledge.py and their authoritative inputs; invokes upstream export and verification before publishing. Legacy JSON alone is insufficient; no speculative migration. Actual upstream tools absent, so real export not tested. S2 remains partial; no S3 work.

### 0.2.2 canonical verification update
Operator supplied canonical export; exact payload bytes preserved in evidence/canonical (uploaded knowledge(3).json restored to manifest filename). `python -m shadow.provenance evidence/canonical` verifies four-file layout, payload SHA256 and sizes, aggregate SHA256 (sorted compact UTF-8 JSON object with knowledge and glyphs keys), and counts. The aggregate encoding was inferred from the matching export; upstream verifier source remains unavailable. Optional evidence-image layouts are not supported by this verifier. Scrub declaration and semantic facts are not independently verified. Actual seed comparison: 91 matches, zero conflicts, zero missing, 10 new masks retained in report but not enabled without labelled evidence. Three real frames extracted with canonical bundle, zero errors; no historical game content hash inferred. Knowledge-free mode remains supported. See reports/canonical_verification.json, reports/pilot_canonical and reports/tests_canonical.txt. S2 partial; no S3 work. Historical provenance and full audit/extraction remain outstanding. Earlier handoff statements about missing bundle are superseded by this update.
