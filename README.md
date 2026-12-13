# Player’s Shadow • Revision 25

Install on Linux X11 from the source root. Existing .venv, sessions/ and labels.jsonl can be reused.

```bash
sudo apt install rustc python3-venv python3-tk xdotool
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
bash shadow.sh
```

Rust 1.62 or newer is required for classifier commands. No Cargo downloads. The launcher builds the local executable on first use. Screen and intent labeling also work manually without Rust.

| Menu | Direct command | Purpose |
|---|---|---|
| 1 | bash shadow.sh both | Record until F12 and open screen labeling |
| 2 | bash shadow.sh record | Record only |
| 3 | bash shadow.sh label | Default screen pass, newest unfinished recording |
| 4 | bash shadow.sh all | Browse and correct screen labels |
| 5 | bash shadow.sh intent | Only reviewed gameplay frames missing intent |
| 6 | bash shadow.sh train | Fit both Rust classifiers from your labels and refresh suggestions |
| 7 | bash shadow.sh review | Refresh and show only uncertain suggestions across sessions |
| 8 | bash shadow.sh suggest | Refresh suggestions without training |
| 9 | bash shadow.sh actions | Original manual movement correction interface |

Press a number to save immediately and advance. Left revisits the previous frame. Right skips without saving. Unknown completes review but is excluded from Rust training. Use `python -m shadow.annotate_frames --mode intent --all` to revisit saved intents. Movement training still requires movement judgments from option 9.

| Key | Screen | Gameplay intent |
|---|---|---|
| 1 | Gameplay | Explore |
| 2 | Inventory | Descend |
| 3 | Modal | Loot |
| 4 | Yes/no prompt | Gear |
| 5 | Death | Recover |
| 6 | Press any key | Altar |
| 7 | Unknown | Unknown |
| 8 | Menu | — |
| 9 | Map | — |

## Human review

Option 7 regenerates suggestions.jsonl for pending frames. It excludes completed judgments, sorts flagged cases by smallest margin first and displays the appropriate shortcuts and reason. Saving updates labels.jsonl. The suggestions file is a snapshot, refreshed on the next run. No prediction is saved as a human judgment. Screen decisions gate intent suggestions. If a gameplay screen is corrected to a different type, the UI asks before clearing incompatible movement or intent labels.

The Rust classifier learns a mean visual descriptor for each class from 48×27 luminance images. Intent features also include the recorded key. The margin is the gap between the two closest squared distances divided by the second distance. This is not a probability. The default review rules are a margin below 0.25, a distance above 1.5 times the class RMS radius (with a small numerical floor), or fewer than five examples of the suggested class. Increase the margin threshold to flag more cases.

```bash
SHADOW_MARGIN=0.40 bash shadow.sh review
```

These are exploratory rules. A single image and key can be ambiguous. Classes absent from training cannot be predicted. The screen starter uses 96 provisional examples across five classes, and the intent starter uses three earlier judgments covering Loot and Explore. All starter intent guesses require review. No independent accuracy target has been verified. The starter files live under shadow/. Training with at least two known classes per task writes models/screen.bin or models/intent.bin. A task with insufficient labels keeps its previous model. Neither classifier changes the gameplay model.

## Earlier revision notes

The menu and shortcuts above supersede previous instructions. The older combined movement editor is now option 9.

# Player’s Shadow • Revision 24

After the Linux X11 setup below, run `bash shadow.sh`. Press Enter for recording followed by labeling, or select another menu option. You can also run these commands directly.

| Command | Result |
|---|---|
| `bash shadow.sh both` | Click the game, play, then press F12 to open labeling |
| `bash shadow.sh record` | Record only |
| `bash shadow.sh label` | Resume the newest unfinished session |
| `bash shadow.sh all` | Revisit saved labels across all sessions |

Each run creates its own folder under `sessions/` beside the launcher. Names contain a timestamp and unique ID. Labels stay in the shared `labels.jsonl` beside the launcher for training. Keep that file and the session folders together when updating. Existing recordings under sessions/ still work. Use one labeler at a time.

