# Behavioral requirements

## Scope

Implement the single-player A-Type and B-Type behavior of Game Boy Tetris on an
NTSC NES: title and menus, gameplay, pause, scoring and name entry, attract demos,
celebrations and rocket endings, and their music and effects. Two-player/link
play is outside scope. Controller two must not change single-player behavior.

The supported source is Tetris (World) (Rev 1), DMG-TRA-1, with revision
byte `$01` at `$014C`. Extraction must reject
any ROM that does not match the size and SHA-256 in [pack.json](pack.json).
Operators supply it explicitly; do not bundle ROMs or extracted game assets.
The Game Boy disassembly is research material, not a build dependency.

The [porting guide](PORTING_GUIDE.md) explains resource constraints, the rationale
for permitted simplifications and optional design approaches. It does not add
requirements.

## Hardware and presentation

Target Mapper 0/NROM with 32 KiB PRG, 8 KiB CHR-ROM and NES internal RAM only.
No cartridge work RAM, battery storage or DMC playback is required. The source
LCD occupies 160×144 pixels at NES position (48, 32). Use an authored, replaceable
geometric bezel without lettering or logos. Preserve source pixels using
`nes_colors` in [startup.json](startup.json), indexed by DMG shade zero through
three. This shade-to-NES-color mapping applies to every screen. A visual
compromise requires explicit operator approval and before/after evidence, and
must be documented as a deviation from pixel-perfect output.

Extract original graphics, maps, text, music and procedural data from the
verified input ROM. Lossless conversion/compression is allowed. A real game
build must require verified extracted assets; the empty public stub is the
explicit exception. Keep extracted data local.

The implementation chooses its module layout, RAM allocation, tile packing,
background/sprite composition, video-update format, compression and audio engine.
The public contract specifies hardware limits and observable results; it does
not prescribe the algorithms or data structures of any particular implementation.

## Observable behavior

Use one logical update per consumed native NES frame. Preserve source menu
priority, repeat/blink timing, gameplay rules, pauses, preview behavior and
input edges across delayed display updates. Complete display updates without
lost board edits or partial first-visible screens. Bounded whole-screen blanking
for scene loads is permitted by this specification.

Retain three scores/names for each of at most ten visited difficulty tables in
volatile internal RAM. Allocate a table only for a qualifying nonzero score;
when full, evict the oldest allocated table. Browsing must not evict it. Console
Reset clears scores. The A+B+Select+Start chord restarts the session, discarding
the abandoned game's score while retaining saved scores and partial names.

Map source pulse/wave/noise music to NES pulse/triangle/noise channels. Native
NES tuning and frame cadence are permitted approximations. Repeated triangle
notes need a one-tick separation; other pitch changes connect. Music B uses a
three-tick tail cut. Preserve effect priorities, pause/resume and
music/effect ownership without stuck voices. Listening remains necessary to
judge timbre and balance.

During scene loads, already-playing music may progress continuously at native
NES cadence without reproducing the original loader's stalls and catch-up
updates. This allowance applies only to music progression during loading.
Preserve source song-start and input-triggered sound timing, pause/resume
behavior and the declared note articulation.

## Acceptance and operator interface

Public acceptance must test hardware/observable behavior or explicitly
specified semantic events, not the variables, routine structure, encodings,
cache layout or instruction bytes of any particular implementation. Prefer
controller replay and semantic deterministic choices. Add abstract scenario setup only when bounded
replay cannot reach a required case.

The replay adapter has experimental restrictions on event timing and piece
lookahead. These limit compatibility with this test version; they are not
architectural requirements for the game. Interfaces may change as independently
written ports exercise them.

Experimental startup and bounded gameplay interfaces are documented in
[INTERFACE.md](INTERFACE.md). `make GAME=tetris acceptance` covers the versioned basic scope
in [acceptance.json](acceptance.json); broader requirements remain separate.
The empty stub must build but cannot satisfy gameplay acceptance. FCEUX's two PPU
cores are useful tests, not independent emulators; a second emulator, physical
NTSC hardware and listening remain separate acceptance evidence.

Apply the shared [assembly style guide](../../docs/ASSEMBLY_STYLE.md)
while writing new routines.

The [requirement map](TESTING.md) records proposed public observations and
remaining setup questions. It distinguishes requirements from demonstrated
test coverage.
