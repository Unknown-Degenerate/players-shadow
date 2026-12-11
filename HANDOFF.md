## Repository maintenance policy

- Reuse the existing laboratory structure, repositories, worktrees and virtual environments.
- Refactor existing functionality rather than duplicating implementations.
- Make changes in the testing worktree.
- Use Git commits for version history and rollback.
- Maintain a single progress.md, HANDOFF.md and IMPLEMENTATION_STATUS.json per repository.
- Create modules or directories only when technically necessary and document the justification.
- Preserve stable and production isolation.
- Never delete original recordings or validated checkpoints.
- Verify that generated artifacts are obsolete before removing them.
- Keep optional dependencies from blocking unrelated functionality.
- Prefer small, testable changes compatible with local Aider development.
- Do not advance beyond the currently authorized implementation milestone.

# S0/S1 revision 2 handoff
S0 source inspection and supplied source manifest verification complete; original recording manifest and complete knowledge export unavailable. S1 audit implementation and pilot regression verified; full recording acceptance awaits local reports. S2–S7 untouched.

## Interfaces and decisions
`python -m shadow audit --sessions PATH --out PATH` reads session directories with actions.jsonl and frames/*.png; joins session-local positive action IDs. Outputs audit.json, audit.md and aligned.jsonl; normalized schema in schemas/aligned.json. Invalid source values become null; originals untouched. SHA256 and 64-bit dHash, Hamming <=3; cross-session flags mark later occurrences only. Same-key release-to-press <=5ms is a suspected repeat, not proof. Duration cap 60s, age cap 250ms, weak >100ms. Missing release permits raw classification unless other flags exclude it. No transitions or gameplay labels. Exit 3 means validation findings (including missing pilot frames), 2 invalid input, 4 missing dependency/unimplemented command. Reports written individually atomically, not as a transaction. Assumes recordings are quiescent; concurrent malicious filesystem changes not defended against.

## Evidence
91/91 source manifest entries match; no unlisted files. Commit 456ce8a0657f0217fe7f48eaa0274a6f81fd53cc reported by supplied metadata, empty status and diff; not independently verified against Git objects. Recorder inspected: timestamp precedes capture; allowlist incomplete; focus sampled only at edges. Parser class MonsterLilyScreenParser(discovery_manager, tileset_path='tileset.png'); classify_screen(frame), parse_ui(frame), parse_map(frame), process_frame() inspected by signature, not executed. Source hashes in reports/input_verification.json. Knowledge JSON is legacy, not canonical export. Adapter runtime dependencies not installed or tested; recorder needs X11, xdotool, pynput, mss and Pillow; ingestion needs only Pillow and jsonschema.

16 regression tests passed; pilot 4896 press/release pairs, 110 PNGs, 4786 missing references, 110 action and duration candidates, 32 suspected repeat flags. Exit 3 expected. Operator reported prior full audit 4896 rows, not full validation evidence. See reports/tests.txt and reports/pilot.

## Files
Modified shadow/ingest.py, align.py, audit.py, cli.py; added shadow/schema.py, schemas/aligned.json; extended tests/test_audit.py; updated pyproject.toml, README.md, CONVENTIONS.md, progress.md, IMPLEMENTATION_STATUS.json, HANDOFF.md, reports/input_verification.json, reports/tests.txt, reports/pilot/{audit.json,audit.md,aligned.jsonl,exit_code.txt}. Other skeleton files inherited.

## Remaining limitations and next step
No original recording manifest, full local audit reports, verified historical game build/settings, canonical knowledge bundle (briefing.md, glyphs.json, MANIFEST.json and canonical knowledge.json). Near duplicate search is quadratic; no measured full-size performance. No continuous focus evidence or reliable OS repeat ground truth. Screen-dependent segmentation deferred to S2. No independent Git verification. Audit schema validates normalized rows, not every raw event field; no transactional multi-file publish. Full local audit must be rerun with this revision before S2 acceptance.

```bash
cd /srv/monsterlily/lab/worktrees/players-shadow/testing
source .venv/bin/activate
pip install -e .
python -m unittest discover -s tests -v
python -m shadow audit --sessions /srv/monsterlily/lab/data/shadow/sessions --out /srv/monsterlily/lab/reports/shadow-audit-v2
```
Return audit.json, audit.md and exit status. Next milestone S2 canonical offline parser bridge only after reviewing full audit and knowledge export; do not use legacy knowledge as verified bundle.

## Revision 3: operator report verification
Operator archive contains 4896 rows, 4896 frames and 4854 action/duration candidates. All normalized rows validate, sample IDs unique, all reported frame hashes match the report manifest, all age and duration calculations match. All 111 available pilot raw files match the full manifest. Remaining raw frames cannot be independently rehashed here. The report lacks validation_failed and repeat flags, indicating legacy code. Sixteen adjacent same-key pairs meet the 5 ms heuristic. Added shadow/verify_report.py (read-only report consistency checker), duplicate JSON key rejection and unique repeat flags. 18 regression tests passed. The verifier is not a replacement for raw audit and does not establish authenticity. Full report preserved under reports/full_operator. S2 remains pending; knowledge export and historical build evidence remain missing. Next run the updated audit on local raw sessions and verify with `python -m shadow.verify_report /srv/monsterlily/lab/reports/shadow-audit-v3`. Upload resulting report archive. No parser or training changes.

## Revision 4 — supersedes earlier status and commands
Implemented strict recorder-specific raw event field/type checks (including press repeat count zero); invalid known IDs are retained with invalid_raw_event and excluded. Findings include source line and field names. Four 16-bit buckets provide exact radius-three Hamming lookup without scanning all prior hashes in typical cases; worst-case collisions can still be quadratic. Exact and near duplicate flags retain prior semantics. Linux atomic publication stages and fsyncs all three files then renames the directory; existing output is refused. Assumes quiescent inputs and trusted output parent; power-loss behavior not tested. No overwrite of old reports. Knowledge inventory is read-only and intentionally does not claim canonical manifest verification because the actual importer/exporter source and bundle are absent.

New files: shadow/raw_schema.py, shadow/duplicates.py, shadow/publish.py, shadow/provenance.py, tests/test_hardening.py, reports/source-check.txt, reports/pilot_v4/{audit.json,audit.md,aligned.jsonl,exit_code.txt}, reports/full_operator_v3/{audit.json,audit.md,aligned.jsonl,verification.json}. Modified shadow/audit.py, shadow/__init__.py, tests/test_audit.py, pyproject.toml, README.md, CONVENTIONS.md, progress.md, HANDOFF.md, IMPLEMENTATION_STATUS.json, reports/input_verification.json and reports/tests.txt. Existing v2/v3 evidence retained.

Actual evidence: 21 tests passed (including 1500 indexed vs brute-force queries and injected rename failure). Source SHA256 91/91 matched again. Pilot CRC passed; 111 pilot raw hashes match operator full manifest. Actual v4 pilot: 4896 rows, 110 eligible, 4786 missing frames, no raw schema findings, exit 3 expected. Operator v3 full report: 4896 rows, 4824 eligible, validation_failed false, verifier zero errors. Full raw v4 not run here because only pilot PNGs are supplied. No independent Git object or historical build verification. Canonical bundle missing; legacy knowledge not promoted. No S2 code.

Public interfaces unchanged except output must be fresh; new `python -m shadow.provenance PATH` returns JSON inventory and exit 3 when verification unavailable. Raw schema defined in shadow/raw_schema.py; aligned schema unchanged; audit session adds raw_schema_findings array of {line,fields}. Next milestone S2 offline canonical parser bridge, after local v4 audit and obtaining canonical knowledge/exporter evidence; no need to re-upload original images unless independent full raw verification is required.

```sh
cd /srv/monsterlily/lab/worktrees/players-shadow/testing
source .venv/bin/activate
pip install -e .
python -m unittest discover -s tests -v
python -m shadow audit --sessions /srv/monsterlily/lab/data/shadow/sessions --out /srv/monsterlily/lab/reports/shadow-audit-v4
python -m shadow.verify_report /srv/monsterlily/lab/reports/shadow-audit-v4
```

## S02 pilot — supersedes milestone hold
S0/S1 v4 code retained; historical provenance and full raw v4 rerun remain unavailable. User authorized proceeding despite legacy knowledge. Actual accessible knowledge is only knowledge.json, copied byte-for-byte to evidence/legacy. Compatibility reader shadow-legacy-tileset/1 inventories hashes, validates mask syntax, compares supplied masks to adapter seed without merging; no canonical export because source rules and manifest/importer are missing. Adapter seed contains 91 masks; actual bundle glyph comparison unavailable. Synthetic conflict test passed.
S2 offline bridge invokes supplied parser process_frame using a capture override, fixed seed, disabled learning and taught labels, CPU Tesseract; no live game or controller. Normalizes screenshots using adapter geometry heuristic. Canonical fields plus separate evidence retain raw parser output; unknown historical hash/tick/time null. Grid is local 27x12, not full screen; colors/glyph IDs unavailable. HUD defaults never promoted; HP requires valid and matching text. Hash SHA256 over grid/overlays/vitals/messages (algorithm differs from illustrative FNV). Pilot 30 frames: 27 gameplay, one unknown, one inventory, one modal; all 27 gameplay have grid/player/HP. No reviewed accuracy, no full extraction, no action mapping, no screen-dependent segmentation, no resume journal; S2 partial. 26 tests passed. No S3 work. See reports/pilot_s02 and reports/tests_s02.txt. Adapter is external trusted source; use supplied pinned checkout, not arbitrary code. Python runtime tested with OpenCV 4.13.0, numpy 2.3.5, Tesseract 5.5.0. Offline mss import stub used only if missing. CLI extract limit 1..110, default 30; fresh output required. No raw recording writes.

## Revision 0.2.1 — optional knowledge
The operator confirmed no canonical bundle has ever existed. Omit `--knowledge` for adapter-only extraction. Manifest records knowledge_available=false, knowledge=null and knowledge_enrichment_enabled=false. Explicit supplied knowledge is inspected only; invalid explicit paths still fail. Real 3-frame pilot: 2 GAMEPLAY, 1 UNKNOWN, zero extraction errors. 30 unit tests passed. See reports/pilot_no_knowledge and reports/tests_optional_knowledge.txt.

Optional canonical export: `python -m shadow.export_knowledge --source-repo /path/to/trusted/original/repo --out /path/to/new/bundle`. Requires original tools/export_knowledge.py and tools/import_knowledge.py and their authoritative inputs; invokes upstream export and verification before publishing. Legacy JSON alone is insufficient; no speculative migration. Actual upstream tools absent, so real export not tested. S2 remains partial; no S3 work.

### 0.2.2 canonical verification update
Operator supplied canonical export; exact payload bytes preserved in evidence/canonical (uploaded knowledge(3).json restored to manifest filename). `python -m shadow.provenance evidence/canonical` verifies four-file layout, payload SHA256 and sizes, aggregate SHA256 (sorted compact UTF-8 JSON object with knowledge and glyphs keys), and counts. The aggregate encoding was inferred from the matching export; upstream verifier source remains unavailable. Optional evidence-image layouts are not supported by this verifier. Scrub declaration and semantic facts are not independently verified. Actual seed comparison: 91 matches, zero conflicts, zero missing, 10 new masks retained in report but not enabled without labelled evidence. Three real frames extracted with canonical bundle, zero errors; no historical game content hash inferred. Knowledge-free mode remains supported. See reports/canonical_verification.json, reports/pilot_canonical and reports/tests_canonical.txt. S2 partial; no S3 work. Historical provenance and full audit/extraction remain outstanding. Earlier handoff statements about missing bundle are superseded by this update.

## S2.2 segmentation
Existing align.py and CLI now support `shadow segment --audit AUDIT_DIR --extraction EXTRACTION_DIR --out EXISTING_REPORT_DIR/segments.json`. Sidecar joins session/frame/SHA256, orders by action ID, breaks on non-gameplay, missing states, unverified focus, ambiguous actions, ID/timestamp discontinuity or gap >5s. No successor or training labels; no original changes. 36 regression tests passed in archive-based workspace; local adapter compatibility and full dataset remain unverified.

## S2.3 canonical action candidates
`python -m shadow map-actions --audit AUDIT_DIR --extraction EXTRACTION_DIR --out EXISTING_REPORT_DIR/actions.json` reuses segmentation joins and atomic publication. Gameplay vi/arrows, g and i map to canonical candidates per Shadow §4; ambiguous keys, menus and unverified focus remain null. Adapter IDs remain null pending current pinned adapter evidence. No macro outcomes, training labels or raw edits. Archive-based regression suite: 38 passed; local integration pending.

## S2.4 association
`shadow associate` produces a hash-bound sidecar of aligned rows with zero-based states.jsonl references. Missing states remain null; no transition eligibility or new training labels. Local acceptance pending.

## S3 partial — supersedes older milestone status
Operator authorized S3 despite unresolved S2 acceptance. Latest integration archive source retained; missing historical fixtures and packaging files restored from S02 v3 without overwriting newer files. Initial tests failed on missing fixtures; restored baseline 39/39, final 43/43. S2.5 review reported passed by operator but no numeric evidence or review implementation in actual CLI; resume equivalence not established. S3 `shadow split --audit DIR --extraction DIR --out NEW_DIR --seed 42` validates audit and recomputes all three S2 sidecars against source hashes before publishing. New dataset.py and test_dataset.py justified by normative module contract. Original shadow/2 rows retained; separate raw contextual labels, candidate canonical actions, movement duration masks, unknown intent, no adapter IDs. One session: chronological 70/15/15 boundaries, 32-action embargo at each, boundary-spanning segments excluded. All later audit-flagged duplicates excluded conservatively because full raw dHashes unavailable. This is not independent near-duplicate verification. Actual dataset 4896 rows: 186 train, 20 validation, 30 test, 4660 excluded (4508 duplicate quarantine). Review queue 214 unlabelled examples; no fabricated review. Test manifest frozen in output; no test baseline evaluation. Validation-only baseline evidence in s03-baseline.json (one-off execution, not reusable CLI). No training. S3 partial: review ingestion/agreement, reproducible baseline command, independent raw near-duplicate verification, additional sessions, adapter mapping evidence, manifest verification/resume and richer label schema remain pending. Do not promote or start S4. Full report directories are at archive root reports/, historical fixtures under repository reports/. Use fresh output directory; existing output refused. No stable or production writes.

## S3 continuation — frozen dataset verification and baseline
Baseline suite 43/43; updated suite 44/44. Existing dataset unchanged. `shadow verify-dataset --dataset DIR` checks manifest identity, payload hashes, sample identities, reproduced labels and queue, split membership, support and exact cross-partition frame hashes. This is internal consistency, not independent raw provenance or segment validation. `shadow baseline --dataset DIR` evaluates validation only; majority 2/20, previous action 1/20 with coverage 2/20 (stricter adjacent retained same-segment rule; abstentions incorrect). No test evaluation. Evidence in archive root reports/s03-next-tests.txt, s03-dataset-verification.json and s03-baseline-reproducible.json. Full raw PNGs unavailable; duplicate quarantine unchanged. Resume, annotation ingestion/agreement, adapter IDs and independent perceptual duplicate checks remain pending. S3 partial; no S4 or promotion.
