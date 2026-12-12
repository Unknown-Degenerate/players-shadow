#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
python_bin=python3
if [[ -x .venv/bin/python ]]; then python_bin=.venv/bin/python; fi

record() {
    local window
    echo "Click the game window. F12 ends the recording."
    window=$(xdotool selectwindow)
    [[ "$window" =~ ^[1-9][0-9]*$ ]] || return 1
    "$python_bin" scripts/record_shadow.py --window "$window"
}
label() {
    "$python_bin" -m shadow.annotate_frames "$@"
}
threshold=${SHADOW_MARGIN:-0.25}
mode=${1:-}
if [[ -z "$mode" ]]; then
    printf '%s\n' '1) Record then label' '2) Record only' '3) Screen labels (default)' '4) Browse all screen labels' '5) Gameplay intent labels' '6) Train Rust models and suggest' '7) Human review — uncertain predictions' '8) Refresh Rust suggestions' '9) Movement corrections' '0) Quit'
    read -r -p 'Choice [1] ' mode
fi
case "${mode:-1}" in
    1|both) record; label ;;
    2|record) record ;;
    3|label|screen) label ;;
    4|all) label --all ;;
    5|intent) label --mode intent ;;
    6|train) "$python_bin" -m shadow.labeler train; "$python_bin" -m shadow.labeler suggest --threshold "$threshold" ;;
    7|review) label --mode review --threshold "$threshold" ;;
    8|suggest) "$python_bin" -m shadow.labeler suggest --threshold "$threshold" ;;
    9|actions) label --mode actions ;;
    0|quit) exit 0 ;;
    *) echo "Usage: bash shadow.sh [both|record|label|all|intent|train|review|suggest|actions]" >&2; exit 2 ;;
esac