Automatic selection uses the most recently updated actions log with unreviewed frames for the current reviewer. It skips empty and active sessions. Skipping a frame leaves it pending. Save an Unknown screen judgment to finish an unusable frame. After the last judgment the window closes. Run label again to work on the next recording. A forced termination can leave a .recording marker. Only remove it after confirming that recorder has stopped.

## Visual model from revision 23

This experimental movement bot learns from pre-press screenshots and action labels.
It runs on CPU. The supplied pilot understands four cardinal directions and abstention.
It does not manage combat, inventory, stairs, death or resets. Supervise any live trial.

## Install on Linux Mint or Debian using X11

Run commands from the extracted source root. Use a separate environment for Python packages.

```bash
sudo apt install python3-venv python3-tk xdotool
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m shadow predict --model pilot.npz --frame examples/*/frames/00000002.png
```

The expected result is MOVE_S. This is a training example. To try a new session, start Monster Lily in a visible window with the usual UI scale. Select the game window when the crosshair appears. Keep it unobscured. The first command only observes.

```bash
python -m shadow play --window "$(xdotool selectwindow)" --model pilot.npz --steps 10
python -m shadow play --window "$(xdotool selectwindow)" --model pilot.npz --steps 10 --execute
```

The second command sends movement keys after a three-second delay. Switch focus away to stop, or press Ctrl+C in the terminal. It stops on abstention, focus loss, repeated nearly identical frames or its step limit. X11 targeted key delivery depends on the game. The visual screen check can miss dialogs. Only run in gameplay. Diagonal input requires a retrained model and explicit `--diagonals` after confirming the controls.

## Record, label and train

```bash
python scripts/record_shadow.py --window "$(xdotool selectwindow)" --output sessions --fps 30
python -m shadow.annotate_frames --sessions sessions --out labels.jsonl --reviewer player
python -m shadow train --sessions sessions --annotations labels.jsonl --reviewer player --out player-01.npz
python -m shadow play --window "$(xdotool selectwindow)" --model player-01.npz --steps 10
```

1. Press F12 to end each recording. Use separate runs with varied maps and include menus. Each press saves the latest pre-press frame, not every repeated step during a held key. The recorder reports missed samples. Keep the original actions, PNGs and frame index together.
2. Press **a** to accept a visible recorded movement as gameplay and advance. To correct the direction press **h j k l** or **y u b n**, then Enter. For menus, prompts and death select the appropriate non-gameplay category and save. Skip ambiguous frames. Saved judgments resume automatically. Use one writer per labels file. The optional --dataset flag retains the old S3 review workflow.
3. Use at least two different movement classes and include negative examples for live mode. Non-gameplay examples teach abstention. Unknown screens, rejected actions, missing movements and intent-only labels do not teach movement. Model files are never overwritten. Choose a fresh filename after adding examples.
4. To check generalization, add `--validation-session SESSION_DIRECTORY_NAME` to training with an independent session. For one session use `--validation-start N` with a 32-action gap. Exact PNG matches are excluded from training across splits. Similar consecutive frames can remain correlated. Keep a separate untouched test session. Inspect accuracy, support and abstentions against the majority baseline before enabling input.

## Included pilot evidence

The examples directory contains the first 110 available PNGs and matching events from one historical recording. The original log referenced 4,896 presses. Missing images were not reconstructed. The pilot labels are provisional visual screen classifications paired with logged keys. They are separate from historical human review and the frozen S3 dataset. To correct them, copy pilot.jsonl and open the copy using --sessions examples and --reviewer provisional-visual-plus-key.

```bash
python -m shadow train --sessions examples --annotations pilot.jsonl --validation-start 79 --out replay-check.npz
python -m unittest discover -s tests
```



## Browser labeler and inventory

- `bash shadow.sh web` opens a local labeler at http://127.0.0.1:8765 (no tkinter needed). Shift+arrows selects a range, `1`-`9` sets the screen, `q`-`u` the intent, `m` accepts the recorded movement key, `z` undoes.
- `bash shadow.sh inventory` trains `models/inventory.npz` from inventory frames and the keys pressed on them, then prints a leave-one-session-out score.
- `SHADOW_INVENTORY=1 bash shadow.sh observe` adds inventory handling. It is experimental. Using items needs `--allow-use`; drop is never sent.
