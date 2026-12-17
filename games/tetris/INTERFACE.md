# Experimental operator interface

These interfaces are experimental, with no compatibility guarantee. Private
implementations may need adaptation when the kit changes. A pass applies only
to the checked scope, not to an implementation architecture.

| Interface | Purpose |
| --- | --- |
| `hardware/0` | ROM-only startup check |
| `tetris-replay/0` | Deterministic gameplay replays through two CPU events |
| `tetris-basic/1` | Acceptance gate combining startup and selected replays |

## Candidate binding

Create a local JSON file, for example `build/candidate.json`:

```json
{
  "interface": "hardware/0",
  "pack": "tetris",
  "rom": "tetris.nes",
  "sha256": "SHA-256 of that exact ROM file"
}
```

The ROM path is relative to the binding file; an absolute path also works. The
harness checks all keys, the digest, iNES header, sizes and interrupt/reset
vectors before starting an emulator. Any assembler may produce this artifact;
no symbol file or diagnostic RAM map is required. The supplied stub uses XORcyst.
The target is the NTSC NROM [profile](../../docs/TARGETS.md) in `pack.json`.

## Startup pilot

```sh
make GAME=tetris startup-pilot BINDING=build/candidate.json \
  GB_ROM=/path/to/original.gb FCEUX_BIN=/path/to/patched/fceux
```

Set `SAMEBOY_LIB` and `SAMEBOY_BOOT` for the original-ROM oracle. Select the
verified patched emulator explicitly with `FCEUX_BIN`, as shown above; see
[framework testing](../../docs/TESTING.md) for setup and platform support.

The oracle runs the pinned original ROM in SameBoy, with no controller input,
ROM patches, state injection or game-memory reads. `startup.json` selects stable
copyright/title checkpoints in that source run. The expected NES frame combines
those actual DMG pixels, the declared shade mapping and the authored bezel.
Rendered frames and original-ROM bytes stay in the ignored output directory.

The NES check uses no implementation names. It waits for each exact screen,
then compares every pixel throughout the title hold. It exercises two power-on
RAM patterns and console Reset after VRAM corruption. Hardware hooks check
visible PPU writes and DMA against VBlank and forbid cartridge-RAM access.

The pack declares a conservative Reset initialization contract: software must
disable rendering before writing VRAM even if Reset retains the old rendering
state. The retained-state check is an explicit software stress rule, not a
claim about the physical PPUMASK state after Reset. Its failures are labelled `reset initialization`, separately from
ordinary VBlank violations. Nametable poisoning snapshots all four logical
nametables before any write and verifies the final values, so both supported
mirroring layouts corrupt both physical nametables without cancelling aliases.

The first anchor tolerates boot latency. The copyright-to-title interval must
match the measured original-CPU interval within the small frame allowance in
`startup.json`, covering bounded scene loads. This uses native update counts,
not wall-clock seconds. It does **not** prove that every intermediate transition
frame is correct. The pilot does not exercise
menus, gameplay, audio, or attract mode. A passing report means startup coverage
only; `make GAME=tetris acceptance` combines it with bounded gameplay as `tetris-basic/1`.

## Gameplay replay pilot

Its machine-readable contract is [replay-interface.json](replay-interface.json).
A replay binding adds exactly these two event addresses to the ROM identity:

```json
{
  "interface": "tetris-replay/0",
  "pack": "tetris",
  "rom": "tetris.nes",
  "sha256": "SHA-256 of that exact ROM file",
  "events": {
    "piece_choice": {"pc": 32768},
    "play_update": {"pc": 32769}
  }
}
```

The example addresses are placeholders. Export the resolved CPU addresses from
whatever assembler/linker builds the candidate. The public harness receives no
symbol names, native piece encoding, RNG bytes or game RAM map. It rejects stale
ROM identities, extra fields, overlapping boundaries and addresses outside PRG.

`piece_choice` runs once for an accepted random piece, after any retries and
before that choice enters the preview pipeline. CPU A holds the canonical enum
`I, O, T, J, L, S, Z`, numbered from zero. The harness can replace **only A**.
The candidate translates between this enum and its internal representation;
without a harness the original choice must pass through unchanged. Do not emit
an event for a rejected draw or for a deterministic attract-demo piece.

`play_update` is read-only. It occurs at entry to each accepted normal gameplay
update after sampling the controller, including pause and line-clear updates.
Setup and loading alone produce no event. For example, if the loader samples
the pad and runs the first normal gameplay update with rendering still off,
count that update once. Showing its picture on the next frame adds no event
by itself. No registers carry state at this boundary. The harness counts
entries at the event address without inspecting game variables, timing the
routine in CPU cycles or prescribing a main-loop design. The pilot requires
one gameplay update per compared frame.

```sh
make GAME=tetris gameplay-pilot BINDING=build/replay-binding.json \
  GB_ROM=/path/to/original.gb FCEUX_BIN=/path/to/patched/fceux
```

The command runs all seven movement/rotation cases, pause/preview/lock cases,
and controller-built two-row clears on both FCEUX cores. Additional tapes pause
after a settled counter change, immediately after locking, and across the
post-clear spawn. `unpause-lock` releases pause while holding Down over a lock;
it checks the same-frame background handoff as well as buffered sprites. Three fault controls
change the semantic piece, drop rotation input or shift the expected presentation
by one frame. They must fail pixel comparisons. [Check the failure evidence](TESTING.md#reading-fault-controls)
before counting a fault as caught. To run just the movement experiment:

```sh
python3 games/tetris/tools/gameplay_pilot.py --binding build/replay-binding.json \
  --gb-rom /path/to/original.gb --fceux /path/to/patched/fceux --cases movement
```

Use the same SameBoy environment variables and patched FCEUX executable as startup. Each run has a fresh directory under `build/public-pilot/`, containing
its input fingerprints, source frames, controller tape, per-core results and
per-frame mismatch positions. Captures and reports are local only.

### Alignment and limits

The original ROM runs normally. The source adapter changes only CPU A at its
accepted-piece instruction and observes its gameplay-dispatch entry. Menus use
controller input. The row-clear tape is constructed from the original's piece
choices, then replayed unchanged; the candidate cannot influence that tape.
Source pixel expectations come from the actual DMG frame buffer, not a renderer
model. The authored bezel and declared shade mapping supply the surrounding NES
frame. Native random distributions are outside this forced-choice test.

Setup reaches the first gameplay update and then advances six neutral frames.
The complete initial picture must match. From there, **every** frame, piece count
and gameplay-update count is compared at a fixed offset. There is no later
search, resynchronization, pixel exclusion or allowed mismatch count. The
read-only update marker is necessary because the original's accepted choices
can straddle a frame boundary while initialization continues.

This experiment also assumes the source's three-choice initialization and
compares accepted-choice counts per frame. That is a **pilot constraint**, not
a requirement on independent implementations. Ports with different lookahead
depths may need a different event contract; this version does not support them.

A completed run with mismatches returns failure and retains all diagnostics.
Pause/map switches, score and line updates, and clear flashes must match the
original rendered frame. A one-frame background delay is a failure; no temporal
projection or tolerance is applied. The mixed-piece pause/lock case also checks
preview changes across a spawn. The edge tapes also check that the pause screen
keeps its copied counter while a background redraw completes. Audio, Type B,
score entry, long play and rare-state setup are outside this pilot. The public
`make GAME=tetris acceptance` command selects a subset in [acceptance.json](acceptance.json), excluding the strict `unpause-lock` diagnostic.
It does not certify the whole game.
