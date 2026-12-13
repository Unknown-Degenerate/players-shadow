#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
python_bin=python3
if [[ -x .venv/bin/python ]]; then python_bin=.venv/bin/python; fi
threshold=${SHADOW_MARGIN:-0.25}

fail() { printf '%s\n' "$*" >&2; exit 2; }

select_game_window() {
    command -v xdotool >/dev/null || fail "Install xdotool with sudo apt install xdotool."
    [[ -n ${DISPLAY:-} ]] || fail "Run this command from an X11 desktop session."
    printf 'Click the Monster Lily window. Keep it visible and in focus.\n' >&2
    local id
    id=$(xdotool selectwindow) || fail "Window selection was canceled."
    [[ "$id" =~ ^[1-9][0-9]*$ ]] || fail "No game window was selected."
    printf '%s\n' "$id"
}

record_game() {
    local window
    window=$(select_game_window)
    echo "Press F12 to stop recording."
    "$python_bin" scripts/record_shadow.py --window "$window"
    "$python_bin" -m shadow.runs scan || echo "Run scan failed; try: bash shadow.sh runs" >&2
}

label_frames() {
    "$python_bin" -m shadow.annotate_frames "$@"
    "$python_bin" -m shadow.rules
}

test_bot() {
    local action=$1 model=${2:-${SHADOW_MODEL:-}} steps=${3:-10} window
    local -a flags=()
    if [[ -z "$model" ]]; then
        model=player-01.npz
        if [[ ! -f "$model" && "$action" != play ]]; then model=pilot.npz; fi
    fi
    [[ -f "$model" ]] || fail "Cannot find $model. Select a movement model explicitly, for example bash shadow.sh $action pilot.npz"
    printf 'Movement model: %s\n' "$model"
    if [[ "$action" == offline ]]; then
        local frame=${3:-}
        if [[ -z "$frame" ]]; then
            local -a examples=(examples/*/frames/00000002.png)
            frame=${examples[0]}
        fi
        [[ -f "$frame" ]] || fail "Supply a PNG with bash shadow.sh offline MODEL.npz FRAME.png"
        printf 'Offline prediction for %s. No keys will be sent.\n' "$frame"
        "$python_bin" -m shadow predict --model "$model" --frame "$frame"
        return
    fi
    [[ "$steps" =~ ^[1-9][0-9]{0,2}$ || "$steps" == 1000 ]] || fail "Choose a step limit between 1 and 1000."
    "$python_bin" -c 'import mss, numpy, PIL' || fail "Install the dependencies with $python_bin -m pip install -r requirements.txt"
    if [[ "$action" == play ]]; then
        flags+=(--execute)
        printf 'Live play sends up to %s movement commands. Switch away from the game to stop.\n' "$steps"
    else
        printf 'Observation only. The bot will make up to %s predictions without sending keys.\n' "$steps"
    fi
    window=$(select_game_window)
    if [[ "$action" == observe ]]; then
        echo "Focus the selected game window within three seconds."
        sleep 3
    fi
    if [[ ${SHADOW_INVENTORY:-} == 1 && -f models/inventory.npz ]]; then flags+=(--inventory models/inventory.npz); fi
    "$python_bin" -m shadow play --model "$model" --window "$window" --steps "$steps" --interval 0.4 "${flags[@]}"
}

menu() {
    cat <<'MENU'
Player’s Shadow

 1) Record gameplay, then label the screens
 2) Record gameplay only
 3) Resume screen labeling
 4) Browse all screen labels
 5) Label player intent in gameplay frames
 6) Train the neural classifiers and generate suggestions
 7) Review uncertain predictions
 8) Refresh label suggestions
 9) Correct movement labels
MENU
    if [[ -f shadow/batch_review.py && -f batch_review.jsonl ]]; then
        echo "10) Review the uploaded batch, starting with disagreements"
    fi
    cat <<'MENU'

11) Observe the game without sending keys
12) Let the bot play for up to 10 steps
13) Test a prediction on a saved frame
14) Label in the browser
15) Train the inventory model
16) Show run history and baseline

 0) Quit
MENU
}

mode=${1:-}
if [[ -z "$mode" ]]; then
    menu
    read -r -p 'Choose an option [1]: ' mode
fi
case "${mode:-1}" in
    1|both) record_game; label_frames ;;
    2|record) record_game ;;
    3|label|screen) label_frames ;;
    4|all) label_frames --all --choose ;;
    5|intent) label_frames --mode intent ;;
    6|train) "$python_bin" -m shadow.rules
             SHADOW_CLASSIFIER=cnn "$python_bin" -m shadow.labeler train
             "$python_bin" -m shadow.labeler suggest --threshold "$threshold" ;;
    7|review) label_frames --mode review --threshold "$threshold" ;;
    8|suggest) "$python_bin" -m shadow.labeler suggest --threshold "$threshold" ;;
    9|actions) label_frames --mode actions ;;
    10|batch) [[ -f shadow/batch_review.py && -f batch_review.jsonl ]] || fail "The batch review files are missing."
              "$python_bin" -m shadow.batch_review ;;
    11|observe) test_bot observe "${2:-}" "${3:-}" ;;
    12|play) test_bot play "${2:-}" "${3:-}" ;;
    13|offline) test_bot offline "${2:-}" "${3:-}" ;;
    14|web) "$python_bin" -m shadow.webui
            "$python_bin" -m shadow.rules ;;
    15|inventory) "$python_bin" -m shadow.inventory train ;;
    16|runs) "$python_bin" -m shadow.runs scan ;;
    0|quit) exit 0 ;;
    -h|--help|help) menu
        echo 'Usage: bash shadow.sh observe|play [MODEL.npz] [STEPS]'
        echo '       bash shadow.sh offline [MODEL.npz] [FRAME.png]' ;;
    *) fail "Unknown option. Run bash shadow.sh --help to see the menu." ;;
esac
