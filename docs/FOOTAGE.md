# Comparison footage

`core/tools/footage/` turns matching recordings of the original Game Boy game
and an NES candidate into comparison footage. It covers:
- a checked clip library: lossless masters, 4× previews and WAVs;
- an index and a browser page;
- frame-paired side-by-side videos.

It works for any game pack that provides recipes. The footage is evidence for
viewing and editing, not acceptance: picture differences are reported, not
failed.

## Commands

```sh
export FCEUX_BIN=/path/to/kit-built/fceux GB_ROM=/path/to/original.gb
export SAMEBOY_LIB=/path/to/libsameboy SAMEBOY_BOOT=/path/to/dmg_boot.bin
python3 core/tools/footage/record.py --game <game> --binding candidate.json tools
python3 core/tools/footage/record.py --game <game> --binding candidate.json all
```

`make GAME=<game> footage BINDING=candidate.json` runs `all`. It passes
`GB_ROM`, `FCEUX_BIN`, `SAMEBOY_LIB`, `SAMEBOY_BOOT` and `FOOTAGE_DIR` through,
and `RECIPES` selects a recipe folder. `FOOTAGE` chooses another command, for
example `FOOTAGE=tools` or `FOOTAGE="check boot"`. `make doctor
DOCTOR_SCOPE=footage GAME=<game>` checks every dependency without running
anything.

| Command | Does |
| --- | --- |
| `tools` | Checks every input and prints where output goes |
| `nes [SESSION ...]` | Records sessions on the NES candidate in FCEUX |
| `gb [SESSION ...]` | Records sessions on the original game in SameBoy |
| `check [SESSION ...]` | Checks NES audio, input and events, and compares pictures |
| `deliver [CLIP ...]` | Cuts, encodes and verifies clips |
| `audit` | Re-verifies every delivered clip |
| `pages` | Writes `INDEX.md`, `WATCH.html` and contact sheets |
| `side-by-side [CLIP ...]` | Renders and verifies comparison videos |
| `after-capture` | `check`, `deliver`, `audit`, `pages` and `side-by-side`, in order |
| `all` | `nes` and `gb`, then `after-capture` |

**Names and redoing:**
- Without names, a command covers every session or clip.
- Finished work is skipped while it is up to date. Work whose inputs changed is
  redone; `--redo` replaces it regardless.
- `--recipes DIR` selects a recipe folder other than `games/<game>/footage/`.

**Output** goes to `build/footage/<game>/`, or to `FOOTAGE_DIR` if it is set.

