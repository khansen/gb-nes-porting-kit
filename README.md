# gb-nes-porting-kit

Unofficial specifications, tools and black-box acceptance tests for porting
Game Boy games to the NES. No original ROMs, extracted game assets or completed
ports are included.

Operators supply the original ROM, extract assets privately and write their
own implementation. Each game directory contains its requirements, test
interface, scenarios and an empty assembly stub. These files form a **game pack**.

## Games

- [Tetris](games/tetris/README.md)
- [Super Mario Land](games/supermarioland/README.md) (startup, attract and bounded replay pilots)

Choose a game above for build instructions and the exact scope of its tests.
The initial tests provide a starting point, not whole-game certification.
Implementation architecture remains the operator's choice; experimental test
interfaces may change.

## Shared documentation

Run `make doctor` to check build tools and optional emulator dependencies.
The [testing guide](docs/TESTING.md#dependency-check) explains game-specific checks.

- [Workflow](docs/WORKFLOW.md): private implementation and public contributions.
- [Testing](docs/TESTING.md): how acceptance testing works, host checks and emulator setup.
- [Comparison footage](docs/FOOTAGE.md): Game Boy / NES comparison clips and side-by-side videos.
- [Listening pairs](docs/LISTENING.md) for track-by-track audio review.
- [Documenting a port](docs/DOCUMENTATION.md) for the next developer.
- [NES targets](docs/TARGETS.md): supported mappers, sizes and cartridge headers.
- [Assembly style](docs/ASSEMBLY_STYLE.md): conventions, source examples and PPU streams.
- [Framework requirements](REQUIREMENTS.md).
- [Bezel template](docs/BEZEL.md): optional, replaceable border artwork.
- [Third-party notices and licensing status](THIRD_PARTY_NOTICES.md).

`core/` contains shared tools and tests. `games/<game>/` contains each public
pack; `games/<game>/reference/` is reserved for private implementation work.
Local build outputs and captures belong in ignored `build/` directories.
