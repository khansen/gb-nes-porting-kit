# Porting constraints and design choices

The [requirements](REQUIREMENTS.md) define the result and the
[target](pack.json) fixes the cartridge. The choices below are ways to
meet those constraints. Record consequential decisions in a short
[ADR](../../docs/DOCUMENTATION.md#architecture-decision-records).

## Keep the status bar still

The centered status bar occupies lines 48–63. The field below it scrolls
across all 256 pixels on lines 64–191. With both drawn as backgrounds,
plan a mid-frame change of scroll. An MMC3 scanline interrupt frees the
CPU until the split but needs reliable interrupt timing. Polling for a
sprite-zero hit costs CPU time and a sprite, and needs a fallback if the
hit never arrives. A horizontally uniform lower border can look stationary
without a second split. Check both seams while the field moves, including
on busy frames and after pause or Reset. Test Reset while scrolling on
hardware too. An emulator may reset the mapper differently.

## Separate the camera from the rules of play

The wider picture adds 96 pixels, or twelve tile columns. The opening
[comparison](TESTING.md#1-1-observations) aligns the field at X 0 and the
status bar at X 48. The pack leaves the later camera path open. Following
the original scroll exposes more terrain ahead. Delaying the camera keeps
the player nearer the center but can show ground they cannot return to.
Draw the visible and reachable regions at the first scroll, the final stop
and a checkpoint restart.

In 1-2 on the Game Boy, enemies, moving lifts and Bunbun's arrows share
nine object slots. An arrow needs a free slot. If the game updates that
slot after Bunbun's, the arrow can move on the same update that fired it.
Otherwise it waits until the next update.

The pack leaves slot count and allocation rules open. For a close match,
preserve which free slot each object takes, when it releases the slot and
the order in which objects update. Keeping a lift in its slot until it
leaves the NES screen can prevent an arrow from appearing if the other
slots are full. Tracking the lift separately after releasing its slot
avoids that competition but changes where Mario can land.

| Decision | Tradeoff | Check with the controller |
|---|---|---|
| Enemy arrival | Original activation can cause visible pop-in. Earlier activation can change attacks. A preview costs drawing time and can suggest contact too early. | Approach slowly and at speed. Compare first sight, first attack and first possible hit. |
| Trailing objects | A lift can vanish in view at the original cutoff. If only its picture remains, Mario can fall through it. | At the three lifts in 1-2, turn back and try to land on the leftmost lift. On a second run, keep moving and compare the next Bunbun's first arrow with the original. |
| Shots | Original range can end a shot in open space. Extending it can add hits or delay the next shot. | Fire repeatedly towards both edges. Check the last hit and earliest refire. |
| Steering limits | Preserving the original range can leave an invisible wall. A visual cue may suggest it blocks shots. A wider arena changes evasion. | Hold each direction as scrolling stops in the submarine and plane. Check who can cross the limit. |

Once the views diverge, a fixed crop can show different terrain on the
same update. For a local comparison, identify a unique landmark in advance
and measure its position in each view independently. Compare the common
field separately from the stationary status bar and inspect both exposed
edges. If the landmark is absent or ambiguous, report the gap.

### Allow for expert placements

Track [quest progress](REQUIREMENTS.md#e02--second-quest-and-level-select)
separately from the current difficulty so a normal demo can run during
an expert session. The continue destination can also differ from the
level displayed on the title.

One option is to flag expert-only entries in a shared placement list.
Filter them before allocating slots and preserve the order of simultaneous
arrivals. The wider field can reveal the second Chibibo in 1-1 before
it would move on the Game Boy. Activating it early can change the first
contact or take a slot needed by another enemy or projectile.

## Choose how to store terrain for collision checks

The Game Boy can read the current tile from video memory during horizontal
blanking. On the NES the CPU accesses the nametable through the PPU.
Setting its address and reading during rendering can disturb the scroll.
Keep terrain available to the CPU for collision checks. The NES has 2 KiB
of internal RAM and [this cartridge](pack.json) adds no work RAM.

### Compare map representations

Scrolling needs successive columns. Pipe exits and checkpoint restarts
can require a distant tile immediately.

| Level representation | Benefit | Cost |
|---|---|---|
| Store shared blocks uncompressed in PRG-ROM | Simple lookups and predictable CPU cost | Each distinct 20×16 block costs 320 bytes at one byte per tile, leaving less of the 256 KiB PRG-ROM for code and other data. |
| Keep column run-length encoding like the original | Compact sequential reads with little scratch RAM | Seeking and decoding take variable time. A column index uses extra ROM. |
| Cache decoded columns | Repeated probes are cheap and each cell can hold its current tile | A 32×16 window at one byte per tile costs 512 bytes of RAM. A shorter cache needs more refills. |

### Track changes with a bit mask

One option is to keep immutable tiles and item placements in PRG-ROM
and store one changed bit per map cell in RAM. If the bit is clear,
use the original tile. If set, derive the replacement from the tile and
its item data. A collected coin or a brick broken by Super Mario leaves
empty space. A spent question block, item brick or revealed hidden block
leaves a solid used block.

Small Mario only bumps an ordinary brick. Leave its bit clear and track
the bounce separately. While a block bounces, the original treats its
cell as empty and ignores further block hits. A hit can also collect a
coin directly above the block, changing a second cell. Account for
projectiles too. Superballs can collect coins in platform levels and
shots can break bricks in shooter levels.

A 64-column by 16-row window contains 1,024 cells. A byte per cell costs
1,024 bytes. A bit per cell costs **128 bytes**, two per column. In a
circular window, the world column modulo 64 selects the byte pair and
the row selects the bit. When column 64 replaces column 0, clear both
bytes before loading the new column. Preserve them on a redraw. Key
changes by position so two copies of a shared map block stay independent.

A bit mask still requires a base tile lookup on each probe. A sparse
list of changed positions may use less RAM for rare changes but needs a
search and an overflow policy. For more than two states, use extra bits,
a separate counter or explicit tile values in a decoded cache.

Keep changes while the player can revisit a cell in the same loaded
area. If backtracking can reach an evicted column, retain its changes
elsewhere or enlarge the window. On a pipe exit or checkpoint restart,
the original rebuilds terrain from the map. Clear changes for the
reloaded area, even where the wider camera kept a tile in view. Use the
same resolved tile for collision and drawing, allowing for the delay
until the next PPU update.

Budget ROM for the decoder and index. Measure working RAM and the busiest
scrolling update. [Test changes during play](TESTING.md#manual-terrain-checks).

## Decide which clocks matter

For an animated background, watch one tile through a pause and a room
change on the original. Use the [background animation guide](../../docs/BACKGROUND_ANIMATION.md)
to choose how to reproduce its timing on the NES.

In the submarine stage, check whether forced scrolling and propeller
animation read the same frame counter. If they do, check whether a
VBlank between reads can give them different values in one update.
Try the same steering input in a quiet section, in a crowd and after a pause.
Compare scroll, contact and survival as well as animation. Check bonus
awards with the actual input timing. A run starting with a matched award
only tests what happens after selection. Use the [timing goals](../../docs/TESTING.md#timing-goals)
to describe any differences beyond the bounded opening.

## First playable checks

1. **Cartridge and reset.** Check the [target](pack.json) and vectors.
   The empty stub exercises packaging. Initialize the hardware on power and
   Reset before the first picture. Test both RAM patterns and all corruptions
   with [startup-pilot](README.md).
2. **Frame the title.** Compare the full title including both horizon
   extensions and both bezels. Keep all 160×144 source pixels in the
   [specified rectangle](REQUIREMENTS.md#picture). The [shared bezel
   generator](../../docs/BEZEL.md) uses a different viewport.
3. **Separate field and status display.** Start the field at X 0 and the
   HUD at X 48. Verify a stationary screen before advancing the camera.
   Check objects with background priority against both open sky and
   scenery. Inverting both pattern bitplanes can change which pixels
   count as transparent even when the palette looks correct.
4. **Separate input sources.** Let the demonstration supply movement.
   Keep physical Start available to interrupt it and use a fresh edge for
   the subsequent game. Run the attract pilot without a CPU binding.
   Check the [reset chord](TESTING.md#manual-quest-checks) separately.
5. **Declare the [play event](INTERFACE.md#replay-binding).** Start with
   a fixed entry common to play and pause. Check the count around a pause
   before diagnosing a movement difference. Compare effects on the next
   picture separately from the time of the controller read.
6. **Review the [coverage map](requirements.json).** The gate stops early
   in 1-1. Validate scrolling, object removal at the wider edges, pressure,
   rewards, transitions and audio separately. Follow the
   [completion checklist](../../docs/TESTING.md#before-calling-a-port-complete)
   for broader evidence.
