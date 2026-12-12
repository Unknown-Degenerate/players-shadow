# Milestone tracker
- S0: skeleton, CLI, source hashes, archive CRC and input inventory implemented; original recorder, manifest and pinned adapter absent.
- S1: ingestion, alignment, frame checks and audit implemented; pilot run and synthetic tests recorded in reports/. Remaining hardening and limitations in HANDOFF.md.
- S2: pending, canonical offline parser bridge.
- S3–S7: pending, deliberately not implemented.

## Revision 2
Verified 91 source hashes; added repeat heuristic, cross-session duplicate flags, normalized schema and validation exit. 16 tests passed; pilot exit 3 due to missing frames. Full audit evidence and knowledge export pending.

Revision 3: independently checked operator legacy full report; added report verifier and two regression tests (18 passed). Updated raw audit still required locally.

Revision 4: strict raw event validation, indexed Hamming search, atomic report directory publication, source re-verification and knowledge inventory. 21 tests passed; actual pilot rerun (110 eligible, exit 3); operator v3 report verified (4824 eligible). Full raw v4 execution and canonical bundle verification remain external blockers. S2 untouched.

## S02 pilot
- Legacy compatibility reader and seed conflict checks implemented; complete bundle unavailable.
- Offline canonical state bridge and actual 30-frame extraction executed; 27 gameplay, 1 unknown, 1 inventory, 1 modal; 26 tests passed.
- S2 partial: reviewed accuracy, complete bundle verification, full extraction and segmentation pending. S3 untouched. S0/S1 external evidence limitations retained.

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

## S3 partial
Full integration archive validated against recomputed segmentation, mapping and association. 39 baseline tests passed after restoring missing historical fixtures; 43 final tests passed. Exploratory split and contextual labels published from 4896 samples; 236 retained, 4660 excluded. Human review queue 214; validation-only baseline recorded. No S4 work. See latest HANDOFF.md for blockers.

## S3 continuation
44 tests passed. Frozen dataset verification and validation-only baseline CLI implemented and executed on existing dataset. Exact cross-partition hash check passed. No dataset changes; full raw perceptual duplicate verification blocked. See HANDOFF.md.

S3 revision 3: 44 baseline / 46 updated tests passed. Annotation ingestion and pairwise agreement tested synthetically; real queue exported, no actual judgments. Real full input recomputation and existing dataset resume passed, unchanged dataset ID. Restart recovery only; no per-stage journal. See root reports/s03-v3-*. S3 partial.

## S3 revision 4 — human review layer
46 baseline and 47 updated tests passed. Actual 214 judgments revalidated; 183 screen matches, 31 disagreements, 77 intent annotations. `shadow integrate-review --dataset DIR --annotations FILE --out NEW_DIR` publishes separate reviewed_labels.jsonl and manifest.json; 4896 rows, 5 affected segments, 181 rows quarantined, retained raw targets 176 train / 20 validation / 30 test. Original dataset unchanged. Intent evidence retained without automatic target; no test evaluation. Confusion matrix includes reviewed test examples for parser audit only; do not use for tuning. Proposed 95% screen gate not met. GUI keyboard version included, not GUI-tested here. Full raw screenshots unavailable, so duplicate quarantine unchanged. Next: independent duplicate verification on host and per-stage journal. S3 partial, S4 not started.

## S3 revision 5
48 tests passed (47 baseline). verify-duplicates --dataset DIR --sessions DIR --out NEW_DIR recomputes PNG hashes and dHashes, groups transitive radius-three or exact matches, reports boundary groups and diagnostic recovery candidates; no split or label changes. Full raw PNGs unavailable, so full verifier run pending. split --resume now caches label stage in OUT.journal.json, bound to validated input hashes, seed and dataset.py hash; simulated publication interruption recovered identical dataset ID using cached labels. Input validation is still repeated; no full multi-stage journal. Single writer assumed. Frozen dataset and reviewed layer unchanged. S3 partial; S4 not started.

## S3 revision 6
48 baseline / 49 updated tests passed. Actual operator duplicate report recomputed from supplied dHashes and frozen SHA values: 4896 frames, 151 groups, 14 cross-boundary, 86 candidates. recover-dataset publishes separate recovery layer: 38 recovered training targets, 107 previously usable training targets removed for cross-boundary groups, 107 train / 20 validation / 30 test raw targets remain. Evaluation labels unchanged; evaluation-to-evaluation perceptual leakage not certified. Adapter source literal 13 IDs verified; 27 training candidate IDs, adapter_target remains null pending historical profile/runtime validation and commit evidence. No raw PNG recheck here. No S4 or promotion. Remaining: independent sessions, evaluation leakage resolution, parser accuracy gate, adapter runtime/profile verification and final acceptance.