**Requirements:**
- Python 3.10 or later with NumPy, and `ffmpeg`, `ffprobe` and `zstd` on `PATH`.
- For capture:
  - the FCEUX that `core/tools/build_fceux.py` builds, selected with `FCEUX_BIN`
    (see [FCEUX for automation](TESTING.md#fceux-for-automation));
  - SameBoy, selected with `SAMEBOY_LIB` and `SAMEBOY_BOOT` (see
    [SameBoy setup](TESTING.md#sameboy-setup));
  - the pack's original ROM, as `GB_ROM`;
  - the candidate's binding, given with `--binding` or `FOOTAGE_BINDING`. It
    names the ROM, its SHA-256 and the CPU address of each event in
    `footage.json`. A pack without events accepts a binding without them, such
    as the kit's ROM-only `hardware/0` binding. Event addresses must mark code
    that is not bank-switched. The footage loader checks PRG range and
    uniqueness. Verify bank ownership separately using the pack's interface.
- `nes` needs only FCEUX and the binding; `gb` needs only SameBoy and `GB_ROM`.
- The steps after capture need no emulator.

## Recipes

A recipe folder holds `footage.json`, `sessions/` and `clips.json`.

**`footage.json`** describes the game:

| Key | Meaning |
| --- | --- |
| `schema` | `1` |
| `interface` | The replay interface a binding must name, such as `tetris-replay/0` |
| `nes_colors` | NES palette index for each Game Boy shade, lightest first |
| `events` | Replay events, each with its NES action: `count`, or `replace_a` with `values` naming the session list that supplies CPU A |
| `events.<name>.min_pc` | Optional inclusive lower bound for the event's CPU address. Defaults to $8000. The upper bound is $FFF9. Checking the range alone cannot establish bank ownership. |
| `requires_execution_callback` | Optional boolean, default `false`. Set to `true` if the original driver needs SameBoy's `GB_set_execution_callback` export. |
| `gameplay_start` | An event anchor, for example `{"event": "play_update", "occurrence": 1, "plus": 6}` |
| `compare` | Per event: `all` (counts agree on every frame from gameplay start) or `until_original_stops` (up to the original's last occurrence) |
| `gb_driver` | Optional `module:Class` that plays the original ROM with the same events, looked up in the recipe folder first, then in the pack's `tools/`. Without it, the original gets controller input only. |
| `extensions` | Optional `{"nes": [{"script": "file.lua", "settings": {...}}]}`: Lua scripts in the recipe folder that the NES capture loads; see [extensions](#extensions) |
| `layout` | Optional presentation rectangle, comparison window and labels for [wide views](#wide-views) |

**Sessions:**
- Each session is played once on each machine, from power-on.
- A `controller` session has a `menu_tape` and a number of `frames`.
- Set `"allow_silent": true` in a session to permit an intentionally quiet NES
  take. By default, the [audio check](#checks) requires a sound onset.
- `"unavailable": "reason"` marks a session the candidate cannot record yet.
  - Commands without names skip it and its clips, and list the reason.
  - With `FOOTAGE_ALLOW_UNAVAILABLE=1`, naming it records a take marked
    `deliverable: false`: it can be checked but never delivered.
- A `gameplay` session also has the following. Input switches from the menu
  tape to the mask tape after gameplay starts.
  - `frames_after_start`;
  - a mask tape `masks`: one controller mask per line, for each frame after
    gameplay starts;
  - the lists its events take values from, such as `choices`. An empty list
    means the event must not occur in that session.

**Tapes:**
- Tape items are `frame:keys[:hold]`, with frames counted from power-on.
- Keys: `A`, `B`, `s` (Select), `S` (Start), `U`, `D`, `L` and `R`.
- `hold` defaults to 3 frames.
- Mask bits: Right 1, Left 2, Up 4, Down 8, A 16, B 32, Select 64, Start 128.

**Anchors** are resolved separately on each machine:
- `power_on` is frame 0, so an offset from it is a frame number counted from 1.
- `gameplay_start` comes from `footage.json` and is found during capture.
- **Screen anchors** are defined per session:
  `"anchors": {"title": {"screen": {"gb_frame": 800}, "after": "power_on"}}`.
  - Find the first frame after `after` that shows Game Boy frame N in game
    shades. On NES, use only the [comparison window](#wide-views). On a
    still screen the anchor falls at the beginning of the hold.
  - `after` names `power_on`, `gameplay_start` or an earlier screen anchor.
  - `check` resolves screen anchors from both takes and records every anchor in
    `check.json`. Cuts use those anchors.

**Clips:**
- Each entry has `clip`, `title`, `setup` (a disclosure of chosen pieces or
  other set-up) and `session`.
- `cut` gives `{"from": [anchor, offset], "to": [anchor, offset]}`. A cut that
  would start before power-on starts at frame 1. For
  separate cuts on each machine, put those objects under `nes` and `gb`.
- Prefer anchors to per-machine frame numbers: another implementation's
  timing will differ.

## Wide views

Omit `layout` for a pack whose `viewport` already frames a 160×144 picture.
To show extra scenery, put this member in `footage.json`. All coordinates
are absolute pixels from the top left of the 256×240 NES frame.

```json
{
  "layout": {
    "nes": {"x": 0, "y": 48, "width": 256, "height": 144},
    "gb_window": {"x": 48, "y": 48},
    "labels": {"gb": "GAME BOY", "nes": "NES - WIDE"}
  }
}
```

| Field | Effect |
| --- | --- |
| `nes` | Rectangle shown on the right of the check sheet and side-by-side videos. Defaults to the pack viewport. Must fit the NES frame. |
| `gb_window` | Top left of the 160×144 comparison window inside `nes`. Defaults to the pack viewport's origin when that viewport is 160×144. Required for larger viewports. |
| `labels` | Optional pair of captions above the images. Use A–Z, digits, spaces and hyphens. Each name needs 6 pixels per character minus 1 and must fit its panel. A cyan line under each label marks the common width. |

In this example the NES panel includes 48 extra pixels on each side.
Only columns 48–207 and rows 48–191 participate in shade comparisons and
screen anchors. For a taller panel, the Game Boy image aligns vertically with
the window. The remaining space on the left is padded. Full-frame masters
in each clip library retain the original capture dimensions.

The window is fixed for the recipe. If a camera moves relative to the
original, the report will include that displacement. Check both exposed
edges separately for changes in object visibility, shot travel and reachable
terrain. The window never shifts to improve a match.

## Capture

Both machines play each session from power-on with the same input:
- the menu tape until gameplay starts;
- then one mask per frame.

Gameplay starts on the first frame on which the `gameplay_start` event reaches
its occurrence, plus its offset. It is found while recording, since the input
switches there. If it has not happened by frame 6000, the capture fails.

**NES (`nes`).** FCEUX runs the binding's ROM in a throwaway directory, at
maximum speed, with its own configuration: on-screen messages and counters
off, and sound at 48 kHz.
- **WAV.** FCEUX's own WAV output starts before frame 1. Two extra frames at
  the end flush it.
- **Each frame:** the applied input, the displayed picture, the four channel
  volumes and the count of each event.
- **Events** act at the binding's CPU addresses.
  - `count` counts each execution.
  - `replace_a` gives CPU A the session's next value, cycling through the list.
    With an empty list, the event must not occur.
- **Palette.** The capture samples the displayed picture with
  `emu.getscreenpixel` to learn which RGB colour each palette index produces.
  It samples densely until all four game shades have been seen, then
  occasionally, on a grid that shifts every frame.
- **Failures.** A Lua error stops the run at once.
- **Frames** are compressed with zstd and must decompress to the recording.

**Game Boy (`gb`).** SameBoy runs the original ROM through the game's driver.
- **Each frame:** the shades, SameBoy's 48 kHz stereo output, the number of
  samples in that frame and the count of each event. Two extra frames of audio
  follow, as on the NES.
- **A driver** (`gb_driver`) provides:
  - `cpu`, its `DmgFrames`;
  - `advance(mask)`, which returns the shades;
  - `counts()`, which returns the occurrences of each event so far;
  - `close()`;
  - optionally, a `sources` class attribute listing the files that determine
    its behaviour (by default, its own module).

  It applies the same event semantics as the NES binding. Optionally, a driver
  also provides:
  - `on_frame(frame, gameplay_start)`, called after every frame
    (`gameplay_start` is `None` until it is known);
  - `finish()`, which raises if the session was not played as recorded;
  - `notes()`, which returns facts for the [notes check](#checks).

### Extensions

Recipes that need more than the replay events, such as a private reference
implementation's own hooks, name NES Lua scripts under `extensions`. Each script
returns a function, which the capture calls once before frame 1 with a table:

| Field | Meaning |
| --- | --- |
| `session` | The session's JSON |
| `settings`, `recipes` | The extension's settings, and the recipe folder (for relative paths) |
| `on_frame(fn)` | `fn(frame, gameplay_start)` runs after every frame; `gameplay_start` is `nil` until it is known |
| `on_finish(fn)` | `fn()` runs after the last frame and may return an error message |
| `note(key, value)` | Records a fact in the take's `notes` |
| `fail(message)` | Stops the capture with that message |

Takes record the scripts and settings, so a change records the take again.

**Out of date.** Changes to the ROM, emulator, event binding, session
recipe, capture settings, capture code or driver sources invalidate the
affected takes. A layout change alone reuses them. Run `after-capture` to
refresh the checks and presentations.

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
- **NES audio with channel activity.** These checks also apply with `allow_silent`.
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
- **Notes.** If either take has notes, from extensions or the Game Boy driver,
  both takes' notes must be identical.

**Quiet NES limits.** With `allow_silent` enabled and all four logged channel
volumes zero on every frame, the absolute 16-bit sample value must stay at or
below 200. FCEUX gets the first 16 frames of WAV output to settle after
power-on. If that would exempt the whole WAV, every sample is checked.
Clipping and duration checks always cover the full recording. Cuts assume the
nominal WAV start 0.92 frames after power-on. Silence cannot establish
audio/video synchronization.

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
- The Game Boy picture is on the left and the NES panel on the right.
  Both use the same 6× nearest-neighbor scale. A pair of 160×144 panels
  without labels gives 1920×864. The [wide example](#wide-views) gives
  2496×936 including the 12-row caption band before scaling.
- There are two versions, each with one machine's unaltered audio and timing
  (`_nes-audio`, `_gb-audio`).
- Frames are paired by number. The machine supplying audio sets the frame
  count. The other clip holds its last frame if shorter or loses its tail
  if longer. See `pairing` for each version in `side-by-side.json`.
- The lossless master must preserve every displayed source pixel, including
  side extensions, and the selected WAV samples. Checks also cover padding,
  captions and uniform scale blocks. MP4 checks concern timing, frame
  alignment and audio quality. See `side-by-side.json` for the layout,
  canvas dimensions, pairing and verification results.

**Redoing work.** A delivered clip depends on both takes, its session's check
results, its recipe entry and the delivery code. A side-by-side video depends
on its two delivered clips and the presentation layout. Re-checking an unchanged session, for example after
an edit to the checking code that leaves the results the same, does not
redeliver its clips.

**Not covered:** listening, and visual review beyond the frame comparison.
