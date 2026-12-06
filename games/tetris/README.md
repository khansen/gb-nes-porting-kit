# Tetris: specifications and acceptance tests

This game pack provides tooling and behavioral requirements for an independent
NES implementation of Game Boy Tetris. It includes an empty stub, not a
completed game. Original ROMs, extracted assets and port implementations are
not distributed here.

Start with the [requirements](REQUIREMENTS.md), [porting constraints and choices](PORTING_GUIDE.md),
[operator interface](INTERFACE.md) and [testing scope](TESTING.md). The required
original ROM is identified in the requirements; supply your own copy explicitly. Neither disassembly below is a
build dependency.

## Start an implementation

Install Python 3, Make and [XORcyst](https://github.com/khansen/xorcyst), with
`python3`, `make` and `xasm` on `PATH`. From the repository root:

```sh
make install-hooks
make GAME=tetris
make check
```

`make GAME=tetris` builds the empty stub as `build/tetris.nes`; it cannot pass game
acceptance. To start private work, follow the [branch workflow](../../docs/WORKFLOW.md),
then copy the stub:

```sh
mkdir -p games/tetris/reference
cp games/tetris/tetris.asm games/tetris/reference/tetris.asm
```

Provide a private `games/tetris/reference/Makefile` with a `port` target that
writes `build/tetris.nes` inside that directory. When the private assembly exists,
root `make GAME=tetris` delegates to that target and copies the ROM to root `build/tetris.nes`.
`make GAME=tetris stub` always builds the public stub separately. Optional private `check`
and `acceptance` targets are reachable through `make GAME=tetris private-check` and
`make GAME=tetris private-acceptance`.

No game asset extractor is included. Supply your own private conversion pipeline;
the public original-CPU oracle generates test expectations, not port assets.

## Test a candidate

Set up [FCEUX and SameBoy](../../docs/TESTING.md), export the
[replay binding](INTERFACE.md#gameplay-replay-pilot), then run:

```sh
make GAME=tetris acceptance BINDING=/path/to/candidate.json \
  GB_ROM=/path/to/original.gb FCEUX_BIN=/path/to/patched/fceux
```

Read [TESTING.md](TESTING.md#basic-gate) for what this gate does and does not
cover. The [setup check](SETUP_CHECK.md) verifies the tools and the expected stub
failure without requiring a working candidate.

## Record comparison footage

`footage/` holds recipes for 14 scenes, recorded from power-on on the candidate
and on the original:
- **Screens and menus:** the copyright and title screens, both demonstrations,
  and the type/music, Type-A level and Type-B level/height menus.
- **Gameplay:** Music A, B and C, preview toggle, pause, level-9 play and
  Type-B starting height 0.

Gameplay scenes play chosen pieces, which each clip's `setup` discloses, through
the replay binding's `piece_choice` event. `play_update` finds where gameplay
starts.
- **The screen and demonstration clips** are cut at screen anchors, so their
  boundaries follow each machine's own timing.
- **The menu clips** are cut at fixed frames from power-on, matching the menu
  tape's fixed presses.

```sh
make GAME=tetris footage BINDING=/path/to/candidate.json \
  GB_ROM=/path/to/original.gb FCEUX_BIN=/path/to/kit-built/fceux
```

**Inputs and output.**
- The binding is the same `tetris-replay/0` binding the gameplay pilot uses.
- FCEUX must be the kit's build, which can record WAV audio; see
  [FCEUX for automation](../../docs/TESTING.md#fceux-for-automation).
- Output goes to `build/footage/tetris/`. See
  [comparison footage](../../docs/FOOTAGE.md) for the steps and files.
- `tools/footage_driver.py` plays the original ROM with the same events.

**Not included:** scenes that need Type-B garbage or late-game situations. These
are higher starting heights, line clears, level-up, game over, name entry,
Type-B finishes and the rocket endings. The footage is evidence for viewing
and editing, not acceptance.

## Research sources

- [alexsteb/tetris_disassembly](https://github.com/alexsteb/tetris_disassembly/tree/b4bbceb3cc086121ab4fe9bf4dad6752fe956ec0),
  revision `b4bbceb3cc086121ab4fe9bf4dad6752fe956ec0`: reference for gameplay,
  menus, graphics organization and memory layout.
  [Upstream MIT license](https://github.com/alexsteb/tetris_disassembly/blob/b4bbceb3cc086121ab4fe9bf4dad6752fe956ec0/LICENSE).
- [kaspermeerts/tetris](https://github.com/kaspermeerts/tetris/tree/b95c66859339f5523e80213de5857eefc1c7703f),
  revision `b95c66859339f5523e80213de5857eefc1c7703f`: reference for the original
  sound driver, music commands and additional gameplay behavior. No
  repository-wide license grant was found at this revision.

Thanks to both authors and their contributors. Their source files, dumping
scripts and assets are not included in this public pack. Optional research
checkouts remain local.
Tetris and its original code, artwork, text, music and other content belong to
their respective rights holders. This project grants no rights to that content
and is not affiliated with or endorsed by The Tetris Company or Nintendo. See
the shared [notices](../../THIRD_PARTY_NOTICES.md) for the kit's licensing status.
