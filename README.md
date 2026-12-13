# Player’s Shadow

A philosophical zombie for the roguelike *Monster Lily*: it learns to act like its player by looking at the screen, with no idea what any of it means.
This is mostly an **image classification** project. It records gameplay, turns key presses and screenshots into labelled examples, and feeds them to machine learning. `shadow.sh` is the single launcher.

In philosophy, a *philosophical zombie* behaves like a person but has no inner experience. The Shadow is a very small one: it compares a new screenshot with screenshots it has seen and answers as the player did. It does not know what a monster, an altar or death is.

## 1. Quick start

Linux with X11. Run from the project root.

```
sudo apt install python3-venv python3-tk xdotool
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt jsonschema==4.26.0
bash shadow.sh                     # menu
bash shadow.sh both                # record until F12, then label the screens
bash shadow.sh train               # train the neural classifiers and refresh suggestions
```

| Command | What it does |
|---|---|
| `both` / `record` | Records gameplay, with / without opening the labeler afterwards. |
| `label` / `all` | Labels screen types: newest unfinished session / browse and correct all. |
| `intent` | Labels player intent on reviewed gameplay frames. |
| `actions` | Corrects movement labels by hand. |
| `train` | Trains the screen and intent networks, then writes suggestions. |
| `suggest` / `review` | Refreshes suggestions / shows only the uncertain ones. |
| `offline [model.npz] [frame.png]` | Predicts a move for a saved frame. Sends no keys. |
| `observe [model.npz] [steps]` | Predicts on the live game. Sends no keys. |
| `play [model.npz] [steps]` | Sends movement keys to the game (default 10 steps). Supervise it. |

Options (environment variables): `SHADOW_MARGIN` (review threshold, default 0.25), `SHADOW_MODEL` (movement model for `observe`, `play`, `offline`).

Pipeline: `record` -> `label` / `intent` -> `train` -> `review` -> back to `train`. Movement has its own step:

```
python -m shadow train --sessions sessions --annotations labels.jsonl --reviewer player --out player-02.npz
```

Model files for movement are never overwritten, so pick a new name each time.

## 2. How the Shadow works

```
 game window (X11)
        |  mss screenshot, taken before each key press
 scripts/record_shadow.py          PNG frame + key, press / release times
        |  sessions/<id>/frames, actions.jsonl
 shadow.annotate_frames            a human says: what screen, what intent, which move
        |  labels.jsonl
   +----+------------------------------+
   |                                   |
 shadow/cnn.py (network)            shadow/bot.py
 screen + intent classifiers        movement classifier
   |                                   |
 suggestions.jsonl -> review        play: xdotool, movement keys only
```

### The classifiers

| Task | Input | Method |
|---|---|---|
| Screen | 96x60 grayscale | Small convolutional network (`shadow/cnn.py`) |
| Intent | 96x60 grayscale + recorded key | The same network design |
| Movement | 32x18 colour view + centre crop | 3 nearest neighbours |
| Inventory (experimental) | 160x90 grayscale | 3 nearest neighbours, predicts your key |

The network has three convolution layers (8, 16, 32 channels) and a 64-unit layer. It is written in NumPy, trains on the CPU in a few minutes and samples rare classes more often. A window larger than 2560x1440 is cropped to the centred game picture first.

Held-out accuracy, 5 folds of 100-frame blocks:

| Screen | Correct | | Intent | Correct |
|---|---|---|---|---|
| Gameplay | 2458/2467 | | Explore | 88% |
| Inventory | 130/130 | | Loot | 61% |
| Yes/no prompt | 35/43 | | Recover | 37% |
| Map | 12/16 | | Descend | 22% |
| Modal | 127/184 | | Altar | 0% |

Neighbouring blocks come from the same two sessions, so expect lower accuracy on new play. Training on one session and testing on the other, gameplay scored 99% both ways, inventory 74% to 96%, modal about 65%. Yes/no prompts and map mostly failed in the harder direction. Death and Press any key have too few frames to measure. Run `python -m shadow.cnn_eval` to repeat the block test.

The older Rust nearest-average classifier is still there: `python -m shadow.labeler train` uses it, `bash shadow.sh train` uses the network.

### When it gives up
* **Movement** abstains if the winning vote share is below 0.6, the nearest example is farther than 0.45, the frame is blank, or the nearest example is a non-gameplay screen.
* **Live play** also stops when the game window loses focus, the picture barely changes several steps in a row, or the step limit is reached.
* **Suggestions** are flagged for review on a close vote (margin < 0.25), an unfamiliar image or key, or fewer than 5 examples of the class. The margin is not a probability.

Suggestions are never saved as human judgments. Only your own labels train the models.

## 3. Labelling

Press a number to save and advance. `Left` goes back, `Right` skips.

