# Comparison footage

`core/tools/footage/` turns matching recordings of the original Game Boy game
and an NES candidate into comparison footage. It covers:
- a checked clip library: lossless masters, 4× previews and WAVs;
- an index and a browser page;
- frame-paired side-by-side videos.

It works for any game pack that provides recipes. The footage is evidence for
viewing and editing, not acceptance: picture differences are reported, not
failed.

**Status: the capture step is not yet available.** The commands below work on
takes in the [take format](#takes). Capture in FCEUX and SameBoy is being added.

## Commands

```sh
python3 core/tools/footage/record.py --game <game> after-capture
```

| Command | Does |
| --- | --- |
| `check [SESSION ...]` | Checks NES audio, input and events, and compares pictures |
| `deliver [CLIP ...]` | Cuts, encodes and verifies clips |
| `audit` | Re-verifies every delivered clip |
| `pages` | Writes `INDEX.md`, `WATCH.html` and contact sheets |
| `side-by-side [CLIP ...]` | Renders and verifies comparison videos |
| `after-capture` | All of the above, in order |

**Names and redoing:**
- Without names, a command covers every session or clip.
- Finished work is skipped while it is up to date. Work whose inputs changed is
  redone; `--redo` replaces it regardless.
- `--recipes DIR` selects a recipe folder other than `games/<game>/footage/`.

**Output** goes to `build/footage/<game>/`, or to `FOOTAGE_DIR` if it is set.

**Requirements:** Python 3.10 or later with NumPy, and `ffmpeg`, `ffprobe` and
`zstd` on `PATH`.

## Recipes

A recipe folder holds `footage.json`, `sessions/` and `clips.json`.

**`footage.json`** describes the game:

| Key | Meaning |
| --- | --- |
| `schema` | `1` |
| `nes_colors` | NES palette index for each Game Boy shade, lightest first |
| `events` | Replay events, each with its NES action: `count`, or `replace_a` with `values` naming the session list that supplies CPU A |
| `gameplay_start` | An event anchor, for example `{"event": "play_update", "occurrence": 1, "plus": 6}` |
| `compare` | Per event: `all` (counts agree on every frame from gameplay start) or `until_original_stops` (up to the original's last occurrence) |

The NES game area is the pack's `viewport`.

**Sessions:**
- Each session is played once on each machine, from power-on.
- A `controller` session has a `menu_tape` and a number of `frames`.
- A `gameplay` session also has the following. Input switches from the menu
  tape to the mask tape after gameplay starts.
  - `frames_after_start`;
  - a mask tape `masks`: one controller mask per line, for each frame after
    gameplay starts;
  - the lists its events take values from, such as `choices`. An empty list
    means the event must not occur in that session.

**Tapes:**
- Tape items are `[anchor+]frame:keys[:hold]`.
- Keys: `A`, `B`, `s` (Select), `S` (Start), `U`, `D`, `L` and `R`.
- `hold` defaults to 3 frames.
- Mask bits: Right 1, Left 2, Up 4, Down 8, A 16, B 32, Select 64, Start 128.

**Anchors** are resolved separately on each machine and stored in its take:
- `power_on` is frame 0, so an offset from it is a frame number counted from 1.
- `gameplay_start` comes from `footage.json`.

**Clips:**
- Each entry has `clip`, `title`, `setup` (a disclosure of chosen pieces or
  other set-up) and `session`.
- `cut` gives `{"from": [anchor, offset], "to": [anchor, offset]}`. For
  separate cuts on each machine, put those objects under `nes` and `gb`.
- Prefer anchors to per-machine frame numbers: another implementation's
  timing will differ.

## Takes

Each session has a take for each machine in `takes/<session>/nes/` and
`takes/<session>/gb/`. A take covers the whole session: `frames` from
power-on for a controller session, or gameplay start plus
`frames_after_start` for a gameplay session.

| File | Contents |
| --- | --- |
| `capture.json` (both) | `status` (`recorded`), `frames`, resolved `anchors`, the `input` mask applied on every frame from 1, per-frame cumulative `events` counts, `files_sha256` for each media file below, and `provenance`. An optional `deliverable: false` on either machine's take lets the session be checked but not delivered. |
| `frames.gd.zst` (NES) | zstd-compressed FCEUX `gui.gdscreenshot()` records, one per frame from power-on |
| `audio.wav` (NES) | FCEUX's own output, 48 kHz 16-bit mono, starting just after power-on |
| `apu.csv` (NES) | Per frame: the frame number and the four channel volumes |
| `palette.json` (NES) | `index_rgb`: the RGB colour FCEUX produced for each NES palette index seen |
| `shades` (Game Boy) | One byte per pixel (0 lightest to 3 darkest), 160×144 per frame |
| `audio.wav` (Game Boy) | SameBoy's output, 48 kHz 16-bit stereo |
| `samples_per_frame` (in the Game Boy `capture.json`) | Audio samples in each frame, which is the original's exact clock |

## Checks

`check` writes `takes/<session>/check.json` and `check-sheet.png`.

**These must pass:**
- **NES audio.**
  - The first frame on which the sound hardware is active maps the WAV onto
    the frames.
  - That sound must appear where the WAV is known to begin, 0.92 frames after
    power-on, to within half a frame.
  - Each later sound that starts after at least 16 silent frames must appear
    within one frame.
  - There must be no dropouts, no signal in silent frames and no clipped samples.
  - The WAV must last the recorded frames plus one.
- **Takes.** Each media file matches the hash in its `capture.json`.
- **Input.** Each take covers the whole session, both machines applied exactly
  the recipe's input on every frame, and each compared event agrees under its rule.

**Reported, not failed:**
- for each clip, the frames whose pictures differ, compared by game shade;
- which of those match a nearby Game Boy frame;
- pixels in no game shade;
- pixels in colours that capture never sampled. Where the Game Boy shows a
  shade whose NES colour was never sampled, such a pixel might be that shade,
  so it is not counted as a difference. Elsewhere it is.

A cut outside a take is an error.

## Delivery and side-by-side videos

**Clips** go to `library/<clip>/` (NES) and `library-gb/<clip>/`:

| File | Contents |
| --- | --- |
| `<clip>_master.mkv` | Lossless FFV1 video with FLAC audio |
| `<clip>_4x.mp4` | H.264/AAC preview, enlarged 4× with nearest-neighbour scaling |
| `<clip>.wav` | The clip's audio |
| `clip.json` | Record of the clip and how it was made |

**Timing.** NES clips run at 60.0988 frames/s. Game Boy clips keep the
original's sample-clock timing, including short frames while the LCD is off.

**Verification.** Each master is decoded again and must equal the recorded
frames.

**Side-by-side videos** go to `side-by-side/<clip>/`:
- The Game Boy picture is on the left and the NES game area on the right, each
  6× in one 1920×864 frame, with no text.
- There are two versions, each with one machine's unaltered audio and timing
  (`_nes-audio`, `_gb-audio`).
- Frames are paired by number. If the other clip is shorter, its last frame holds.
- Every pixel and the audio are verified against the delivered clips.

**Redoing work.** A delivered clip depends on both takes, its session's check
results, its recipe entry and the delivery code. A side-by-side video depends
on its two delivered clips. Re-checking an unchanged session, for example after
an edit to the checking code that leaves the results the same, does not
redeliver its clips.

**Not covered:** listening, and visual review beyond the frame comparison.
