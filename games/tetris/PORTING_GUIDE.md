# Porting constraints and design choices

Read this before choosing a memory layout, graphics encoding or audio engine.
[REQUIREMENTS.md](REQUIREMENTS.md) owns the behavior and permitted adaptations;
[pack.json](pack.json) owns the target profile. The suggestions here are optional
ways to meet them, not an implementation blueprint. Adding cartridge RAM or
changing retention, pixels or timing requires an explicit specification change.

## High scores: bound retention before optimizing storage

The original has ten Type-A tables and sixty Type-B tables (ten starting levels
by six heights). Each holds three scores and six-character names: three BCD
score bytes plus six name bytes per entry. That is `70 × 3 × 9 = 1,890` bytes.
The original's [table-selection routines](https://github.com/alexsteb/tetris_disassembly/blob/b4bbceb3cc086121ab4fe9bf4dad6752fe956ec0/main.asm#L3901)
use a 27-byte table stride.

The NES has [2 KiB of internal CPU RAM](https://www.nesdev.org/wiki/CPU_ALL#Memory_map).
Copying those tables unchanged leaves only 158 bytes for stack, gameplay, audio,
video preparation and all other state. ROM compression cannot solve this mutable
storage problem, and compressing empty tables says nothing about a populated
session. This is a practical resource conflict, not a proof that every possible
lossless full-retention implementation is impossible.

The specified simplification retains ten difficulty-specific tables, with
allocation and eviction defined in [Observable behavior](REQUIREMENTS.md#observable-behavior).
Different difficulties still have separate rankings. Operators need not solve
full-history storage to meet this profile.

Possible representations for the retained entries include:

| Representation | Payload per table | Ten tables | Tradeoff |
| --- | ---: | ---: | --- |
| BCD scores, one byte per name character | 27 bytes | 270 bytes | Simple access and editing |
| BCD scores, six five-bit name codes packed into four bytes | 21 bytes | 210 bytes | Compact names; direct decimal score display |
| Twenty-bit binary scores plus packed names, table-aligned | 19 bytes | 190 bytes | Smaller payload; conversion and bit manipulation cost |

These calculated payload sizes exclude difficulty keys, allocation state,
editing buffers and scratch. The source's name glyphs, including the hard-mode
heart, space and unvisited-cell marker, fit in 32 codes, so five bits suffice.
Compare whole-runtime RAM, decoder code size and populated
menu-browsing cost; minimum record size need not give the best overall design.
Merging difficulties or silently dropping more history is not an equivalent codec.

## Graphics: inventory patterns and preserve pixel semantics

The fixed CHR-ROM provides two [256-pattern tables](https://www.nesdev.org/wiki/PPU_programmer_reference#Pattern_tables).
Budget all screens, fonts, animation, sprites, bezel and any compositing patterns
together. Compressing PRG screen maps can save program space; it does not enlarge
CHR-ROM or permit uploading replacement patterns into it.

Start by evaluating deduplication and per-screen background-table selection with
ordinary VBlank updates. A compact, replaceable [bezel](../../docs/BEZEL.md) can
avoid spending scarce patterns on decoration. Its own tile count is insufficient
without the complete atlas and palette constraints. A failed packing under one
encoding is not an impossibility proof or a reason to require raster switching.

Both pilots compose the expected surround from the [bezel template](../../assets/template/bezel.json).
Changing only the candidate's art can fail a full-frame comparison. If you
change the template too, identify its hash with the result because that
changes the expected picture.

Source palette indices carry transparency and priority semantics, not just shades.
In particular, sprite index zero is transparent before palette lookup; white
pixels from the alternate sprite palette can remain opaque. See
[GB palettes](https://gbdev.io/pandocs/Palettes.html) and
[object priority](https://gbdev.io/pandocs/OAM.html#object-priority-and-conflicts).
DMG sprite priority uses X position before OAM order; NES sprite priority uses
OAM order. Copying records in the same order need not preserve the visible winner.

Near top-out, a falling piece can overlap locked cells. Mapping every piece to
the foreground or hiding every occupied-cell overlap can change the image.
Possible solutions include a different palette/layer encoding, background
composites or sprite masks. Account for each solution's pattern and sprite costs.
Clipping to the LCD viewport and dense celebration/rocket artwork also compete
for sprites; the NES selects only the first eight in-range sprites per scanline
([sprite evaluation](https://www.nesdev.org/wiki/PPU_sprite_evaluation)).

## CPU and video: budget conversion and publication together

Lossless map or music compression trades ROM space against decoder work and
scratch RAM. Screen loads may decode directly to the PPU with rendering disabled;
a full CPU-RAM screen buffer is not necessary. Gameplay updates can use bounded
[PPU streams](../../docs/ASSEMBLY_STYLE.md#ppu-update-streams). Publish complete
updates and retain pending work until consumed, including button edges.

The specification uses native NES frame cadence rather than compensating for
the GB's slightly different frame rate. Preserve logical countdowns; the small
wall-clock speed difference is permitted. Sprite and background publication still
need coherent visible timing. Some original writes occur during visible scanlines;
a single VBlank commit is not automatically equivalent. The [test coverage](TESTING.md#basic-gate)
identifies strict timing diagnostics outside the basic gate, not extra allowances.

## Audio: approximate synthesis without losing musical events

The GB wave channel and NES triangle differ in waveform and volume control.
The [triangle has no per-note volume control](https://www.nesdev.org/wiki/APU_Triangle),
so source volume tails cannot be translated directly. Continuous same-pitch notes
can merge audibly, while adding silence before every pitch change destroys legato.
Follow the articulation and tuning policy in
[Observable behavior](REQUIREMENTS.md#observable-behavior); choose the sequencer,
compression and channel-ownership representation independently. Check actual
channel output as well as register writes, and use listening for timbre and balance.

## Randomness and reset: preserve the contract, not the storage

The original samples its hardware divider for random choices. An NES generator
need not reproduce that clock's exact sequence, but should preserve selection
behavior, suitable distributions and sensitivity to player timing. A seed chosen
once followed by draws only at spawn can make the whole game a fixed stream.
Keep natural-generator checks separate from deterministic replay; compare adjacent
piece pairs as well as individual frequencies. No particular PRNG is required.

Console Reset is a cold start under this profile; the controller reset chord is
a session restart. Separate saved scores and partial names from the abandoned
score and transient input state so their different reset lifetimes are explicit.
Do not add battery persistence or collapse both reset paths into one behavior.

## Extraction: static maps are not complete screens

Some graphics and text are constructed or patched by original code, including
HUD digits and procedural artwork. Extracting a static map alone may omit visible
content. Independently compare rendered output with the original CPU; an extractor
and its test renderer can agree on the same wrong coordinate or palette. The
[research sources](README.md#research-sources) help locate the behavior, while the
original ROM remains the asset input. Extractors and generated game assets stay
with the operator's private implementation.
