# gb-nes-porting-kit

Unofficial specifications, tools and black-box acceptance tests for porting
Game Boy games to the NES. No original ROMs, extracted game assets or completed
ports are included.

Operators supply the original ROM, extract assets privately and write their
own implementation. Each game directory contains its requirements, test
interface, scenarios and an empty assembly stub. These files form a **game pack**.

## Games

- [Tetris](games/tetris/README.md) checks startup and selected Type-A replays.
- [Super Mario Land](games/supermarioland/README.md) checks startup, attract
  mode and the opening of 1-1.

Each pack combines small tests (pilots) into a versioned basic acceptance
gate. A pass covers the named cases and observations. Both packs have
experimental interfaces, so a later version may require a new candidate
binding. Choose a game above for setup, coverage and limitations.

## Shared documentation

Run `make doctor` to check build tools and optional emulator dependencies.
The [testing guide](docs/TESTING.md#dependency-check) explains game-specific checks.

- [Workflow](docs/WORKFLOW.md): private implementation and public contributions.
- [Testing](docs/TESTING.md): how acceptance testing works, host checks and emulator setup.
- [Comparison footage](docs/FOOTAGE.md): Game Boy / NES comparison clips and side-by-side videos.
- [Listening pairs](docs/LISTENING.md) for track-by-track audio review.
- [Documenting a port](docs/DOCUMENTATION.md) for the next developer.
- [NES targets](docs/TARGETS.md): supported mappers, sizes and cartridge headers.
- [Background animation](docs/BACKGROUND_ANIMATION.md) compares CHR banks, tile changes and palette swaps.
- [Assembly style](docs/ASSEMBLY_STYLE.md): conventions, source examples and PPU streams.
- [Framework requirements](REQUIREMENTS.md).
- [Bezel template](docs/BEZEL.md): optional, replaceable border artwork.
- [Third-party notices and licensing status](THIRD_PARTY_NOTICES.md).

`core/` contains shared tools and tests. `games/<game>/` contains each public
pack; `games/<game>/reference/` is reserved for private implementation work.
Local build outputs and captures belong in ignored `build/` directories.