## S3 v7 acceptance gate
49 baseline tests passed; 50 updated tests passed in cumulative workspace. accept-dataset checks layer hashes and identities, frozen evaluation targets, adapter source mapping and static map dimensions 16x12x27. Actual gate exit 3: 107/20/30 raw targets, 69/18/25 duplicate groups, one validation-test shared group, zero train-evaluation shared groups, 85.51% screen accuracy, one session, zero certified adapter or intent targets. Runtime scalar/feature/action compatibility and historical controls remain unverified. No test model evaluation. Next: collect independent sessions and repair parser using training-only evidence, verify runtime adapter, then version new evaluation split; do not modify frozen test. S4 not started.
## S3 v8
50 baseline / 51 updated tests passed. Corrected v2.1 specification included in docs. probe-map executes trusted pure features.py only: synthetic map float32 16x12x27, binary values and player/unknown checks passed. Action count static 13; current wrapper, scalar order, legal mask and extractor runtime still unverified. revise-evaluation publishes a separate hash-bound label layer, removes 3 validation targets sharing test groups, preserves train 107 and test 30; validation 17. No test predictions. Original acceptance gate unchanged and still blocked. Next: obtain pinned current gym wrapper/extractor and independent sessions; parser repair on training-only evidence. S4 not started.

## S3 v9
51 baseline / 52 updated tests passed. Specification v2.2 records scalar ordering, actual extractor and SHA256 revision. accept-dataset optionally verifies the v8 revision by deterministic recomputation and binds operator synthetic runtime report to five source hashes; this is not independent runtime replay or Git object verification. Actual exit 3 (promotion blocked), exploratory raw eligibility true, 107/17/30 targets, 69/17/25 groups, zero retained cross-partition duplicate groups. Historical scalar reconstruction, controls, parser accuracy, independent sessions, live behavior and legal mask remain blockers. No test predictions, S4 not started; explicit authorization required. Existing reports and original data unchanged.

## S3 v10 — Shadow-owned movement contract
52 baseline / 56 updated tests passed. Added shadow/adapter.py and tests/test_adapter.py because no owned movement dispatcher existed. Preserves 13 upstream IDs, appends four diagonals, gates all movement on gameplay and diagonals on explicit profile verification. Mock dispatch tests only; no live game, no full wrapper integration. Specification v2.3 records proposed 52-vector and historical 48-vector distinction. Integration tests now skip with missing fixture paths; acceptance itself remains fail-closed. No dataset changes, no training, no upstream writes. Next: actual Shadow wrapper/extractor runtime probe, live profile verification, regenerate candidate layer and acceptance.

- S03 v11: Shadow-owned observation assembler and CNN extractor synthetic CPU probe; 59 tests passed. No training or upstream changes. Stable v10 promotion requested, operator execution pending.

- S03 v12: historical feature reconstruction and candidate regeneration; 59 baseline / 61 updated tests passed; actual feature layer 107/17, maps 39/10, 27 cardinal candidates, no test features or certified adapter targets. Futa constraint documented; training extra declared. No training or upstream writes.

## Current state — S03 v13 / specification v2.4

**Completed:** 4,896 recorded rows audited/extracted in operator reports; frozen dataset and review/recovery/evaluation layers; 107/17/30 retained raw targets, zero retained duplicate-group overlap; 214 reviewed frames, 183 screen agreements (85.51%); Shadow-owned 17-action movement contract and synthetic 52-value + validity observation, 192-feature extractor; historical reconstruction (39/107 training maps, 10/17 validation maps). v13 independently rebuilds and byte-compares historical payload and manifest, and provides train-only scalar scaling, contextual raw vocabulary and deterministic batch indices. 36 training classes; 3/17 validation targets unseen, encoded -1 and must count as incorrect in evaluation. 63 tests passed. No test features or predictions generated. No model training.

**S3 remaining (promotion blockers):** independent recording sessions and held-out session split; parser review and >=95% proposed screen/mapping acceptance, second reviewer agreement; historical build/control/timing evidence; certified adapter labels (currently zero), live wrapper and legal action masks; Futa trailing-tile glyphs, occupancy/collision verification; raw provenance and resume equivalence gaps from S0–S2. Current diagonal behavior is operator-reported, not a replay or historical certification. Do not confuse the historical integrity gate with promotion or live certification.

**S4.1 partial:** loader and deterministic indices implemented; remaining duration targets/masks, train-only class weights, full acceptance binding to reviewed upstream evidence, and explicit training authorization checks. **S4.2:** small CPU MLP, masked contextual raw classification and eligible duration regression, validation-only selection, seeds 42/43/44, atomic checkpoint/resume and actual metrics. No adapter or intent head until certified. Later S4 CNN/recurrent experiments only after baseline. **S5:** frozen test evaluation after model selection, support/confusion/calibration/duration metrics and export for Director; no promotion on one session. **S6:** recorder v2, verified timing, focus, outcomes and new independent sessions. **S7:** isolated integration, action safety, Director comparison and rollback. Stable promotion requires explicit operator approval; no other repository writes.

v13 regenerates the historical manifest because dataset.py source hash changed; feature bytes are identical to v12. Keep both layers as evidence. `verify-historical` and `training-inputs` take --dataset, --recovery, --evaluation, --states, --historical. Exit 0 means historical integrity/loader success only. Existing acceptance gate remains separate. No duration loader or optimizer implemented yet. The loader reads frozen label metadata to verify revision but never builds test features or fits on test data.