| Key | Screen | Intent |
|---|---|---|
| 1 | Gameplay | Explore |
| 2 | Inventory | Descend |
| 3 | Modal | Loot |
| 4 | Yes/no prompt | Gear |
| 5 | Death | Recover |
| 6 | Press any key | Altar |
| 7 | Unknown | Unknown |
| 8 | Menu | |
| 9 | Map | |

## 4. The data so far

`labels.jsonl` holds 2,843 judgments by the reviewer `player`, over two recorded sessions.

| Screen | Frames | | Intent | Frames |
|---|---|---|---|---|
| Gameplay | 2,467 | | Explore | 2,053 |
| Modal | 184 | | Loot | 304 |
| Inventory | 130 | | Descend | 46 |
| Yes/no prompt | 43 | | Recover | 43 |
| Map | 16 | | Altar | 17 |
| Death | 2 | | Unknown | 4 |
| Press any key | 1 | | Gear | 0 |

The classes are very uneven. Rare screens and intents will be predicted badly, and `Gear` cannot be predicted at all until it has examples.

**Movement is the weak spot.** Only 29 frames in `labels.jsonl` carry a movement label. `player-01.npz` was trained on 77 frames, 62 of them "abstain".

The saved evaluation (`validation.npz`, provisional labels, 39 training and 26 validation frames) got 5 of 26 right: **19%**, against 15% for always guessing the most common class. The pipeline works; the movement model does not play yet.

## 5. Troubleshooting

* **Try it without the game.** `python -m shadow predict --model pilot.npz --frame examples/*/frames/00000002.png` should answer `MOVE_S`. This is a training example, so it only checks the setup.
* **`bash shadow.sh offline` picks another model.** It uses `player-01.npz` if present. Pass `pilot.npz` to use the pilot.
* **Import errors in tests or `audit`.** `jsonschema` is listed in `pyproject.toml` but not in `requirements.txt`. The labeler and several tests also need `python3-tk`.
* **"Another labeler is using this file".** Use one labeler at a time.
* **A session is skipped.** A forced stop can leave a `.recording` marker. Delete it only after confirming the recorder has stopped.
* **"label non-gameplay frames before enabling input".** `play` requires abstain examples in the model.
* **Diagonals.** Disabled in `play` unless you run `python -m shadow play` with `--diagonals`, after checking the game controls.

## 6. Layout

```
shadow.sh  requirements.txt  pyproject.toml  README.md  IMPLEMENTATION_STATUS.json
scripts/    record_shadow.py (recorder), labeler.rs (Rust classifiers)
shadow/     annotate_frames.py (labeling GUI), labeler.py (Rust bridge), bot.py (movement model)
            frames.py, cli.py, dataset.py, audit.py, extract.py, adapter.py ...
            starter-screen.bin, starter-intent.bin
models/     screen.npz, intent.npz, inventory.npz (local, not committed)
sessions/   your recordings (keep together with labels.jsonl)
examples/   110 frames of one historical recording
docs/       specification (04-players-shadow.md) and technical references
tests/      unit tests:  python -m unittest discover -s tests
*.npz       movement models (pilot, player-01, validation)
```

## 7. Known gaps

* Nearest-example classifiers memorise what screens look like. A new map, UI scale or window size may confuse them.
* Consecutive frames are very similar, and two sessions are not enough to measure generalisation. Keep a separate, untouched test session.
* The recorder saves only allowlisted keys, so a recording is not a complete history of play.
* No combat, inventory, stairs, death or reset handling: the Shadow only moves.
* The larger design in `docs/` (neural policy, duration prediction, promotion gates) is mostly not built. `evaluate` and `export` are not implemented.
* There is no untouched test session yet.

## 8. Browser labeler, inventory and run history

* `bash shadow.sh web` opens a labeler at http://127.0.0.1:8765. Shift+arrows selects a range, `1`-`9` sets the screen, `q`-`u` the intent, `m` accepts the recorded movement key, `z` undoes.
* `bash shadow.sh inventory` trains the inventory model. `SHADOW_INVENTORY=1 bash shadow.sh observe` tries it. It does not yet transfer between sessions, and never sends drop.
* After each recording the deepest floor is saved to `runs.jsonl`; `bash shadow.sh runs` shows it. Your first 10 runs are the baseline, compared with your latest 10 by a permutation test to flag luck. Labs is counted after Hall 8.

## 9. Preprocessing

Every analysis first passes a frame through `shadow/view.py`: a 16:9 view with the black border removed, at full resolution. Only pixels that are essentially black are cut; otherwise the frame is padded. Stored recordings are never changed. Movement models trained before this step should be retrained.

## 10. Labelling rules

A gameplay frame where `R` was pressed has intent `RECOVER`. `shadow/rules.py` applies this to your labels after labelling and before training.
