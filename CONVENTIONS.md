# Conventions
Python 3.10+, CPU-first. Keep modules focused; use unittest. Never write recordings, production or stable. Join by session and action ID. Unknown semantic values are null. Preserve raw keys and monotonic timestamps. Flags are evidence, not labels. No adapter import or game input in S1. Test before committing; keep reports and handoff current.

Keep normalized fields null for invalid source types. Repeat and perceptual duplicate flags are heuristics, not ground truth.

Raw events must match the legacy recorder fields exactly; malformed known IDs are retained but excluded. Publish to fresh report directories only. Keep historical operator reports separate from newly executed audits.
